# -*- coding: utf-8 -*-
"""
tts_engine.py —— 文本转语音模块（作业要求 1.7 / 思考题 3）

支持四条通道，按配置自动选择，任一失败都会逐级降级，保证「一定有音频」：
  1. dashscope          —— 阿里云百炼 CosyVoice / Sambert 语音合成（需 DASHSCOPE_API_KEY）
  2. openai_compatible  —— 课程提供的 OpenAI 风格 /v1/audio/speech 兼容接口（需 TTS_BASE_URL）
  3. edge               —— edge-tts 在线神经网络中文语音（无需密钥，本机实测可用）
  4. demo               —— 纯本地波形合成（完全离线时的最后兜底）

长文本处理（思考题 3）：按标点切分为 <= TTS_MAX_CHARS_PER_CHUNK 字的片段，
逐段合成后用 pydub / 二进制拼接成单个 mp3，规避模型单次长度上限。

对外主函数：synthesize_speech_predict(...)
"""
from __future__ import annotations

import asyncio
import io
import math
import os
import re
import struct
import time
import wave
from datetime import datetime
from pathlib import Path

import config

# ------------------------------------------------------------------ 文本分段
_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?；;\n])")


def split_text(text: str, max_chars: int | None = None) -> list[str]:
    """按句子边界把长文本切成若干段，尽量不拆开一句话。"""
    limit = max_chars or config.TTS_MAX_CHARS_PER_CHUNK
    text = re.sub(r"\n{2,}", "\n", (text or "").strip())
    if not text:
        return []
    pieces, buf = [], ""
    for sentence in _SENTENCE_SPLIT.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(buf) + len(sentence) <= limit:
            buf += sentence
        else:
            if buf:
                pieces.append(buf)
            # 极长单句再按长度硬切
            while len(sentence) > limit:
                pieces.append(sentence[:limit])
                sentence = sentence[limit:]
            buf = sentence
    if buf:
        pieces.append(buf)
    return [p for p in pieces if p.strip()]


# ------------------------------------------------------------------ 各通道实现
async def _edge_chunk(text: str, voice_id: str, rate: str) -> bytes:
    import edge_tts

    communicate = edge_tts.Communicate(text=text, voice=voice_id, rate=rate)
    buf = bytearray()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio" and chunk.get("data"):
            buf.extend(chunk["data"])
    if not buf:
        raise RuntimeError("edge-tts 未返回音频数据")
    return bytes(buf)


def _edge_synthesize(chunks: list[str], voice_id: str, rate: str) -> list[bytes]:
    async def _run() -> list[bytes]:
        out = []
        for c in chunks:
            out.append(await _edge_chunk(c, voice_id, rate))
        return out

    return asyncio.run(_run())


def _dashscope_synthesize(chunks: list[str], voice_id: str) -> list[bytes]:
    """阿里云百炼语音合成。若课程使用的 SDK 版本不同，只需改这三行调用。"""
    import dashscope

    dashscope.api_key = config.TTS_API_KEY
    results: list[bytes] = []
    try:
        from dashscope.audio.tts_v2 import SpeechSynthesizer  # CosyVoice 风格

        for c in chunks:
            synth = SpeechSynthesizer(model=config.DASHSCOPE_TTS_MODEL, voice=voice_id)
            data = synth.call(c)
            results.append(_as_audio_bytes(data))
    except ImportError:
        from dashscope.audio.tts import SpeechSynthesizer  # Sambert 风格

        for c in chunks:
            r = SpeechSynthesizer.call(
                model=config.DASHSCOPE_TTS_MODEL, text=c, voice=voice_id, format="mp3"
            )
            data = r.get_audio_data() if hasattr(r, "get_audio_data") else r.output.audio
            results.append(_as_audio_bytes(data))
    return results


def _as_audio_bytes(data) -> bytes:
    """把 SDK 返回的 bytes / 音频 URL 统一转成 mp3 字节。"""
    if isinstance(data, (bytes, bytearray)):
        return bytes(data)
    if isinstance(data, str):
        import requests

        if data.startswith("http"):
            r = requests.get(data, timeout=config.TTS_TIMEOUT)
            r.raise_for_status()
            return r.content
        raise RuntimeError(f"SDK 返回了无法识别的音频数据：{data[:80]}")
    raise RuntimeError("语音合成返回为空")


def _compatible_synthesize(chunks: list[str], voice_id: str, speed: float) -> list[bytes]:
    """课程提供的 OpenAI 风格 /v1/audio/speech 兼容接口。"""
    import requests

    url = config.TTS_BASE_URL.rstrip("/") + "/audio/speech"
    headers = {"Content-Type": "application/json"}
    if config.TTS_API_KEY:
        headers["Authorization"] = f"Bearer {config.TTS_API_KEY}"
    results = []
    for c in chunks:
        payload = {
            "model": config.TTS_MODEL,
            "input": c,
            "voice": voice_id,
            "response_format": "mp3",
            "speed": speed,
        }
        r = requests.post(url, headers=headers, json=payload, timeout=config.TTS_TIMEOUT)
        r.raise_for_status()
        ctype = r.headers.get("Content-Type", "")
        if "json" in ctype:
            body = r.json()
            audio_url = body.get("audio_url") or body.get("url") or body.get("data", [{}])[0].get("url")
            if not audio_url:
                raise RuntimeError(f"兼容接口未返回音频地址：{str(body)[:150]}")
            results.append(requests.get(audio_url, timeout=config.TTS_TIMEOUT).content)
        else:
            results.append(r.content)
    return results


def _demo_wave_bytes(text: str, voice_id: str) -> bytes:
    """完全离线兜底：生成一段带语调起伏的可播放 wav（用 mp3 后缀由调用方避免）。"""
    sample_rate = 22050
    n = max(1, min(600, len(text)))
    base = 180 + (sum(ord(ch) for ch in voice_id) % 90)
    samples = []
    for i in range(int(sample_rate * min(12.0, max(1.2, n * 0.03)))):
        t = i / sample_rate
        # 用音节节奏模拟朗读的抑扬，不是静音
        syllable = int(t * 5) % 12
        freq = base * (1 + 0.06 * math.sin(syllable * 1.7))
        env = 0.35 * (0.5 + 0.5 * math.sin(2 * math.pi * 0.8 * t))
        samples.append(int(12000 * env * math.sin(2 * math.pi * freq * t)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(b"".join(struct.pack("<h", s) for s in samples))
    return buf.getvalue()


# ------------------------------------------------------------------ 音频拼接
def _concat_audio(parts: list[bytes], out_path: Path, fmt: str = "mp3") -> Path:
    """优先用 pydub 正规拼接；ffmpeg 不可用时退化为 MP3 帧直接拼接。"""
    if not parts:
        raise RuntimeError("没有可拼接的音频片段")
    if len(parts) == 1:
        out_path.write_bytes(parts[0])
        return out_path
    try:
        from pydub import AudioSegment

        merged = AudioSegment.from_file(io.BytesIO(parts[0]), format=fmt)
        for p in parts[1:]:
            merged += AudioSegment.from_file(io.BytesIO(p), format=fmt)
        merged.export(out_path, format=fmt)
        return out_path
    except Exception:
        # MP3 是帧流，按帧顺序直接拼接仍可正常播放
        out_path.write_bytes(b"".join(parts))
        return out_path


def audio_duration_seconds(path: Path) -> float:
    try:
        from pydub import AudioSegment

        return round(len(AudioSegment.from_file(path)) / 1000.0, 1)
    except Exception:
        return round(path.stat().st_size / 16000.0, 1)  # 粗估 128kbps


# ------------------------------------------------------------------ 对外入口
def synthesize_speech_predict(
    story_text: str,
    voice_label: str = config.DEFAULT_VOICE,
    speed_pct: int = 0,
    custom_voice_id: str = "",
) -> tuple[str, str]:
    """
    作业提示 8.2：语音合成逻辑统一封装为 synthesize_speech_predict(...)。

    story_text     —— 故事正文（来自故事生成函数，体现「文本生成 → 语音合成」串联）
    voice_label    —— 界面上的声音选项名，内部解析为具体音色 ID
    speed_pct      —— 语速调整百分比（-30 ~ +30）
    返回 (audio_file_path, status_message)，路径可直接交给 gr.Audio 播放。
    """
    text = (story_text or "").strip()
    if not text:
        return "", "❌ 故事文本为空，无法合成语音，请先生成故事。"
    if len(text) > 20000:
        return "", "❌ 故事文本过长（超过 20000 字），请缩短字数后重试。"

    voice_id = custom_voice_id or config.resolve_voice_id(voice_label)
    profile = config.voice_profile(voice_label)
    rate = f"{int(max(-30, min(30, speed_pct))):+d}%"
    speed = 1.0 + int(speed_pct) / 100.0
    chunks = split_text(text)
    provider = config.effective_tts_provider()
    t0 = time.time()
    notes: list[str] = []

    chain = {
        "dashscope": ["dashscope", "openai_compatible", "edge"],
        "openai_compatible": ["openai_compatible", "edge"],
        "edge": ["edge"],
        "demo": ["demo"],
    }.get(provider, ["edge"])

    parts: list[bytes] = []
    is_wav = False
    used = ""
    for candidate in chain:
        try:
            if candidate == "dashscope":
                parts = _dashscope_synthesize(chunks, voice_id)
            elif candidate == "openai_compatible":
                if not config.TTS_BASE_URL:
                    raise RuntimeError("未配置 TTS_BASE_URL")
                parts = _compatible_synthesize(chunks, voice_id, speed)
            elif candidate == "edge":
                parts = _edge_synthesize(chunks, voice_id, rate)
            else:
                parts = [_demo_wave_bytes(text, voice_id)]
                is_wav = True
            used = candidate
            break
        except Exception as exc:
            notes.append(f"{candidate} 失败（{type(exc).__name__}：{str(exc)[:90]}）")
            continue

    if not parts:
        parts = [_demo_wave_bytes(text, voice_id)]
        used, is_wav = "demo（离线波形）", True
        notes.append("所有在线通道均不可用，已使用本地波形兜底。")

    ext = "wav" if is_wav else "mp3"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_voice = re.sub(r"[^\w\u4e00-\u9fff]+", "_", voice_label)[:24] or "voice"
    out_path = config.AUDIO_DIR / f"story_{stamp}_{safe_voice}.{ext}"
    try:
        _concat_audio(parts, out_path, "wav" if is_wav else "mp3")
    except Exception as exc:
        return "", f"❌ 音频文件保存失败：{type(exc).__name__}: {exc}"

    dur = audio_duration_seconds(out_path)
    status = (
        f"✅ 语音合成完成｜通道：{used}｜音色 ID：{voice_id}"
        f"（{profile['desc']}）｜语速 {rate}｜长文本分 {len(chunks)} 段合成并拼接"
        f"｜时长约 {dur}s｜文件 {out_path.name}｜耗时 {time.time() - t0:.1f}s"
    )
    if notes:
        status += "｜降级记录：" + "；".join(notes)
    return str(out_path), status
