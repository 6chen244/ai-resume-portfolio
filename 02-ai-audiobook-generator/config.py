# -*- coding: utf-8 -*-
"""
config.py —— 全局配置：环境变量、路径、故事类型、音色表

安全约定（对应作业 6.6 与思考题 10）：
    所有 API Key / AccessKey 一律从 .env 或系统环境变量读取，
    代码中不出现任何真实密钥；.env 已加入 .gitignore 建议清单。
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------- 路径
BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "outputs"
AUDIO_DIR = OUTPUT_DIR / "audio"
STORY_DIR = OUTPUT_DIR / "stories"
REPORT_DIR = OUTPUT_DIR / "reports"
SCREENSHOT_DIR = BASE_DIR / "screenshots"
SAMPLE_DIR = OUTPUT_DIR / "voice_samples"
for _d in (OUTPUT_DIR, AUDIO_DIR, STORY_DIR, REPORT_DIR, SCREENSHOT_DIR, SAMPLE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# 加载同目录下的 .env（系统环境变量优先级更高，override=False）
load_dotenv(BASE_DIR / ".env", override=False)


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


# ---------------------------------------------------------------- 大语言模型
LLM_API_KEY = (
    _env("OPENAI_API_KEY")
    or _env("LLM_API_KEY")
    or _env("DASHSCOPE_API_KEY")
)
LLM_BASE_URL = (
    _env("OPENAI_BASE_URL")
    or _env("LLM_BASE_URL")
    or "https://dashscope.aliyuncs.com/compatible-mode/v1"
)
LLM_MODEL = _env("LLM_MODEL", "qwen-plus")
LLM_TEMPERATURE = _env_float("LLM_TEMPERATURE", 0.85)
LLM_MAX_TOKENS = _env_int("LLM_MAX_TOKENS", 4096)
LLM_TIMEOUT = _env_int("LLM_TIMEOUT", 90)

# 未配置任何密钥时自动进入「课堂演示模式」：本地故事引擎 + 在线免费 TTS
OFFLINE_MODE = not bool(LLM_API_KEY)

# ---------------------------------------------------------------- 语音合成
# auto: 有 DASHSCOPE_API_KEY 走 dashscope；有 TTS_BASE_URL 走兼容接口；否则 edge
TTS_PROVIDER = _env("TTS_PROVIDER", "auto").lower()
TTS_API_KEY = _env("TTS_API_KEY") or _env("DASHSCOPE_API_KEY") or LLM_API_KEY
TTS_BASE_URL = _env("TTS_BASE_URL")           # 课程提供的兼容 TTS 服务地址
TTS_MODEL = _env("TTS_MODEL", "cosyvoice-v2")
DASHSCOPE_TTS_MODEL = _env("DASHSCOPE_TTS_MODEL", TTS_MODEL)
TTS_TIMEOUT = _env_int("TTS_TIMEOUT", 120)
TTS_MAX_CHARS_PER_CHUNK = _env_int("TTS_MAX_CHARS_PER_CHUNK", 600)  # 长文本分段阈值
TTS_SPEED = _env("TTS_SPEED", "+0%")           # edge-tts 语速，如 +10% / -10%

# ---------------------------------------------------------------- 声音克隆（可选）
OSS_ACCESS_KEY_ID = _env("OSS_ACCESS_KEY_ID")
OSS_ACCESS_KEY_SECRET = _env("OSS_ACCESS_KEY_SECRET")
OSS_BUCKET_NAME = _env("OSS_BUCKET_NAME")
OSS_ENDPOINT = _env("OSS_ENDPOINT", "oss-cn-hangzhou.aliyuncs.com")
VOICE_CLONE_MODEL = _env("VOICE_CLONE_MODEL", "cosyvoice-v2")

# ---------------------------------------------------------------- 界面常量
STORY_TYPES = [
    "童话故事", "冒险故事", "科幻故事", "历史故事", "寓言故事",
    "悬疑故事", "励志故事", "奇幻故事", "校园故事", "商业传奇",
]

AUDIENCES = ["儿童（6-12 岁）", "青少年", "大学生", "成人读者", "商业演讲听众"]

STYLE_HINTS = {
    "儿童（6-12 岁）": "用词简单、句子短、多拟声词与对话，情节明亮，无恐怖或暴力描写",
    "青少年": "节奏明快，突出友情、勇气与自我发现，可以有轻微悬念",
    "大学生": "语言有文学质感，允许思辨与留白，可探讨选择与代价",
    "成人读者": "克制、含蓄，重视细节与人物心理，结局可以有余味",
    "商业演讲听众": "以案例和转折推进，结尾凝练成一句可引用的洞察",
}

TOPIC_EXAMPLES = {
    "童话故事": "勇敢的小动物、魔法森林、公主与骑士、成长与友谊",
    "冒险故事": "森林探险、海底寻宝、太空旅行、神秘岛屿",
    "科幻故事": "人工智能伙伴、未来城市、星际飞船、机器人觉醒",
    "历史故事": "古代名人故事、丝绸之路、古代发明、王朝兴衰",
    "寓言故事": "动物寓言、诚信故事、勤奋故事、智慧故事",
    "悬疑故事": "神秘信件、校园谜案、失踪的宝物、古堡秘密",
    "励志故事": "逆境成长、坚持梦想、团队合作、战胜困难",
    "奇幻故事": "会说话的地图、失落的咒语、时间旅人",
    "校园故事": "转学生、运动会、旧图书馆的纸条",
    "商业传奇": "一间小铺子、第一次失败、被低估的产品",
}

# ---------------------------------------------------------------- 音色表
# 每个选项都绑定一个具体、可执行的 TTS 音色 ID。
# edge 列为 edge-tts 官方中文音色（已在本机实测可用）；
# ds 列为阿里云百炼 CosyVoice 音色，若课程提供的音色名不同，
# 可用 .env 中的 DS_VOICE_<序号> 覆盖，或直接改这张表。
VOICE_PRESETS: dict[str, dict] = {
    "【女声·温柔】温柔讲述者·晓晓": {
        "edge": "zh-CN-XiaoxiaoNeural", "ds": "longwan",
        "group": "女声", "desc": "语速舒缓、气息柔和，适合童话与睡前故事",
    },
    "【童声·活泼】儿童故事姐姐·晓伊": {
        "edge": "zh-CN-XiaoyiNeural", "ds": "longxiaobai",
        "group": "童声", "desc": "明亮俏皮、带笑意，适合儿童向故事",
    },
    "【男声·权威】权威讲述者·云健": {
        "edge": "zh-CN-YunjianNeural", "ds": "longcheng",
        "group": "男声", "desc": "沉稳厚重、有纪录片解说感，适合历史与悬疑",
    },
    "【男声·新闻】AI 新闻主播·云扬": {
        "edge": "zh-CN-YunyangNeural", "ds": "longcheng",
        "group": "新闻播报", "desc": "字正腔圆、节奏工整，适合商业传奇与播报",
    },
    "【男声·青年】虚拟主持人·云希": {
        "edge": "zh-CN-YunxiNeural", "ds": "longcheng",
        "group": "男声", "desc": "自然亲和、略带少年感，适合校园与冒险",
    },
    "【童声·少年】少年讲述者·云夏": {
        "edge": "zh-CN-YunxiaNeural", "ds": "longxiaochun",
        "group": "童声", "desc": "清亮好奇，适合励志与成长主题",
    },
    "【方言·东北】说书人·晓北": {
        "edge": "zh-CN-liaoning-XiaobeiNeural", "ds": "longlaotie",
        "group": "方言风格", "desc": "东北口音，幽默接地气，适合寓言与民间故事",
    },
    "【方言·陕西】古道讲述者·晓妮": {
        "edge": "zh-CN-shaanxi-XiaoniNeural", "ds": "longwan",
        "group": "方言风格", "desc": "陕西口音，醇厚有烟火气，适合历史故事",
    },
}

DEFAULT_VOICE = "【女声·温柔】温柔讲述者·晓晓"

# 运行时可追加自定义（克隆）音色
RUNTIME_VOICES: dict[str, dict] = {}


def all_voices() -> dict[str, dict]:
    """预置音色 + 运行期注册的克隆音色。"""
    return {**VOICE_PRESETS, **RUNTIME_VOICES}


def voice_choices() -> list[str]:
    return list(all_voices().keys())


def voice_profile(label: str) -> dict:
    """按界面显示名取音色配置，未命中时回落到默认音色。"""
    voices = all_voices()
    return voices.get(label) or voices[DEFAULT_VOICE]


def resolve_voice_id(label: str, provider: str = "edge") -> str:
    """把界面选项解析成具体的 TTS 音色 ID（作业要求 1.5）。"""
    profile = voice_profile(label)
    if provider == "dashscope":
        return profile.get("ds") or profile["edge"]
    # openai_compatible / edge 都使用同一份公开音色 ID；
    # 若使用课程自有音色表，可用 TTS_VOICE_ID 环境变量整体覆盖
    return os.getenv("TTS_VOICE_ID") or profile["edge"]


def effective_tts_provider() -> str:
    """根据配置推断实际使用的 TTS 通道。"""
    if TTS_PROVIDER != "auto":
        return TTS_PROVIDER
    if _env("DASHSCOPE_API_KEY") and _env("USE_DASHSCOPE_TTS", "") in ("1", "true", "yes"):
        return "dashscope"
    if TTS_BASE_URL:
        return "openai_compatible"
    return "edge"


def describe_mode() -> str:
    """给界面状态栏用的一行模式说明。"""
    llm = "本地课堂演示故事引擎（未配置 LLM API Key）" if OFFLINE_MODE else f"LLM API · {LLM_MODEL}"
    return f"故事生成：{llm}　|　语音合成：{effective_tts_provider()}"
