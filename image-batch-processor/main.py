"""
跨境电商批量修图系统 - 主入口
FastAPI Web 服务器
"""
import os
import sys
import json
import asyncio
from pathlib import Path
from typing import List, Optional, Dict, Any
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
import httpx

# 添加项目根目录到路径
BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))

from config import LAMA_CLEANER_URL, COMFYUI_URL
from modules.pipeline import ImagePipeline, PipelineConfig, ProcessStep
from modules.utils import setup_logger

logger = setup_logger("main")


# ==================== 数据模型 ====================

class ProcessConfig(BaseModel):
    """处理配置"""
    input_dir: str
    output_dir: str
    steps: List[str]
    outpaint_ratio: float = 1.2
    outpaint_mode: str = "white"
    resize_width: int = 1200
    resize_height: int = 1200


class BrowseFolderRequest(BaseModel):
    """浏览文件夹请求"""
    path: str


class ValidatePathRequest(BaseModel):
    """验证路径请求"""
    path: str
    type: str  # 'input' 或 'output'


# ==================== WebSocket 管理器 ====================

class ConnectionManager:
    """WebSocket 连接管理器"""
    
    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self.current_pipeline: Optional[ImagePipeline] = None
    
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(f"WebSocket 连接建立，当前连接数: {len(self.active_connections)}")
    
    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info(f"WebSocket 连接断开，当前连接数: {len(self.active_connections)}")
    
    async def broadcast(self, message: dict):
        """广播消息到所有连接"""
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.error(f"发送消息失败: {e}")
    
    async def send_progress(self, data: dict):
        """发送进度更新"""
        await self.broadcast({"type": "progress", "data": data})
    
    async def send_log(self, data: dict):
        """发送日志"""
        await self.broadcast({"type": "log", "data": data})
    
    async def send_complete(self, data: dict):
        """发送完成消息"""
        await self.broadcast({"type": "complete", "data": data})
    
    async def send_error(self, message: str):
        """发送错误消息"""
        await self.broadcast({"type": "error", "data": {"message": message}})


manager = ConnectionManager()


# ==================== 应用生命周期 ====================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    logger.info("跨境电商批量修图系统启动")
    yield
    logger.info("跨境电商批量修图系统关闭")


# ==================== FastAPI 应用 ====================

app = FastAPI(
    title="跨境电商批量修图系统",
    description="支持 Ozon、Amazon、Shopee 等平台的批量图片处理",
    version="1.0.0",
    lifespan=lifespan
)

# 静态文件和模板
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


# ==================== 路由 ====================

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """主页"""
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/check-services")
async def check_services():
    """检查外部服务状态"""
    results = {
        "lama_cleaner": False,
        "comfyui": False
    }
    
    # 禁用代理，使用 127.0.0.1 访问本地服务
    async with httpx.AsyncClient(timeout=5, proxy=None, trust_env=False) as client:
        # 检查 Lama Cleaner
        try:
            url = LAMA_CLEANER_URL.replace("localhost", "127.0.0.1")
            response = await client.get(f"{url}/")
            results["lama_cleaner"] = response.status_code == 200
        except Exception:
            pass
        
        # 检查 ComfyUI
        try:
            url = COMFYUI_URL.replace("localhost", "127.0.0.1")
            response = await client.get(f"{url}/system_stats")
            results["comfyui"] = response.status_code == 200
        except Exception:
            pass
    
    return JSONResponse(results)


# 支持的图片格式
SUPPORTED_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tiff'}


@app.post("/api/browse-folder")
async def browse_folder(request: BrowseFolderRequest):
    """浏览文件夹内容"""
    try:
        path = request.path
        
        # 处理 ~ 为用户目录
        if path.startswith('~'):
            path = os.path.expanduser(path)
        
        # 转换为绝对路径
        path = os.path.abspath(path)
        
        # 检查路径是否存在
        if not os.path.exists(path):
            return JSONResponse({"error": f"路径不存在: {path}"})
        
        # 如果是文件，返回其所在目录
        if os.path.isfile(path):
            path = os.path.dirname(path)
        
        # 获取目录内容
        items = []
        try:
            for name in sorted(os.listdir(path)):
                # 跳过隐藏文件
                if name.startswith('.'):
                    continue
                
                item_path = os.path.join(path, name)
                is_dir = os.path.isdir(item_path)
                
                # 只显示文件夹和图片文件
                if is_dir or os.path.splitext(name)[1].lower() in SUPPORTED_IMAGE_EXTENSIONS:
                    items.append({
                        "name": name,
                        "path": item_path,
                        "is_dir": is_dir
                    })
        except PermissionError:
            return JSONResponse({"error": "没有权限访问此目录"})
        
        # 文件夹排在前面
        items.sort(key=lambda x: (not x['is_dir'], x['name'].lower()))
        
        return JSONResponse({
            "current_path": path,
            "items": items
        })
    
    except Exception as e:
        logger.error(f"浏览文件夹失败: {e}")
        return JSONResponse({"error": str(e)})


@app.post("/api/validate-path")
async def validate_path(request: ValidatePathRequest):
    """验证路径"""
    try:
        path = request.path
        path_type = request.type
        
        # 处理 ~ 为用户目录
        if path.startswith('~'):
            path = os.path.expanduser(path)
        
        # 转换为绝对路径
        path = os.path.abspath(path)
        
        if path_type == 'input':
            # 输入目录必须存在
            if not os.path.exists(path):
                return JSONResponse({
                    "valid": False,
                    "message": "目录不存在"
                })
            
            if not os.path.isdir(path):
                return JSONResponse({
                    "valid": False,
                    "message": "路径不是目录"
                })
            
            # 统计图片数量
            image_count = 0
            for name in os.listdir(path):
                if os.path.splitext(name)[1].lower() in SUPPORTED_IMAGE_EXTENSIONS:
                    image_count += 1
            
            return JSONResponse({
                "valid": True,
                "image_count": image_count
            })
        
        else:  # output
            # 输出目录可以不存在（会自动创建）
            if os.path.exists(path):
                if not os.path.isdir(path):
                    return JSONResponse({
                        "valid": False,
                        "message": "路径不是目录"
                    })
                return JSONResponse({
                    "valid": True,
                    "message": "目录已存在"
                })
            else:
                # 检查父目录是否存在
                parent = os.path.dirname(path)
                if os.path.exists(parent):
                    return JSONResponse({
                        "valid": True,
                        "message": "目录将被创建"
                    })
                else:
                    return JSONResponse({
                        "valid": False,
                        "message": "父目录不存在"
                    })
    
    except Exception as e:
        logger.error(f"验证路径失败: {e}")
        return JSONResponse({
            "valid": False,
            "message": str(e)
        })


@app.post("/api/process")
async def start_process(config: ProcessConfig):
    """启动处理任务（HTTP API）"""
    try:
        # 验证输入目录
        input_dir = Path(config.input_dir)
        if not input_dir.exists():
            raise HTTPException(status_code=400, detail=f"输入目录不存在: {config.input_dir}")
        
        # 创建输出目录
        output_dir = Path(config.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # 解析步骤
        steps = [ProcessStep(s) for s in config.steps]
        
        # 创建配置
        pipeline_config = PipelineConfig(
            input_dir=config.input_dir,
            output_dir=config.output_dir,
            steps=steps,
            outpaint_ratio=config.outpaint_ratio,
            outpaint_mode=config.outpaint_mode,
            resize_width=config.resize_width,
            resize_height=config.resize_height
        )
        
        # 创建并运行流水线
        pipeline = ImagePipeline(pipeline_config)
        result = await pipeline.process_batch()
        
        return JSONResponse(result)
    
    except Exception as e:
        logger.error(f"处理失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket 端点"""
    await manager.connect(websocket)
    
    try:
        while True:
            # 接收消息
            data = await websocket.receive_text()
            message = json.loads(data)
            
            action = message.get("action")
            
            if action == "start":
                # 启动处理
                config = message.get("config", {})
                await handle_start_process(config)
            
            elif action == "cancel":
                # 取消处理
                if manager.current_pipeline:
                    manager.current_pipeline.cancel()
                    await manager.send_log({
                        "level": "warning",
                        "message": "处理已取消",
                        "timestamp": ""
                    })
    
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket 错误: {e}")
        manager.disconnect(websocket)


async def handle_start_process(config: dict):
    """处理启动请求"""
    try:
        # 验证输入目录
        input_dir = Path(config.get("input_dir", ""))
        if not input_dir.exists():
            await manager.send_error(f"输入目录不存在: {input_dir}")
            return
        
        # 创建输出目录
        output_dir = Path(config.get("output_dir", ""))
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # 解析步骤
        steps = [ProcessStep(s) for s in config.get("steps", [])]
        
        if not steps:
            await manager.send_error("请至少选择一个处理步骤")
            return
        
        # 创建配置
        pipeline_config = PipelineConfig(
            input_dir=str(input_dir),
            output_dir=str(output_dir),
            steps=steps,
            outpaint_ratio=config.get("outpaint_ratio", 1.2),
            outpaint_mode=config.get("outpaint_mode", "white"),
            resize_width=config.get("resize_width", 1200),
            resize_height=config.get("resize_height", 1200)
        )
        
        # 创建流水线
        pipeline = ImagePipeline(pipeline_config)
        manager.current_pipeline = pipeline
        
        # 设置回调
        async def progress_callback(data):
            await manager.send_progress(data)
        
        async def log_callback(data):
            await manager.send_log(data)
        
        # 由于回调是异步的，需要包装
        def sync_progress_callback(data):
            asyncio.create_task(progress_callback(data))
        
        def sync_log_callback(data):
            asyncio.create_task(log_callback(data))
        
        pipeline.set_progress_callback(sync_progress_callback)
        pipeline.set_log_callback(sync_log_callback)
        
        # 发送开始日志
        await manager.send_log({
            "level": "info",
            "message": f"开始处理，输入目录: {input_dir}",
            "timestamp": ""
        })
        
        # 执行处理
        result = await pipeline.process_batch()
        
        # 发送完成消息
        await manager.send_complete(result)
        
    except Exception as e:
        logger.error(f"处理失败: {e}")
        await manager.send_error(str(e))
    finally:
        manager.current_pipeline = None


# ==================== 主函数 ====================

def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description="跨境电商批量修图系统")
    parser.add_argument("--host", default="127.0.0.1", help="服务器地址")
    parser.add_argument("--port", type=int, default=8000, help="服务器端口")
    parser.add_argument("--reload", action="store_true", help="开发模式（自动重载）")
    
    args = parser.parse_args()
    
    print(f"""
╔══════════════════════════════════════════════════════════════╗
║           跨境电商批量修图系统                                  ║
║                                                              ║
║  支持平台: Ozon / Amazon / Shopee                            ║
║  功能: 去水印 / 扩图 / 尺寸调整                                ║
║                                                              ║
║  访问地址: http://{args.host}:{args.port}                          ║
╚══════════════════════════════════════════════════════════════╝
    """)
    
    uvicorn.run(
        "main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info"
    )


if __name__ == "__main__":
    main()
