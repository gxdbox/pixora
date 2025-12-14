"""
跨境电商批量修图系统 - 工具模块
提供通用工具函数和类
"""
import os
import sys
import asyncio
import hashlib
from pathlib import Path
from typing import List, Optional, Tuple, Union, Generator
from datetime import datetime
from io import BytesIO
import base64

from PIL import Image
import numpy as np
from loguru import logger

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import SUPPORTED_FORMATS, LOG_DIR, LOG_FORMAT, LOG_LEVEL


def setup_logger(name: str = "image_processor") -> logger:
    """
    配置日志记录器
    
    Args:
        name: 日志记录器名称
        
    Returns:
        配置好的logger实例
    """
    log_file = LOG_DIR / f"{name}_{datetime.now().strftime('%Y%m%d')}.log"
    
    # 移除默认处理器
    logger.remove()
    
    # 添加控制台输出
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level=LOG_LEVEL,
        colorize=True,
    )
    
    # 添加文件输出
    logger.add(
        str(log_file),
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level=LOG_LEVEL,
        rotation="10 MB",
        retention="7 days",
        encoding="utf-8",
    )
    
    return logger


class ImageUtils:
    """图像处理工具类"""
    
    @staticmethod
    def get_image_files(directory: Union[str, Path]) -> List[Path]:
        """
        获取目录下所有支持的图片文件
        
        Args:
            directory: 目录路径
            
        Returns:
            图片文件路径列表
        """
        directory = Path(directory)
        if not directory.exists():
            raise FileNotFoundError(f"目录不存在: {directory}")
        
        image_files = []
        for ext in SUPPORTED_FORMATS:
            image_files.extend(directory.glob(f"*{ext}"))
            image_files.extend(directory.glob(f"*{ext.upper()}"))
        
        return sorted(image_files)
    
    @staticmethod
    def load_image(path: Union[str, Path]) -> Image.Image:
        """
        加载图片
        
        Args:
            path: 图片路径
            
        Returns:
            PIL Image对象
        """
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"图片不存在: {path}")
        
        img = Image.open(path)
        # 转换为RGB模式（处理RGBA等格式）
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        return img
    
    @staticmethod
    def save_image(
        image: Image.Image,
        path: Union[str, Path],
        quality: int = 95,
        optimize: bool = True
    ) -> Path:
        """
        保存图片
        
        Args:
            image: PIL Image对象
            path: 保存路径
            quality: 图片质量(1-100)
            optimize: 是否优化
            
        Returns:
            保存的文件路径
        """
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        
        # 根据扩展名选择保存参数
        ext = path.suffix.lower()
        save_kwargs = {"optimize": optimize}
        
        if ext in (".jpg", ".jpeg"):
            save_kwargs["quality"] = quality
            save_kwargs["progressive"] = True
        elif ext == ".png":
            save_kwargs["compress_level"] = 6
        elif ext == ".webp":
            save_kwargs["quality"] = quality
            save_kwargs["method"] = 6
        
        image.save(path, **save_kwargs)
        return path
    
    @staticmethod
    def image_to_base64(image: Image.Image, format: str = "PNG") -> str:
        """
        将图片转换为base64字符串
        
        Args:
            image: PIL Image对象
            format: 图片格式
            
        Returns:
            base64编码的字符串
        """
        buffer = BytesIO()
        image.save(buffer, format=format)
        return base64.b64encode(buffer.getvalue()).decode("utf-8")
    
    @staticmethod
    def base64_to_image(base64_str: str) -> Image.Image:
        """
        将base64字符串转换为图片
        
        Args:
            base64_str: base64编码的字符串
            
        Returns:
            PIL Image对象
        """
        # 移除可能的data URL前缀
        if "," in base64_str:
            base64_str = base64_str.split(",")[1]
        
        image_data = base64.b64decode(base64_str)
        return Image.open(BytesIO(image_data))
    
    @staticmethod
    def image_to_bytes(image: Image.Image, format: str = "PNG") -> bytes:
        """
        将图片转换为字节数据
        
        Args:
            image: PIL Image对象
            format: 图片格式
            
        Returns:
            字节数据
        """
        buffer = BytesIO()
        image.save(buffer, format=format)
        return buffer.getvalue()
    
    @staticmethod
    def bytes_to_image(data: bytes) -> Image.Image:
        """
        将字节数据转换为图片
        
        Args:
            data: 字节数据
            
        Returns:
            PIL Image对象
        """
        return Image.open(BytesIO(data))
    
    @staticmethod
    def get_image_info(image: Image.Image) -> dict:
        """
        获取图片信息
        
        Args:
            image: PIL Image对象
            
        Returns:
            图片信息字典
        """
        return {
            "width": image.width,
            "height": image.height,
            "mode": image.mode,
            "format": image.format,
            "size_bytes": len(ImageUtils.image_to_bytes(image)),
        }
    
    @staticmethod
    def calculate_new_size(
        original_size: Tuple[int, int],
        target_size: Tuple[int, int],
        keep_aspect_ratio: bool = True
    ) -> Tuple[int, int]:
        """
        计算新尺寸
        
        Args:
            original_size: 原始尺寸 (width, height)
            target_size: 目标尺寸 (width, height)
            keep_aspect_ratio: 是否保持宽高比
            
        Returns:
            新尺寸 (width, height)
        """
        if not keep_aspect_ratio:
            return target_size
        
        orig_w, orig_h = original_size
        target_w, target_h = target_size
        
        # 计算缩放比例
        ratio = min(target_w / orig_w, target_h / orig_h)
        
        new_w = int(orig_w * ratio)
        new_h = int(orig_h * ratio)
        
        return (new_w, new_h)
    
    @staticmethod
    def create_canvas(
        size: Tuple[int, int],
        color: Tuple[int, int, int] = (255, 255, 255)
    ) -> Image.Image:
        """
        创建纯色画布
        
        Args:
            size: 画布尺寸 (width, height)
            color: 背景颜色 RGB
            
        Returns:
            PIL Image对象
        """
        return Image.new("RGB", size, color)
    
    @staticmethod
    def center_image_on_canvas(
        image: Image.Image,
        canvas_size: Tuple[int, int],
        background_color: Tuple[int, int, int] = (255, 255, 255)
    ) -> Image.Image:
        """
        将图片居中放置在画布上
        
        Args:
            image: 原始图片
            canvas_size: 画布尺寸
            background_color: 背景颜色
            
        Returns:
            新的图片
        """
        canvas = ImageUtils.create_canvas(canvas_size, background_color)
        
        # 计算居中位置
        x = (canvas_size[0] - image.width) // 2
        y = (canvas_size[1] - image.height) // 2
        
        canvas.paste(image, (x, y))
        return canvas
    
    @staticmethod
    def generate_output_path(
        input_path: Union[str, Path],
        output_dir: Union[str, Path],
        suffix: str = "_processed",
        new_ext: Optional[str] = None
    ) -> Path:
        """
        生成输出文件路径
        
        Args:
            input_path: 输入文件路径
            output_dir: 输出目录
            suffix: 文件名后缀
            new_ext: 新扩展名（可选）
            
        Returns:
            输出文件路径
        """
        input_path = Path(input_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        stem = input_path.stem
        ext = new_ext or input_path.suffix
        
        return output_dir / f"{stem}{suffix}{ext}"
    
    @staticmethod
    def get_file_hash(path: Union[str, Path]) -> str:
        """
        计算文件MD5哈希值
        
        Args:
            path: 文件路径
            
        Returns:
            MD5哈希字符串
        """
        path = Path(path)
        hash_md5 = hashlib.md5()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()


class ProgressTracker:
    """进度追踪器"""
    
    def __init__(self, total: int, task_id: str = "default"):
        self.total = total
        self.current = 0
        self.task_id = task_id
        self.start_time = datetime.now()
        self.errors: List[dict] = []
        self.completed: List[str] = []
        self._callbacks: List[callable] = []
    
    def add_callback(self, callback: callable):
        """添加进度回调函数"""
        self._callbacks.append(callback)
    
    def update(self, increment: int = 1, message: str = ""):
        """更新进度"""
        self.current += increment
        progress_data = self.get_progress()
        progress_data["message"] = message
        
        for callback in self._callbacks:
            try:
                callback(progress_data)
            except Exception as e:
                logger.error(f"Progress callback error: {e}")
    
    def add_error(self, filename: str, error: str):
        """记录错误"""
        self.errors.append({
            "filename": filename,
            "error": error,
            "time": datetime.now().isoformat()
        })
    
    def add_completed(self, filename: str):
        """记录完成的文件"""
        self.completed.append(filename)
    
    def get_progress(self) -> dict:
        """获取当前进度信息"""
        elapsed = (datetime.now() - self.start_time).total_seconds()
        percentage = (self.current / self.total * 100) if self.total > 0 else 0
        
        # 估算剩余时间
        if self.current > 0:
            eta = (elapsed / self.current) * (self.total - self.current)
        else:
            eta = 0
        
        return {
            "task_id": self.task_id,
            "total": self.total,
            "current": self.current,
            "percentage": round(percentage, 1),
            "elapsed_seconds": round(elapsed, 1),
            "eta_seconds": round(eta, 1),
            "errors_count": len(self.errors),
            "completed_count": len(self.completed),
        }
    
    def get_summary(self) -> dict:
        """获取处理摘要"""
        return {
            **self.get_progress(),
            "errors": self.errors,
            "completed": self.completed,
        }


class AsyncRetry:
    """异步重试装饰器"""
    
    def __init__(
        self,
        max_retries: int = 3,
        delay: float = 1.0,
        backoff: float = 2.0,
        exceptions: Tuple = (Exception,)
    ):
        self.max_retries = max_retries
        self.delay = delay
        self.backoff = backoff
        self.exceptions = exceptions
    
    def __call__(self, func):
        async def wrapper(*args, **kwargs):
            last_exception = None
            delay = self.delay
            
            for attempt in range(self.max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                except self.exceptions as e:
                    last_exception = e
                    if attempt < self.max_retries:
                        logger.warning(
                            f"Attempt {attempt + 1}/{self.max_retries + 1} failed: {e}. "
                            f"Retrying in {delay}s..."
                        )
                        await asyncio.sleep(delay)
                        delay *= self.backoff
                    else:
                        logger.error(f"All {self.max_retries + 1} attempts failed")
            
            raise last_exception
        
        return wrapper


def batch_generator(items: List, batch_size: int) -> Generator:
    """
    批量生成器
    
    Args:
        items: 项目列表
        batch_size: 批量大小
        
    Yields:
        批量项目列表
    """
    for i in range(0, len(items), batch_size):
        yield items[i:i + batch_size]
