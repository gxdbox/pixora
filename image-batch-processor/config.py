"""
跨境电商批量修图系统 - 配置文件
支持 Ozon、Amazon、Shopee 等平台
"""
import os
from pathlib import Path

# 项目根目录
BASE_DIR = Path(__file__).parent.absolute()

# 日志目录
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

# 临时文件目录
TEMP_DIR = BASE_DIR / "temp"
TEMP_DIR.mkdir(exist_ok=True)

# ==================== 外部服务配置 ====================

# Lama Cleaner 配置 (去水印)
LAMA_CLEANER_URL = os.getenv("LAMA_CLEANER_URL", "http://localhost:8080")
LAMA_CLEANER_TIMEOUT = 60  # 秒

# ComfyUI 配置 (扩图)
COMFYUI_URL = os.getenv("COMFYUI_URL", "http://localhost:8188")
COMFYUI_TIMEOUT = 120  # 秒
COMFYUI_WORKFLOW_PATH = os.getenv(
    "COMFYUI_WORKFLOW_PATH", 
    "/Users/pony/Documents/code/ai/comFuUI/ComfyUI/user/default/workflows/extendPic.json"
)

# ==================== 处理参数默认值 ====================

# 去水印默认配置
WATERMARK_CONFIG = {
    "detection_threshold": 0.5,  # 水印检测阈值
    "inpaint_radius": 3,  # 修复半径
    "max_retries": 3,  # 最大重试次数
    "retry_delay": 1,  # 重试延迟(秒)
}

# 扩图默认配置
OUTPAINT_CONFIG = {
    "default_ratio": 1.2,  # 默认扩图比例
    "mode": "white",  # 扩图模式: white(白底) / realistic(真实场景)
    "quality": 95,  # 输出质量
}

# 尺寸调整默认配置
RESIZE_CONFIG = {
    "default_width": 1200,
    "default_height": 1200,
    "keep_aspect_ratio": True,  # 保持宽高比
    "interpolation": "lanczos",  # 插值方法: nearest/bilinear/bicubic/lanczos
}

# ==================== 平台预设尺寸 ====================

PLATFORM_PRESETS = {
    "ozon": {
        "main": (900, 1200),
        "thumbnail": (200, 200),
    },
    "amazon": {
        "main": (2000, 2000),
        "thumbnail": (500, 500),
    },
    "shopee": {
        "main": (800, 800),
        "thumbnail": (200, 200),
    },
    "custom": {
        "main": (1200, 1200),
        "thumbnail": (300, 300),
    },
}

# ==================== 处理配置 ====================

# 支持的图片格式
SUPPORTED_FORMATS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"}

# 并发处理配置
MAX_WORKERS = os.cpu_count() or 4  # 最大工作线程数
BATCH_SIZE = 1  # 批处理大小（ComfyUI 只能串行处理，设置为1）

# 日志配置
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
LOG_LEVEL = "INFO"
