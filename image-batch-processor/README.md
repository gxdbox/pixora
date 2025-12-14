# 跨境电商批量修图系统

一个本地运行的自动修图系统，支持 Ozon、Amazon、Shopee 等跨境电商平台的图片批量处理。

## 功能特性

- **去水印** - 自动检测并去除图片水印（使用 Lama Cleaner）
- **扩图** - 扩展图片边界，支持白底/模糊/真实场景三种模式
- **尺寸调整** - 调整图片到指定尺寸，支持多种调整模式
- **批量处理** - 支持批量处理大量图片
- **Web UI** - 图形化界面，在浏览器中操作
- **实时进度** - WebSocket 实时显示处理进度和日志
- **平台预设** - 内置 Ozon、Amazon、Shopee 平台尺寸预设

## 系统要求

- Python 3.10+
- Lama Cleaner（去水印功能，端口 8080）
- ComfyUI（真实场景扩图功能，端口 8188）

## 快速开始

### 1. 安装依赖

```bash
cd image-batch-processor
pip install -r requirements.txt
```

### 2. 启动外部服务（可选）

#### Lama Cleaner（去水印）

```bash
# 安装
pip install lama-cleaner

# 启动
lama-cleaner --model=lama --device=cpu --port=8080
```

#### ComfyUI（真实场景扩图）

```bash
# 按照 ComfyUI 官方文档安装并启动
# 默认端口 8188
```

### 3. 启动系统

```bash
python main.py
```

或者指定端口：

```bash
python main.py --host 0.0.0.0 --port 8000
```

### 4. 访问 Web UI

打开浏览器访问：http://127.0.0.1:8000

## 项目结构

```
image-batch-processor/
├── main.py              # 主入口，FastAPI 服务器
├── config.py            # 配置文件
├── requirements.txt     # Python 依赖
├── README.md            # 说明文档
├── modules/
│   ├── __init__.py
│   ├── watermark.py     # 去水印模块
│   ├── outpaint.py      # 扩图模块
│   ├── resize.py        # 尺寸调整模块
│   ├── pipeline.py      # 任务编排模块
│   └── utils.py         # 工具函数
├── static/
│   ├── css/
│   │   └── custom.css   # 自定义样式
│   └── js/
│       └── app.js       # 前端脚本
├── templates/
│   └── index.html       # Web UI 模板
└── logs/                # 日志目录
```

## 使用说明

### Web UI 操作

1. **输入目录** - 填写包含待处理图片的文件夹路径
2. **输出目录** - 填写处理后图片的保存路径
3. **处理步骤** - 勾选需要执行的处理步骤
4. **扩图比例** - 设置扩图的比例（1.0-2.0）
5. **扩图模式** - 选择扩图模式
   - 白底扩图：用白色填充扩展区域
   - 模糊边缘：用模糊的边缘填充
   - 真实场景：使用 AI 生成真实内容（需要 ComfyUI）
6. **目标尺寸** - 设置最终输出的图片尺寸
7. **平台预设** - 快速选择平台推荐尺寸
8. 点击"开始处理"按钮

### API 调用

```python
import httpx

# 启动处理任务
response = httpx.post("http://127.0.0.1:8000/api/process", json={
    "input_dir": "/path/to/input",
    "output_dir": "/path/to/output",
    "steps": ["watermark", "outpaint", "resize"],
    "outpaint_ratio": 1.2,
    "outpaint_mode": "white",
    "resize_width": 1200,
    "resize_height": 1200
})

print(response.json())
```

### 命令行参数

```bash
python main.py --help

# 参数说明：
#   --host      服务器地址（默认 127.0.0.1）
#   --port      服务器端口（默认 8000）
#   --reload    开发模式，自动重载代码
```

## 配置说明

编辑 `config.py` 文件可以修改默认配置：

```python
# 外部服务地址
LAMA_CLEANER_URL = "http://localhost:8080"
COMFYUI_URL = "http://localhost:8188"

# 默认处理参数
WATERMARK_CONFIG = {
    "detection_threshold": 0.5,
    "max_retries": 3,
}

OUTPAINT_CONFIG = {
    "default_ratio": 1.2,
    "mode": "white",
}

RESIZE_CONFIG = {
    "default_width": 1200,
    "default_height": 1200,
    "keep_aspect_ratio": True,
}

# 平台预设尺寸
PLATFORM_PRESETS = {
    "ozon": {"main": (1200, 1200)},
    "amazon": {"main": (2000, 2000)},
    "shopee": {"main": (800, 800)},
}
```

## 支持的图片格式

- JPEG (.jpg, .jpeg)
- PNG (.png)
- WebP (.webp)
- BMP (.bmp)
- TIFF (.tiff)

## 注意事项

1. **去水印功能**需要启动 Lama Cleaner 服务
2. **真实场景扩图**需要启动 ComfyUI 服务
3. 白底扩图和模糊边缘扩图不需要外部服务
4. 处理大量图片时建议使用 SSD 存储
5. 日志文件保存在 `logs/` 目录

## 常见问题

### Q: 去水印效果不好怎么办？

A: 可以调整 `config.py` 中的 `detection_threshold` 参数，或者使用手动 mask 模式。

### Q: 扩图后图片质量下降？

A: 尝试使用"真实场景"扩图模式，需要启动 ComfyUI 服务。

### Q: 处理速度慢？

A: 可以调整 `config.py` 中的 `MAX_WORKERS` 参数增加并发数。

## 技术栈

- **后端**: Python 3.10+, FastAPI, asyncio
- **前端**: Jinja2, TailwindCSS, HTMX
- **图像处理**: Pillow, OpenCV
- **AI 服务**: Lama Cleaner, ComfyUI

## License

MIT License
