# -*- coding: utf-8 -*-
"""
voice_clone.py —— 自定义克隆音色模块（作业要求 1.5「建议增加克隆到自己的声音」/ 思考题 6）

真实链路：上传样本 → 获得公网 URL → 调用声音复刻服务 → 拿到新音色 ID
          → 注册到运行时音色表 → 界面下拉框即时出现新选项。
演示链路：未配置 DASHSCOPE_API_KEY / OSS 时，仍完整走「上传 + 保存 + 注册」，
          把复刻音色映射到所选基础音色，并在状态栏明确标注为演示模式。
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import config
import upload_function


def register_runtime_voice(label: str, voice_id: str, desc: str) -> str:
    """把一个新音色注册进运行时音色表，供下拉框刷新。"""
    config.RUNTIME_VOICES[label] = {
        "edge": voice_id,
        "ds": voice_id,
        "group": "自定义克隆",
        "desc": desc,
    }
    return label


def _request_enrollment(audio_url: str, voice_name: str) -> str:
    """调用声音复刻服务，返回新建的音色 ID。地址由环境变量提供，避免硬编码。"""
    import requests

    url = (config._env("VOICE_CLONE_URL") or "").strip()
    if not url:
        raise RuntimeError("未配置 VOICE_CLONE_URL（课程提供的声音复刻接口地址）")
    headers = {"Content-Type": "application/json"}
    if config.TTS_API_KEY:
        headers["Authorization"] = f"Bearer {config.TTS_API_KEY}"
    payload = {
        "model": config.VOICE_CLONE_MODEL,
        "audio_url": audio_url,
        "voice_name": voice_name,
        "target_model": config.DASHSCOPE_TTS_MODEL,
    }
    r = requests.post(url, headers=headers, json=payload, timeout=config.TTS_TIMEOUT)
    r.raise_for_status()
    body = r.json()
    voice_id = (
        body.get("voice_id") or body.get("voice") or
        body.get("output", {}).get("voice_id") or body.get("data", {}).get("voice_id")
    )
    if not voice_id:
        raise RuntimeError(f"复刻服务未返回音色 ID：{str(body)[:150]}")
    return str(voice_id)


def clone_voice_predict(
    sample_path: str | None,
    voice_name: str,
    base_voice_label: str,
) -> tuple[str, str, list[str], str]:
    """
    返回 (新选项名, 状态文本, 新的下拉 choices, 选中的值)。
    界面拿到后可直接更新 gr.Dropdown。
    """
    if not sample_path:
        return "", "❌ 请先上传一段自己的清晰人声样本（建议 10—30 秒、单声道、无明显背景音）。", config.voice_choices(), base_voice_label
    name = (voice_name or "").strip() or f"我的声音_{datetime.now():%H%M%S}"
    if len(name) > 24:
        return "", "❌ 音色名称请控制在 24 字以内。", config.voice_choices(), base_voice_label
    if any(ch in name for ch in "<>/\\{}[]"):
        return "", "❌ 音色名称包含非法字符。", config.voice_choices(), base_voice_label

    try:
        local = upload_function.save_local_sample(sample_path, Path(sample_path).name)
        audio_url = upload_function.upload_sample_to_oss(str(local), local.name)
    except Exception as exc:
        return "", f"❌ 样本保存/上传失败：{type(exc).__name__}: {exc}", config.voice_choices(), base_voice_label

    can_enroll = bool(
        config.TTS_API_KEY and config._env("VOICE_CLONE_URL") and not audio_url.startswith("local://")
    )
    if can_enroll:
        try:
            voice_id = _request_enrollment(audio_url, name)
            mode_note = "✅ 真实声音复刻成功"
        except Exception as exc:
            voice_id = config.resolve_voice_id(base_voice_label)
            mode_note = f"⚠️ 复刻接口调用失败（{type(exc).__name__}: {str(exc)[:100]}），已降级为演示音色"
    else:
        voice_id = config.resolve_voice_id(base_voice_label)
        mode_note = (
            "ℹ️ 演示模式：样本已保存到 outputs/voice_samples；"
            "配置 DASHSCOPE_API_KEY + OSS AccessKey + VOICE_CLONE_URL 后即可执行真实复刻。"
            "当前音色映射到所选基础音色，可立即试听完整流程。"
        )

    label = f"【自定义克隆】{name}"
    desc = f"由样本 {local.name} 创建（{mode_note.split('：')[0]}）"
    register_runtime_voice(label, voice_id, desc)
    status = (
        f"{mode_note}｜音色名称：{name}｜音色 ID：{voice_id}｜样本：{local.name}"
        f"（{local.stat().st_size / 1024:.0f} KB）"
    )
    return label, status, config.voice_choices(), label
