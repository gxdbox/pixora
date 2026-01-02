#!/usr/bin/env python3
"""
ComfyUI 连接测试脚本
"""
import asyncio
import httpx
import os

COMFYUI_URL = "http://127.0.0.1:8188"

async def test_comfyui():
    print("=" * 50)
    print("ComfyUI 连接测试")
    print("=" * 50)
    
    # 检查代理设置
    http_proxy = os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY")
    if http_proxy:
        print(f"\n⚠️  检测到 HTTP 代理: {http_proxy}")
        print("   这可能会导致本地服务连接失败")
    
    print(f"\n目标地址: {COMFYUI_URL}")
    
    # 测试1: 使用默认设置（可能走代理）
    print("\n--- 测试1: 默认设置 ---")
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(f"{COMFYUI_URL}/system_stats")
            if response.status_code == 200:
                print("✅ 连接成功!")
                data = response.json()
                print(f"   系统信息: {data}")
            else:
                print(f"❌ 连接失败: HTTP {response.status_code}")
    except Exception as e:
        print(f"❌ 连接失败: {e}")
    
    # 测试2: 禁用代理和环境变量
    print("\n--- 测试2: 禁用代理 (proxy=None, trust_env=False) ---")
    try:
        async with httpx.AsyncClient(timeout=5, proxy=None, trust_env=False) as client:
            response = await client.get(f"{COMFYUI_URL}/system_stats")
            if response.status_code == 200:
                print("✅ 连接成功!")
                data = response.json()
                print(f"   系统信息: {data}")
            else:
                print(f"❌ 连接失败: HTTP {response.status_code}")
    except Exception as e:
        print(f"❌ 连接失败: {e}")
    
    # 测试3: 检查可用的模型
    print("\n--- 测试3: 获取可用模型 ---")
    try:
        async with httpx.AsyncClient(timeout=5, proxy=None) as client:
            response = await client.get(f"{COMFYUI_URL}/object_info/CheckpointLoaderSimple")
            if response.status_code == 200:
                data = response.json()
                checkpoints = data.get("CheckpointLoaderSimple", {}).get("input", {}).get("required", {}).get("ckpt_name", [[]])[0]
                print("✅ 可用的模型:")
                for ckpt in checkpoints[:5]:  # 只显示前5个
                    print(f"   - {ckpt}")
                if len(checkpoints) > 5:
                    print(f"   ... 还有 {len(checkpoints) - 5} 个模型")
            else:
                print(f"❌ 获取失败: HTTP {response.status_code}")
    except Exception as e:
        print(f"❌ 获取失败: {e}")
    
    print("\n" + "=" * 50)

if __name__ == "__main__":
    asyncio.run(test_comfyui())
