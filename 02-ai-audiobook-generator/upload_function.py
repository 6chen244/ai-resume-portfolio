# -*- coding: utf-8 -*-
"""
upload_function.py —— 音频样本上传模块（作业提交要求 6.2 / 思考题 6）

声音克隆流程第一步：把用户在界面上传的音频样本送到一个「可公网访问」的地址，
再把 URL 交给复刻服务。支持三种方式，按配置自动选择：
  1. 阿里云 OSS（oss2 SDK + OSS AccessKey，环境变量读取，绝不写入代码）；
  2. 课程提供的上传接口（OSS_UPLOAD_URL，multipart/form-data）；
  3. 仅本地保存（无外部配置时，供课堂演示使用，返回本地路径说明）。
"""
from __future__ import annotations

import shutil
import uuid
from datetime import datetime
from pathlib import Path

import config


def save_local_sample(src_path: str, original_name: str = "sample.wav") -> Path:
    """把 Gradio 上传的临时文件复制一份到项目 outputs/voice_samples，避免被清理。"""
    src = Path(src_path)
    if not src.exists():
        raise FileNotFoundError(f"上传的样本文件不存在：{src_path}")
    suffix = Path(original_name).suffix or src.suffix or ".wav"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = config.SAMPLE_DIR / f"sample_{stamp}_{uuid.uuid4().hex[:6]}{suffix}"
    shutil.copy2(src, dst)
    return dst


def upload_sample_to_oss(local_path: str, original_name: str = "sample.wav") -> str:
    """返回样本的可访问 URL；未配置外部存储时返回本地路径（演示模式）。"""
    local = Path(local_path)

    # 方式 1：阿里云 OSS
    if all([config.OSS_ACCESS_KEY_ID, config.OSS_ACCESS_KEY_SECRET, config.OSS_BUCKET_NAME]):
        try:
            import oss2

            auth = oss2.Auth(config.OSS_ACCESS_KEY_ID, config.OSS_ACCESS_KEY_SECRET)
            bucket = oss2.Bucket(auth, f"https://{config.OSS_ENDPOINT}", config.OSS_BUCKET_NAME)
            key = f"voice_clone/{datetime.now():%Y%m%d}/{uuid.uuid4().hex[:8]}_{Path(original_name).name}"
            bucket.put_object_from_file(key, str(local))
            # 生成一个 24 小时有效的签名链接
            return bucket.sign_url("GET", key, 24 * 3600)
        except ImportError as exc:
            raise RuntimeError("已配置 OSS AccessKey，但未安装 oss2（pip install oss2）") from exc

    # 方式 2：课程提供的 HTTP 上传接口
    upload_url = (config._env("OSS_UPLOAD_URL") or "").strip()
    if upload_url:
        import requests

        with local.open("rb") as f:
            r = requests.post(
                upload_url,
                files={"file": (Path(original_name).name, f, "audio/wav")},
                timeout=config.TTS_TIMEOUT,
            )
        r.raise_for_status()
        body = r.json()
        url = body.get("url") or body.get("audio_url") or body.get("data", {}).get("url")
        if not url:
            raise RuntimeError(f"上传接口未返回 URL：{str(body)[:150]}")
        return url

    # 方式 3：演示模式
    return f"local://{local.resolve()}"
