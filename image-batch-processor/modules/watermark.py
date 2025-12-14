"""
跨境电商批量修图系统 - 去水印模块
使用 Lama Cleaner API 进行智能 inpainting 去水印
"""
import sys
import asyncio
from pathlib import Path
from typing import List, Optional, Tuple, Union
from io import BytesIO

import httpx
import numpy as np
from PIL import Image
import cv2

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import LAMA_CLEANER_URL, LAMA_CLEANER_TIMEOUT, WATERMARK_CONFIG
from modules.utils import ImageUtils, setup_logger, AsyncRetry, ProgressTracker

logger = setup_logger("watermark")


class WatermarkDetector:
    """水印检测器 - 自动检测图片中的水印区域"""
    
    def __init__(self, threshold: float = 0.5):
        """
        初始化水印检测器
        
        Args:
            threshold: 检测阈值
        """
        self.threshold = threshold
    
    def detect(self, image: Image.Image) -> Optional[np.ndarray]:
        """
        检测图片中的水印区域，返回mask
        
        Args:
            image: PIL Image对象
            
        Returns:
            水印区域的mask (numpy array)，如果没有检测到则返回None
        """
        # 转换为numpy数组
        img_array = np.array(image)
        
        # 转换为灰度图
        if len(img_array.shape) == 3:
            gray = cv2.cvtColor(img_array, cv2.COLOR_RGB2GRAY)
        else:
            gray = img_array
        
        # 方法1: 检测高亮区域（常见于白色水印）
        _, bright_mask = cv2.threshold(gray, 240, 255, cv2.THRESH_BINARY)
        
        # 方法2: 检测边缘（水印通常有清晰边缘）
        edges = cv2.Canny(gray, 100, 200)
        
        # 方法3: 检测重复模式（平铺水印）
        # 使用形态学操作检测小的重复元素
        kernel = np.ones((3, 3), np.uint8)
        dilated_edges = cv2.dilate(edges, kernel, iterations=2)
        
        # 合并检测结果
        combined_mask = cv2.bitwise_or(bright_mask, dilated_edges)
        
        # 形态学闭操作，连接相近区域
        kernel_close = np.ones((5, 5), np.uint8)
        mask = cv2.morphologyEx(combined_mask, cv2.MORPH_CLOSE, kernel_close)
        
        # 过滤太小的区域
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        # 创建最终mask
        final_mask = np.zeros_like(mask)
        min_area = image.width * image.height * 0.001  # 最小面积阈值
        
        for contour in contours:
            area = cv2.contourArea(contour)
            if area > min_area:
                cv2.drawContours(final_mask, [contour], -1, 255, -1)
        
        # 如果检测到的区域太大（超过图片50%），可能是误检
        if np.sum(final_mask > 0) > image.width * image.height * 0.5:
            logger.warning("检测到的水印区域过大，可能是误检")
            return None
        
        # 如果没有检测到任何区域
        if np.sum(final_mask > 0) == 0:
            return None
        
        return final_mask
    
    def detect_corners(
        self,
        image: Image.Image,
        corner_ratio: float = 0.15
    ) -> Optional[np.ndarray]:
        """
        检测图片四角的水印（常见位置）
        
        Args:
            image: PIL Image对象
            corner_ratio: 角落区域占比
            
        Returns:
            水印区域的mask
        """
        w, h = image.size
        corner_w = int(w * corner_ratio)
        corner_h = int(h * corner_ratio)
        
        # 定义四个角落区域
        corners = [
            (0, 0, corner_w, corner_h),  # 左上
            (w - corner_w, 0, w, corner_h),  # 右上
            (0, h - corner_h, corner_w, h),  # 左下
            (w - corner_w, h - corner_h, w, h),  # 右下
        ]
        
        img_array = np.array(image)
        gray = cv2.cvtColor(img_array, cv2.COLOR_RGB2GRAY) if len(img_array.shape) == 3 else img_array
        
        mask = np.zeros((h, w), dtype=np.uint8)
        
        for x1, y1, x2, y2 in corners:
            corner_region = gray[y1:y2, x1:x2]
            
            # 检测该区域是否有水印特征
            _, corner_mask = cv2.threshold(corner_region, 240, 255, cv2.THRESH_BINARY)
            
            # 如果有足够的高亮像素，认为有水印
            if np.sum(corner_mask > 0) > corner_w * corner_h * 0.1:
                mask[y1:y2, x1:x2] = corner_mask
        
        if np.sum(mask > 0) == 0:
            return None
        
        return mask


class WatermarkRemover:
    """水印去除器 - 使用 Lama Cleaner API"""
    
    def __init__(
        self,
        api_url: str = LAMA_CLEANER_URL,
        timeout: int = LAMA_CLEANER_TIMEOUT,
        max_retries: int = WATERMARK_CONFIG["max_retries"],
        retry_delay: float = WATERMARK_CONFIG["retry_delay"]
    ):
        """
        初始化水印去除器
        
        Args:
            api_url: Lama Cleaner API地址
            timeout: 请求超时时间
            max_retries: 最大重试次数
            retry_delay: 重试延迟
        """
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.detector = WatermarkDetector(WATERMARK_CONFIG["detection_threshold"])
    
    async def check_service(self) -> bool:
        """检查 Lama Cleaner 服务是否可用"""
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(f"{self.api_url}/")
                return response.status_code == 200
        except Exception as e:
            logger.error(f"Lama Cleaner 服务不可用: {e}")
            return False
    
    @AsyncRetry(max_retries=3, delay=1.0)
    async def _call_lama_api(
        self,
        image: Image.Image,
        mask: np.ndarray
    ) -> Image.Image:
        """
        调用 Lama Cleaner API 进行 inpainting
        
        Args:
            image: 原始图片
            mask: 水印区域mask
            
        Returns:
            处理后的图片
        """
        # 准备图片数据
        img_buffer = BytesIO()
        image.save(img_buffer, format="PNG")
        img_bytes = img_buffer.getvalue()
        
        # 准备mask数据
        mask_image = Image.fromarray(mask)
        mask_buffer = BytesIO()
        mask_image.save(mask_buffer, format="PNG")
        mask_bytes = mask_buffer.getvalue()
        
        # 发送请求
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            files = {
                "image": ("image.png", img_bytes, "image/png"),
                "mask": ("mask.png", mask_bytes, "image/png"),
            }
            
            # Lama Cleaner API 参数
            data = {
                "ldmSteps": 25,
                "ldmSampler": "plms",
                "zitsWireframe": True,
                "hdStrategy": "Crop",
                "hdStrategyCropMargin": 196,
                "hdStrategyCropTrigerSize": 800,
                "hdStrategyResizeLimit": 2048,
            }
            
            response = await client.post(
                f"{self.api_url}/inpaint",
                files=files,
                data=data
            )
            
            if response.status_code != 200:
                raise Exception(f"API请求失败: {response.status_code} - {response.text}")
            
            # 解析响应
            result_image = Image.open(BytesIO(response.content))
            return result_image
    
    async def remove_watermark(
        self,
        image: Union[Image.Image, str, Path],
        mask: Optional[np.ndarray] = None,
        auto_detect: bool = True
    ) -> Tuple[Image.Image, bool]:
        """
        去除图片水印
        
        Args:
            image: 图片或图片路径
            mask: 水印区域mask（可选，如果不提供则自动检测）
            auto_detect: 是否自动检测水印
            
        Returns:
            (处理后的图片, 是否检测到水印)
        """
        # 加载图片
        if isinstance(image, (str, Path)):
            image = ImageUtils.load_image(image)
        
        # 自动检测水印
        if mask is None and auto_detect:
            logger.info("正在自动检测水印区域...")
            mask = self.detector.detect(image)
            
            if mask is None:
                # 尝试检测角落水印
                mask = self.detector.detect_corners(image)
        
        if mask is None:
            logger.info("未检测到水印")
            return image, False
        
        logger.info(f"检测到水印区域，开始去除...")
        
        # 调用API去除水印
        result = await self._call_lama_api(image, mask)
        
        logger.info("水印去除完成")
        return result, True
    
    async def remove_watermark_with_manual_mask(
        self,
        image: Union[Image.Image, str, Path],
        mask_image: Union[Image.Image, str, Path]
    ) -> Image.Image:
        """
        使用手动提供的mask去除水印
        
        Args:
            image: 原始图片
            mask_image: mask图片（白色区域为水印）
            
        Returns:
            处理后的图片
        """
        if isinstance(image, (str, Path)):
            image = ImageUtils.load_image(image)
        
        if isinstance(mask_image, (str, Path)):
            mask_image = ImageUtils.load_image(mask_image)
        
        # 转换mask为numpy数组
        mask = np.array(mask_image.convert("L"))
        
        return await self._call_lama_api(image, mask)
    
    async def process_single(
        self,
        input_path: Union[str, Path],
        output_path: Union[str, Path],
        auto_detect: bool = True
    ) -> dict:
        """
        处理单张图片
        
        Args:
            input_path: 输入图片路径
            output_path: 输出图片路径
            auto_detect: 是否自动检测水印
            
        Returns:
            处理结果信息
        """
        input_path = Path(input_path)
        output_path = Path(output_path)
        
        try:
            logger.info(f"处理图片: {input_path.name}")
            
            image = ImageUtils.load_image(input_path)
            result, watermark_found = await self.remove_watermark(
                image, auto_detect=auto_detect
            )
            
            ImageUtils.save_image(result, output_path)
            
            return {
                "success": True,
                "input": str(input_path),
                "output": str(output_path),
                "watermark_found": watermark_found,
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
        auto_detect: bool = True,
        progress_callback: Optional[callable] = None
    ) -> List[dict]:
        """
        批量处理图片
        
        Args:
            input_dir: 输入目录
            output_dir: 输出目录
            auto_detect: 是否自动检测水印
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
        
        logger.info(f"找到 {total} 张图片，开始批量去水印...")
        
        # 创建进度追踪器
        tracker = ProgressTracker(total, "watermark_removal")
        if progress_callback:
            tracker.add_callback(progress_callback)
        
        results = []
        
        for i, input_path in enumerate(image_files):
            output_path = output_dir / input_path.name
            
            result = await self.process_single(
                input_path, output_path, auto_detect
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
async def remove_watermark(
    input_path: Union[str, Path],
    output_path: Union[str, Path],
    auto_detect: bool = True
) -> dict:
    """
    便捷函数：去除单张图片水印
    """
    remover = WatermarkRemover()
    return await remover.process_single(input_path, output_path, auto_detect)


async def batch_remove_watermark(
    input_dir: Union[str, Path],
    output_dir: Union[str, Path],
    auto_detect: bool = True,
    progress_callback: Optional[callable] = None
) -> List[dict]:
    """
    便捷函数：批量去除水印
    """
    remover = WatermarkRemover()
    return await remover.process_batch(
        input_dir, output_dir, auto_detect, progress_callback
    )
