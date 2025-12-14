"""
跨境电商批量修图系统 - 扩图模块
使用 ComfyUI API 进行智能扩图
"""
import sys
import json
import uuid
import asyncio
from pathlib import Path
from typing import List, Optional, Tuple, Union, Dict, Any
from io import BytesIO
from enum import Enum

import httpx
import websockets
from PIL import Image

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import COMFYUI_URL, COMFYUI_TIMEOUT, OUTPAINT_CONFIG
from modules.utils import ImageUtils, setup_logger, AsyncRetry, ProgressTracker

logger = setup_logger("outpaint")


class OutpaintMode(Enum):
    """扩图模式"""
    WHITE = "white"  # 白底扩图
    REALISTIC = "realistic"  # 真实场景扩图
    BLUR = "blur"  # 模糊边缘扩图


class OutpaintDirection(Enum):
    """扩图方向"""
    ALL = "all"  # 四周扩展
    HORIZONTAL = "horizontal"  # 水平扩展
    VERTICAL = "vertical"  # 垂直扩展
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


class OutpaintProcessor:
    """扩图处理器 - 使用 ComfyUI API"""
    
    def __init__(
        self,
        api_url: str = COMFYUI_URL,
        timeout: int = COMFYUI_TIMEOUT,
        default_ratio: float = OUTPAINT_CONFIG["default_ratio"],
        default_mode: str = OUTPAINT_CONFIG["mode"]
    ):
        """
        初始化扩图处理器
        
        Args:
            api_url: ComfyUI API地址
            timeout: 请求超时时间
            default_ratio: 默认扩图比例
            default_mode: 默认扩图模式
        """
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout
        self.default_ratio = default_ratio
        self.default_mode = OutpaintMode(default_mode)
        self.client_id = str(uuid.uuid4())
    
    async def check_service(self) -> bool:
        """检查 ComfyUI 服务是否可用"""
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(f"{self.api_url}/system_stats")
                return response.status_code == 200
        except Exception as e:
            logger.error(f"ComfyUI 服务不可用: {e}")
            return False
    
    def _calculate_outpaint_size(
        self,
        original_size: Tuple[int, int],
        ratio: float,
        direction: OutpaintDirection = OutpaintDirection.ALL
    ) -> Tuple[int, int, int, int, int, int]:
        """
        计算扩图后的尺寸和padding
        
        Args:
            original_size: 原始尺寸 (width, height)
            ratio: 扩图比例
            direction: 扩图方向
            
        Returns:
            (new_width, new_height, pad_left, pad_right, pad_top, pad_bottom)
        """
        orig_w, orig_h = original_size
        
        if direction == OutpaintDirection.ALL:
            # 四周等比例扩展
            new_w = int(orig_w * ratio)
            new_h = int(orig_h * ratio)
            pad_left = (new_w - orig_w) // 2
            pad_right = new_w - orig_w - pad_left
            pad_top = (new_h - orig_h) // 2
            pad_bottom = new_h - orig_h - pad_top
        elif direction == OutpaintDirection.HORIZONTAL:
            new_w = int(orig_w * ratio)
            new_h = orig_h
            pad_left = (new_w - orig_w) // 2
            pad_right = new_w - orig_w - pad_left
            pad_top = pad_bottom = 0
        elif direction == OutpaintDirection.VERTICAL:
            new_w = orig_w
            new_h = int(orig_h * ratio)
            pad_left = pad_right = 0
            pad_top = (new_h - orig_h) // 2
            pad_bottom = new_h - orig_h - pad_top
        elif direction == OutpaintDirection.LEFT:
            extra = int(orig_w * (ratio - 1))
            new_w = orig_w + extra
            new_h = orig_h
            pad_left = extra
            pad_right = pad_top = pad_bottom = 0
        elif direction == OutpaintDirection.RIGHT:
            extra = int(orig_w * (ratio - 1))
            new_w = orig_w + extra
            new_h = orig_h
            pad_right = extra
            pad_left = pad_top = pad_bottom = 0
        elif direction == OutpaintDirection.TOP:
            extra = int(orig_h * (ratio - 1))
            new_w = orig_w
            new_h = orig_h + extra
            pad_top = extra
            pad_left = pad_right = pad_bottom = 0
        elif direction == OutpaintDirection.BOTTOM:
            extra = int(orig_h * (ratio - 1))
            new_w = orig_w
            new_h = orig_h + extra
            pad_bottom = extra
            pad_left = pad_right = pad_top = 0
        else:
            raise ValueError(f"不支持的扩图方向: {direction}")
        
        return new_w, new_h, pad_left, pad_right, pad_top, pad_bottom
    
    def _create_white_outpaint(
        self,
        image: Image.Image,
        ratio: float,
        direction: OutpaintDirection = OutpaintDirection.ALL
    ) -> Image.Image:
        """
        白底扩图（简单方式，不需要AI）
        
        Args:
            image: 原始图片
            ratio: 扩图比例
            direction: 扩图方向
            
        Returns:
            扩图后的图片
        """
        new_w, new_h, pad_left, pad_right, pad_top, pad_bottom = \
            self._calculate_outpaint_size(image.size, ratio, direction)
        
        # 创建白色画布
        canvas = Image.new("RGB", (new_w, new_h), (255, 255, 255))
        
        # 将原图粘贴到画布上
        canvas.paste(image, (pad_left, pad_top))
        
        return canvas
    
    def _create_blur_outpaint(
        self,
        image: Image.Image,
        ratio: float,
        direction: OutpaintDirection = OutpaintDirection.ALL,
        blur_radius: int = 50
    ) -> Image.Image:
        """
        模糊边缘扩图
        
        Args:
            image: 原始图片
            ratio: 扩图比例
            direction: 扩图方向
            blur_radius: 模糊半径
            
        Returns:
            扩图后的图片
        """
        from PIL import ImageFilter
        
        new_w, new_h, pad_left, pad_right, pad_top, pad_bottom = \
            self._calculate_outpaint_size(image.size, ratio, direction)
        
        # 先将原图放大并模糊作为背景
        bg = image.resize((new_w, new_h), Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(blur_radius))
        
        # 将原图粘贴到中心
        bg.paste(image, (pad_left, pad_top))
        
        return bg
    
    async def _upload_image_to_comfyui(self, image: Image.Image) -> str:
        """
        上传图片到 ComfyUI
        
        Args:
            image: PIL Image对象
            
        Returns:
            上传后的文件名
        """
        # 准备图片数据
        img_buffer = BytesIO()
        image.save(img_buffer, format="PNG")
        img_bytes = img_buffer.getvalue()
        
        filename = f"input_{uuid.uuid4().hex[:8]}.png"
        
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            files = {"image": (filename, img_bytes, "image/png")}
            data = {"overwrite": "true"}
            
            response = await client.post(
                f"{self.api_url}/upload/image",
                files=files,
                data=data
            )
            
            if response.status_code != 200:
                raise Exception(f"上传图片失败: {response.status_code}")
            
            result = response.json()
            return result.get("name", filename)
    
    def _build_outpaint_workflow(
        self,
        image_name: str,
        ratio: float,
        mode: OutpaintMode,
        direction: OutpaintDirection
    ) -> Dict[str, Any]:
        """
        构建 ComfyUI 扩图工作流
        
        Args:
            image_name: 上传的图片名称
            ratio: 扩图比例
            mode: 扩图模式
            direction: 扩图方向
            
        Returns:
            ComfyUI 工作流 JSON
        """
        # 这是一个简化的工作流示例
        # 实际使用时需要根据你的 ComfyUI 配置调整
        workflow = {
            "1": {
                "class_type": "LoadImage",
                "inputs": {
                    "image": image_name
                }
            },
            "2": {
                "class_type": "ImagePadForOutpaint",
                "inputs": {
                    "image": ["1", 0],
                    "left": int((ratio - 1) * 100 / 2),
                    "top": int((ratio - 1) * 100 / 2),
                    "right": int((ratio - 1) * 100 / 2),
                    "bottom": int((ratio - 1) * 100 / 2),
                    "feathering": 40
                }
            },
            "3": {
                "class_type": "SaveImage",
                "inputs": {
                    "images": ["2", 0],
                    "filename_prefix": "outpaint"
                }
            }
        }
        
        return workflow
    
    @AsyncRetry(max_retries=3, delay=2.0)
    async def _execute_comfyui_workflow(
        self,
        workflow: Dict[str, Any]
    ) -> List[str]:
        """
        执行 ComfyUI 工作流
        
        Args:
            workflow: 工作流定义
            
        Returns:
            输出图片文件名列表
        """
        prompt_id = None
        
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            # 提交工作流
            response = await client.post(
                f"{self.api_url}/prompt",
                json={
                    "prompt": workflow,
                    "client_id": self.client_id
                }
            )
            
            if response.status_code != 200:
                raise Exception(f"提交工作流失败: {response.status_code}")
            
            result = response.json()
            prompt_id = result.get("prompt_id")
        
        # 通过 WebSocket 等待完成
        ws_url = self.api_url.replace("http", "ws") + f"/ws?clientId={self.client_id}"
        
        async with websockets.connect(ws_url) as ws:
            while True:
                message = await ws.recv()
                data = json.loads(message)
                
                if data.get("type") == "executing":
                    exec_data = data.get("data", {})
                    if exec_data.get("prompt_id") == prompt_id:
                        if exec_data.get("node") is None:
                            # 执行完成
                            break
        
        # 获取输出图片
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(f"{self.api_url}/history/{prompt_id}")
            
            if response.status_code != 200:
                raise Exception(f"获取历史记录失败: {response.status_code}")
            
            history = response.json()
            outputs = history.get(prompt_id, {}).get("outputs", {})
            
            image_files = []
            for node_id, output in outputs.items():
                if "images" in output:
                    for img in output["images"]:
                        image_files.append(img["filename"])
            
            return image_files
    
    async def _download_image_from_comfyui(self, filename: str) -> Image.Image:
        """
        从 ComfyUI 下载图片
        
        Args:
            filename: 文件名
            
        Returns:
            PIL Image对象
        """
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(
                f"{self.api_url}/view",
                params={"filename": filename}
            )
            
            if response.status_code != 200:
                raise Exception(f"下载图片失败: {response.status_code}")
            
            return Image.open(BytesIO(response.content))
    
    async def outpaint(
        self,
        image: Union[Image.Image, str, Path],
        ratio: float = None,
        mode: Union[OutpaintMode, str] = None,
        direction: Union[OutpaintDirection, str] = OutpaintDirection.ALL
    ) -> Image.Image:
        """
        对图片进行扩图
        
        Args:
            image: 图片或图片路径
            ratio: 扩图比例
            mode: 扩图模式
            direction: 扩图方向
            
        Returns:
            扩图后的图片
        """
        # 加载图片
        if isinstance(image, (str, Path)):
            image = ImageUtils.load_image(image)
        
        # 设置默认值
        ratio = ratio or self.default_ratio
        mode = OutpaintMode(mode) if isinstance(mode, str) else (mode or self.default_mode)
        direction = OutpaintDirection(direction) if isinstance(direction, str) else direction
        
        logger.info(f"开始扩图: 比例={ratio}, 模式={mode.value}, 方向={direction.value}")
        
        # 根据模式选择处理方式
        if mode == OutpaintMode.WHITE:
            # 白底扩图（本地处理）
            result = self._create_white_outpaint(image, ratio, direction)
        elif mode == OutpaintMode.BLUR:
            # 模糊边缘扩图（本地处理）
            result = self._create_blur_outpaint(image, ratio, direction)
        elif mode == OutpaintMode.REALISTIC:
            # 真实场景扩图（使用 ComfyUI）
            if not await self.check_service():
                logger.warning("ComfyUI 服务不可用，回退到白底扩图")
                result = self._create_white_outpaint(image, ratio, direction)
            else:
                # 上传图片
                image_name = await self._upload_image_to_comfyui(image)
                
                # 构建并执行工作流
                workflow = self._build_outpaint_workflow(
                    image_name, ratio, mode, direction
                )
                output_files = await self._execute_comfyui_workflow(workflow)
                
                if output_files:
                    result = await self._download_image_from_comfyui(output_files[0])
                else:
                    raise Exception("ComfyUI 未返回输出图片")
        else:
            raise ValueError(f"不支持的扩图模式: {mode}")
        
        logger.info(f"扩图完成: {image.size} -> {result.size}")
        return result
    
    async def process_single(
        self,
        input_path: Union[str, Path],
        output_path: Union[str, Path],
        ratio: float = None,
        mode: Union[OutpaintMode, str] = None,
        direction: Union[OutpaintDirection, str] = OutpaintDirection.ALL
    ) -> dict:
        """
        处理单张图片
        
        Args:
            input_path: 输入图片路径
            output_path: 输出图片路径
            ratio: 扩图比例
            mode: 扩图模式
            direction: 扩图方向
            
        Returns:
            处理结果信息
        """
        input_path = Path(input_path)
        output_path = Path(output_path)
        
        try:
            logger.info(f"处理图片: {input_path.name}")
            
            result = await self.outpaint(
                input_path, ratio, mode, direction
            )
            
            ImageUtils.save_image(result, output_path)
            
            return {
                "success": True,
                "input": str(input_path),
                "output": str(output_path),
                "ratio": ratio or self.default_ratio,
            }
        except Exception as e:
            logger.error(f"处理失败 {input_path.name}: {e}")
            return {
                "success": False,
                "input": str(input_path),
                "error": str(e),
            }
    
    async def process_batch(
        self,
        input_dir: Union[str, Path],
        output_dir: Union[str, Path],
        ratio: float = None,
        mode: Union[OutpaintMode, str] = None,
        direction: Union[OutpaintDirection, str] = OutpaintDirection.ALL,
        progress_callback: Optional[callable] = None
    ) -> List[dict]:
        """
        批量处理图片
        
        Args:
            input_dir: 输入目录
            output_dir: 输出目录
            ratio: 扩图比例
            mode: 扩图模式
            direction: 扩图方向
            progress_callback: 进度回调函数
            
        Returns:
            处理结果列表
        """
        input_dir = Path(input_dir)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # 获取所有图片
        image_files = ImageUtils.get_image_files(input_dir)
        total = len(image_files)
        
        if total == 0:
            logger.warning(f"目录中没有找到图片: {input_dir}")
            return []
        
        logger.info(f"找到 {total} 张图片，开始批量扩图...")
        
        # 创建进度追踪器
        tracker = ProgressTracker(total, "outpaint")
        if progress_callback:
            tracker.add_callback(progress_callback)
        
        results = []
        
        for i, input_path in enumerate(image_files):
            output_path = output_dir / input_path.name
            
            result = await self.process_single(
                input_path, output_path, ratio, mode, direction
            )
            results.append(result)
            
            if result["success"]:
                tracker.add_completed(input_path.name)
            else:
                tracker.add_error(input_path.name, result.get("error", "Unknown error"))
            
            tracker.update(1, f"已处理: {input_path.name}")
        
        # 输出摘要
        summary = tracker.get_summary()
        logger.info(
            f"批量处理完成: 成功 {summary['completed_count']}/{total}, "
            f"失败 {summary['errors_count']}"
        )
        
        return results


# 便捷函数
async def outpaint_image(
    input_path: Union[str, Path],
    output_path: Union[str, Path],
    ratio: float = 1.2,
    mode: str = "white"
) -> dict:
    """
    便捷函数：扩图单张图片
    """
    processor = OutpaintProcessor()
    return await processor.process_single(input_path, output_path, ratio, mode)


async def batch_outpaint(
    input_dir: Union[str, Path],
    output_dir: Union[str, Path],
    ratio: float = 1.2,
    mode: str = "white",
    progress_callback: Optional[callable] = None
) -> List[dict]:
    """
    便捷函数：批量扩图
    """
    processor = OutpaintProcessor()
    return await processor.process_batch(
        input_dir, output_dir, ratio, mode,
        progress_callback=progress_callback
    )
