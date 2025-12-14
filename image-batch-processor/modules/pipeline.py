"""
跨境电商批量修图系统 - 任务编排模块
支持动态组合处理流程，多线程并行处理
"""
import sys
import asyncio
from pathlib import Path
from typing import List, Optional, Tuple, Union, Dict, Any, Callable
from enum import Enum
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor
import traceback
from datetime import datetime

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import MAX_WORKERS, BATCH_SIZE
from modules.watermark import WatermarkRemover
from modules.outpaint import OutpaintProcessor, OutpaintMode
from modules.resize import ImageResizer, ResizeMode
from modules.utils import ImageUtils, setup_logger, ProgressTracker, batch_generator

logger = setup_logger("pipeline")


class ProcessStep(Enum):
    """处理步骤"""
    WATERMARK = "watermark"  # 去水印
    OUTPAINT = "outpaint"  # 扩图
    RESIZE = "resize"  # 调整尺寸


@dataclass
class PipelineConfig:
    """流水线配置"""
    # 输入输出
    input_dir: str
    output_dir: str
    
    # 处理步骤（按顺序执行）
    steps: List[ProcessStep] = field(default_factory=lambda: [
        ProcessStep.WATERMARK,
        ProcessStep.OUTPAINT,
        ProcessStep.RESIZE
    ])
    
    # 去水印配置
    watermark_auto_detect: bool = True
    
    # 扩图配置
    outpaint_ratio: float = 1.2
    outpaint_mode: str = "white"
    
    # 尺寸调整配置
    resize_width: int = 1200
    resize_height: int = 1200
    resize_mode: str = "pad"
    resize_background: Tuple[int, int, int] = (255, 255, 255)
    
    # 并发配置
    max_workers: int = MAX_WORKERS
    batch_size: int = BATCH_SIZE
    
    # 其他配置
    keep_intermediate: bool = False  # 是否保留中间文件
    output_format: str = None  # 输出格式（None表示保持原格式）
    output_quality: int = 95  # 输出质量


@dataclass
class ProcessResult:
    """处理结果"""
    success: bool
    input_file: str
    output_file: str = None
    steps_completed: List[str] = field(default_factory=list)
    error: str = None
    processing_time: float = 0
    
    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "input_file": self.input_file,
            "output_file": self.output_file,
            "steps_completed": self.steps_completed,
            "error": self.error,
            "processing_time": self.processing_time,
        }


class ImagePipeline:
    """图像处理流水线"""
    
    def __init__(self, config: PipelineConfig = None):
        """
        初始化流水线
        
        Args:
            config: 流水线配置
        """
        self.config = config
        
        # 初始化处理器
        self.watermark_remover = WatermarkRemover()
        self.outpaint_processor = OutpaintProcessor()
        self.image_resizer = ImageResizer()
        
        # 线程池
        self.executor = ThreadPoolExecutor(max_workers=MAX_WORKERS)
        
        # 进度追踪
        self.progress_tracker: Optional[ProgressTracker] = None
        self.progress_callback: Optional[Callable] = None
        
        # 日志回调
        self.log_callback: Optional[Callable] = None
        
        # 取消标志
        self._cancelled = False
    
    def set_config(self, config: PipelineConfig):
        """设置配置"""
        self.config = config
    
    def set_progress_callback(self, callback: Callable):
        """设置进度回调"""
        self.progress_callback = callback
    
    def set_log_callback(self, callback: Callable):
        """设置日志回调"""
        self.log_callback = callback
    
    def cancel(self):
        """取消处理"""
        self._cancelled = True
        self._log("warning", "处理已取消")
    
    def reset(self):
        """重置状态"""
        self._cancelled = False
    
    def _log(self, level: str, message: str):
        """记录日志"""
        log_func = getattr(logger, level.lower(), logger.info)
        log_func(message)
        
        if self.log_callback:
            try:
                self.log_callback({
                    "level": level,
                    "message": message,
                    "timestamp": datetime.now().isoformat()
                })
            except Exception:
                pass
    
    async def _process_watermark(
        self,
        image_path: Path,
        output_path: Path
    ) -> Tuple[bool, str]:
        """执行去水印步骤"""
        try:
            result = await self.watermark_remover.process_single(
                image_path,
                output_path,
                auto_detect=self.config.watermark_auto_detect
            )
            
            if result["success"]:
                return True, str(output_path)
            else:
                return False, result.get("error", "Unknown error")
        except Exception as e:
            return False, str(e)
    
    async def _process_outpaint(
        self,
        image_path: Path,
        output_path: Path
    ) -> Tuple[bool, str]:
        """执行扩图步骤"""
        try:
            result = await self.outpaint_processor.process_single(
                image_path,
                output_path,
                ratio=self.config.outpaint_ratio,
                mode=self.config.outpaint_mode
            )
            
            if result["success"]:
                return True, str(output_path)
            else:
                return False, result.get("error", "Unknown error")
        except Exception as e:
            return False, str(e)
    
    async def _process_resize(
        self,
        image_path: Path,
        output_path: Path
    ) -> Tuple[bool, str]:
        """执行尺寸调整步骤"""
        try:
            result = await self.image_resizer.process_single(
                image_path,
                output_path,
                target_size=(self.config.resize_width, self.config.resize_height),
                mode=self.config.resize_mode,
                background_color=self.config.resize_background
            )
            
            if result["success"]:
                return True, str(output_path)
            else:
                return False, result.get("error", "Unknown error")
        except Exception as e:
            return False, str(e)
    
    async def process_single_image(
        self,
        input_path: Path,
        output_dir: Path,
        steps: List[ProcessStep] = None
    ) -> ProcessResult:
        """
        处理单张图片（完整流水线）
        """
        start_time = datetime.now()
        steps = steps or self.config.steps
        
        result = ProcessResult(
            success=False,
            input_file=str(input_path)
        )
        
        current_path = input_path
        temp_files = []
        
        try:
            self._log("info", f"开始处理: {input_path.name}")
            
            for i, step in enumerate(steps):
                if self._cancelled:
                    result.error = "处理已取消"
                    break
                
                is_last_step = (i == len(steps) - 1)
                
                # 确定输出路径
                if is_last_step:
                    step_output = output_dir / input_path.name
                else:
                    step_output = output_dir / f"_temp_{step.value}_{input_path.name}"
                    temp_files.append(step_output)
                
                self._log("debug", f"执行步骤 {step.value}: {current_path.name}")
                
                # 执行对应步骤
                if step == ProcessStep.WATERMARK:
                    success, msg = await self._process_watermark(current_path, step_output)
                elif step == ProcessStep.OUTPAINT:
                    success, msg = await self._process_outpaint(current_path, step_output)
                elif step == ProcessStep.RESIZE:
                    success, msg = await self._process_resize(current_path, step_output)
                else:
                    raise ValueError(f"未知的处理步骤: {step}")
                
                if not success:
                    result.error = f"步骤 {step.value} 失败: {msg}"
                    self._log("error", result.error)
                    break
                
                result.steps_completed.append(step.value)
                current_path = step_output
            
            # 所有步骤完成
            if len(result.steps_completed) == len(steps):
                result.success = True
                result.output_file = str(current_path)
                self._log("info", f"处理完成: {input_path.name}")
            
        except Exception as e:
            result.error = f"处理异常: {str(e)}"
            self._log("error", f"{result.error}\n{traceback.format_exc()}")
        
        finally:
            # 清理临时文件
            if not self.config.keep_intermediate:
                for temp_file in temp_files:
                    try:
                        if temp_file.exists():
                            temp_file.unlink()
                    except Exception:
                        pass
        
        result.processing_time = (datetime.now() - start_time).total_seconds()
        return result
    
    async def process_batch(
        self,
        input_dir: Union[str, Path] = None,
        output_dir: Union[str, Path] = None,
        steps: List[ProcessStep] = None
    ) -> Dict[str, Any]:
        """
        批量处理图片
        """
        self.reset()
        
        input_dir = Path(input_dir or self.config.input_dir)
        output_dir = Path(output_dir or self.config.output_dir)
        steps = steps or self.config.steps
        
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # 获取所有图片
        image_files = ImageUtils.get_image_files(input_dir)
        total = len(image_files)
        
        if total == 0:
            self._log("warning", f"目录中没有找到图片: {input_dir}")
            return {
                "success": True,
                "total": 0,
                "completed": 0,
                "failed": 0,
                "results": []
            }
        
        self._log("info", f"找到 {total} 张图片，开始批量处理...")
        self._log("info", f"处理步骤: {' -> '.join([s.value for s in steps])}")
        
        # 创建进度追踪器
        self.progress_tracker = ProgressTracker(total, "pipeline")
        if self.progress_callback:
            self.progress_tracker.add_callback(self.progress_callback)
        
        results = []
        
        # 批量处理
        for batch in batch_generator(image_files, self.config.batch_size):
            if self._cancelled:
                break
            
            # 并发处理一批图片
            tasks = [
                self.process_single_image(img_path, output_dir, steps)
                for img_path in batch
            ]
            
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)
            
            for i, res in enumerate(batch_results):
                if isinstance(res, Exception):
                    res = ProcessResult(
                        success=False,
                        input_file=str(batch[i]),
                        error=str(res)
                    )
                
                results.append(res.to_dict())
                
                if res.success:
                    self.progress_tracker.add_completed(res.input_file)
                else:
                    self.progress_tracker.add_error(res.input_file, res.error or "Unknown")
                
                self.progress_tracker.update(1, f"已处理: {Path(res.input_file).name}")
        
        # 统计结果
        completed = sum(1 for r in results if r["success"])
        failed = len(results) - completed
        
        summary = {
            "success": failed == 0,
            "total": total,
            "completed": completed,
            "failed": failed,
            "cancelled": self._cancelled,
            "results": results
        }
        
        self._log("info", f"批量处理完成: 成功 {completed}/{total}, 失败 {failed}")
        
        return summary


# 便捷函数
async def run_pipeline(
    input_dir: str,
    output_dir: str,
    steps: List[str] = None,
    outpaint_ratio: float = 1.2,
    resize_width: int = 1200,
    resize_height: int = 1200,
    progress_callback: Callable = None,
    log_callback: Callable = None
) -> Dict[str, Any]:
    """
    便捷函数：运行处理流水线
    
    Args:
        input_dir: 输入目录
        output_dir: 输出目录
        steps: 处理步骤列表 ["watermark", "outpaint", "resize"]
        outpaint_ratio: 扩图比例
        resize_width: 目标宽度
        resize_height: 目标高度
        progress_callback: 进度回调
        log_callback: 日志回调
        
    Returns:
        处理摘要
    """
    # 解析步骤
    if steps is None:
        step_list = [ProcessStep.WATERMARK, ProcessStep.OUTPAINT, ProcessStep.RESIZE]
    else:
        step_list = [ProcessStep(s) for s in steps]
    
    # 创建配置
    config = PipelineConfig(
        input_dir=input_dir,
        output_dir=output_dir,
        steps=step_list,
        outpaint_ratio=outpaint_ratio,
        resize_width=resize_width,
        resize_height=resize_height
    )
    
    # 创建流水线
    pipeline = ImagePipeline(config)
    
    if progress_callback:
        pipeline.set_progress_callback(progress_callback)
    if log_callback:
        pipeline.set_log_callback(log_callback)
    
    # 执行处理
    return await pipeline.process_batch()


def get_available_steps() -> List[dict]:
    """获取可用的处理步骤"""
    return [
        {"value": "watermark", "label": "去水印", "description": "自动检测并去除图片水印"},
        {"value": "outpaint", "label": "扩图", "description": "扩展图片边界"},
        {"value": "resize", "label": "调整尺寸", "description": "调整图片到指定尺寸"},
    ]
