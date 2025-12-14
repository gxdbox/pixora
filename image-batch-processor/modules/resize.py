"""
跨境电商批量修图系统 - 尺寸调整模块
支持多种调整模式和平台预设
"""
import sys
from pathlib import Path
from typing import List, Optional, Tuple, Union
from enum import Enum

from PIL import Image

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import RESIZE_CONFIG, PLATFORM_PRESETS
from modules.utils import ImageUtils, setup_logger, ProgressTracker

logger = setup_logger("resize")


class ResizeMode(Enum):
    """尺寸调整模式"""
    FIT = "fit"  # 适应（保持比例，可能有留白）
    FILL = "fill"  # 填充（保持比例，可能裁剪）
    STRETCH = "stretch"  # 拉伸（不保持比例）
    PAD = "pad"  # 填充留白（保持比例，添加背景色）


class InterpolationMethod(Enum):
    """插值方法"""
    NEAREST = "nearest"
    BILINEAR = "bilinear"
    BICUBIC = "bicubic"
    LANCZOS = "lanczos"
    
    def to_pil(self) -> Image.Resampling:
        """转换为PIL重采样方法"""
        mapping = {
            "nearest": Image.Resampling.NEAREST,
            "bilinear": Image.Resampling.BILINEAR,
            "bicubic": Image.Resampling.BICUBIC,
            "lanczos": Image.Resampling.LANCZOS,
        }
        return mapping[self.value]


class ImageResizer:
    """图片尺寸调整器"""
    
    def __init__(
        self,
        default_width: int = RESIZE_CONFIG["default_width"],
        default_height: int = RESIZE_CONFIG["default_height"],
        keep_aspect_ratio: bool = RESIZE_CONFIG["keep_aspect_ratio"],
        interpolation: str = RESIZE_CONFIG["interpolation"]
    ):
        """
        初始化尺寸调整器
        
        Args:
            default_width: 默认目标宽度
            default_height: 默认目标高度
            keep_aspect_ratio: 是否保持宽高比
            interpolation: 插值方法
        """
        self.default_width = default_width
        self.default_height = default_height
        self.keep_aspect_ratio = keep_aspect_ratio
        self.interpolation = InterpolationMethod(interpolation)
    
    def resize(
        self,
        image: Union[Image.Image, str, Path],
        target_size: Tuple[int, int] = None,
        mode: Union[ResizeMode, str] = ResizeMode.FIT,
        background_color: Tuple[int, int, int] = (255, 255, 255),
        interpolation: Union[InterpolationMethod, str] = None
    ) -> Image.Image:
        """
        调整图片尺寸
        
        Args:
            image: 图片或图片路径
            target_size: 目标尺寸 (width, height)
            mode: 调整模式
            background_color: 背景颜色（用于PAD模式）
            interpolation: 插值方法
            
        Returns:
            调整后的图片
        """
        # 加载图片
        if isinstance(image, (str, Path)):
            image = ImageUtils.load_image(image)
        
        # 设置默认值
        target_size = target_size or (self.default_width, self.default_height)
        mode = ResizeMode(mode) if isinstance(mode, str) else mode
        interpolation = InterpolationMethod(interpolation) if isinstance(interpolation, str) \
            else (interpolation or self.interpolation)
        
        target_w, target_h = target_size
        orig_w, orig_h = image.size
        
        logger.info(f"调整尺寸: {orig_w}x{orig_h} -> {target_w}x{target_h} (模式: {mode.value})")
        
        if mode == ResizeMode.STRETCH:
            # 直接拉伸
            result = image.resize(target_size, interpolation.to_pil())
        
        elif mode == ResizeMode.FIT:
            # 适应模式：保持比例，图片完全可见
            ratio = min(target_w / orig_w, target_h / orig_h)
            new_size = (int(orig_w * ratio), int(orig_h * ratio))
            result = image.resize(new_size, interpolation.to_pil())
        
        elif mode == ResizeMode.FILL:
            # 填充模式：保持比例，可能裁剪
            ratio = max(target_w / orig_w, target_h / orig_h)
            new_size = (int(orig_w * ratio), int(orig_h * ratio))
            resized = image.resize(new_size, interpolation.to_pil())
            
            # 居中裁剪
            left = (resized.width - target_w) // 2
            top = (resized.height - target_h) // 2
            result = resized.crop((left, top, left + target_w, top + target_h))
        
        elif mode == ResizeMode.PAD:
            # 填充留白模式：保持比例，添加背景
            ratio = min(target_w / orig_w, target_h / orig_h)
            new_size = (int(orig_w * ratio), int(orig_h * ratio))
            resized = image.resize(new_size, interpolation.to_pil())
            
            # 创建背景画布
            result = Image.new("RGB", target_size, background_color)
            
            # 居中粘贴
            x = (target_w - resized.width) // 2
            y = (target_h - resized.height) // 2
            result.paste(resized, (x, y))
        
        else:
            raise ValueError(f"不支持的调整模式: {mode}")
        
        return result
    
    def resize_for_platform(
        self,
        image: Union[Image.Image, str, Path],
        platform: str,
        image_type: str = "main",
        mode: Union[ResizeMode, str] = ResizeMode.PAD,
        background_color: Tuple[int, int, int] = (255, 255, 255)
    ) -> Image.Image:
        """
        根据平台预设调整图片尺寸
        
        Args:
            image: 图片或图片路径
            platform: 平台名称 (ozon/amazon/shopee/custom)
            image_type: 图片类型 (main/thumbnail)
            mode: 调整模式
            background_color: 背景颜色
            
        Returns:
            调整后的图片
        """
        platform = platform.lower()
        
        if platform not in PLATFORM_PRESETS:
            raise ValueError(f"不支持的平台: {platform}. 支持: {list(PLATFORM_PRESETS.keys())}")
        
        preset = PLATFORM_PRESETS[platform]
        
        if image_type not in preset:
            raise ValueError(f"不支持的图片类型: {image_type}. 支持: {list(preset.keys())}")
        
        target_size = preset[image_type]
        
        logger.info(f"使用 {platform} 平台 {image_type} 预设: {target_size}")
        
        return self.resize(image, target_size, mode, background_color)
    
    def batch_resize(
        self,
        images: List[Union[Image.Image, str, Path]],
        target_size: Tuple[int, int] = None,
        mode: Union[ResizeMode, str] = ResizeMode.FIT,
        background_color: Tuple[int, int, int] = (255, 255, 255)
    ) -> List[Image.Image]:
        """
        批量调整图片尺寸（内存中处理）
        
        Args:
            images: 图片列表
            target_size: 目标尺寸
            mode: 调整模式
            background_color: 背景颜色
            
        Returns:
            调整后的图片列表
        """
        results = []
        for img in images:
            result = self.resize(img, target_size, mode, background_color)
            results.append(result)
        return results
    
    async def process_single(
        self,
        input_path: Union[str, Path],
        output_path: Union[str, Path],
        target_size: Tuple[int, int] = None,
        mode: Union[ResizeMode, str] = ResizeMode.PAD,
        background_color: Tuple[int, int, int] = (255, 255, 255)
    ) -> dict:
        """
        处理单张图片
        
        Args:
            input_path: 输入图片路径
            output_path: 输出图片路径
            target_size: 目标尺寸
            mode: 调整模式
            background_color: 背景颜色
            
        Returns:
            处理结果信息
        """
        input_path = Path(input_path)
        output_path = Path(output_path)
        
        try:
            logger.info(f"处理图片: {input_path.name}")
            
            result = self.resize(
                input_path, target_size, mode, background_color
            )
            
            ImageUtils.save_image(result, output_path)
            
            return {
                "success": True,
                "input": str(input_path),
                "output": str(output_path),
                "target_size": target_size or (self.default_width, self.default_height),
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
        target_size: Tuple[int, int] = None,
        mode: Union[ResizeMode, str] = ResizeMode.PAD,
        background_color: Tuple[int, int, int] = (255, 255, 255),
        progress_callback: Optional[callable] = None
    ) -> List[dict]:
        """
        批量处理图片
        
        Args:
            input_dir: 输入目录
            output_dir: 输出目录
            target_size: 目标尺寸
            mode: 调整模式
            background_color: 背景颜色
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
        
        logger.info(f"找到 {total} 张图片，开始批量调整尺寸...")
        
        # 创建进度追踪器
        tracker = ProgressTracker(total, "resize")
        if progress_callback:
            tracker.add_callback(progress_callback)
        
        results = []
        
        for i, input_path in enumerate(image_files):
            output_path = output_dir / input_path.name
            
            result = await self.process_single(
                input_path, output_path, target_size, mode, background_color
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
    
    async def process_for_platform(
        self,
        input_dir: Union[str, Path],
        output_dir: Union[str, Path],
        platform: str,
        image_type: str = "main",
        mode: Union[ResizeMode, str] = ResizeMode.PAD,
        background_color: Tuple[int, int, int] = (255, 255, 255),
        progress_callback: Optional[callable] = None
    ) -> List[dict]:
        """
        批量处理图片为指定平台尺寸
        
        Args:
            input_dir: 输入目录
            output_dir: 输出目录
            platform: 平台名称
            image_type: 图片类型
            mode: 调整模式
            background_color: 背景颜色
            progress_callback: 进度回调函数
            
        Returns:
            处理结果列表
        """
        platform = platform.lower()
        
        if platform not in PLATFORM_PRESETS:
            raise ValueError(f"不支持的平台: {platform}")
        
        target_size = PLATFORM_PRESETS[platform][image_type]
        
        return await self.process_batch(
            input_dir, output_dir, target_size, mode,
            background_color, progress_callback
        )


# 便捷函数
async def resize_image(
    input_path: Union[str, Path],
    output_path: Union[str, Path],
    width: int,
    height: int,
    mode: str = "pad"
) -> dict:
    """
    便捷函数：调整单张图片尺寸
    """
    resizer = ImageResizer()
    return await resizer.process_single(
        input_path, output_path, (width, height), mode
    )


async def batch_resize(
    input_dir: Union[str, Path],
    output_dir: Union[str, Path],
    width: int,
    height: int,
    mode: str = "pad",
    progress_callback: Optional[callable] = None
) -> List[dict]:
    """
    便捷函数：批量调整尺寸
    """
    resizer = ImageResizer()
    return await resizer.process_batch(
        input_dir, output_dir, (width, height), mode,
        progress_callback=progress_callback
    )


async def resize_for_platform(
    input_dir: Union[str, Path],
    output_dir: Union[str, Path],
    platform: str,
    progress_callback: Optional[callable] = None
) -> List[dict]:
    """
    便捷函数：批量调整为平台尺寸
    """
    resizer = ImageResizer()
    return await resizer.process_for_platform(
        input_dir, output_dir, platform,
        progress_callback=progress_callback
    )
