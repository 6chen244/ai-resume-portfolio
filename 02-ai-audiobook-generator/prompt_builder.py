# -*- coding: utf-8 -*-
"""
prompt_builder.py —— Prompt 设计模块（作业要求 1.8）

设计要点：
  1. System Prompt 固定「故事创作者 + 有声书编剧」双重角色设定；
  2. User Prompt 由故事类型 / 主题 / 目标读者 / 字数 / 风格动态拼装；
  3. 明确要求「开头—发展—高潮—结尾」四段结构、适合朗读的语言；
  4. 明确课堂展示安全边界，拒绝血腥、恐怖、成人化与敏感内容；
  5. 对极简主题（如只输入「森林」）显式要求补全背景、人物、冲突与结尾；
  6. 只输出故事正文，避免模型输出解释、Markdown 代码块或前后缀。
"""
from __future__ import annotations

import re

import config

SYSTEM_PROMPT = """你是一位获奖的中文故事创作者，同时也是资深有声书编剧。
你的任务是把用户给出的主题写成一篇可以直接朗读、能让人听完整段的故事。

【创作准则】
- 故事必须有清晰的开头（人物与场景）、发展（事件推进与铺垫）、高潮（关键冲突与抉择）、结尾（收束与余味）。
- 语言生动、有画面感：善用具体的声音、光线、气味和动作细节，而不是抽象形容词。
- 适合朗读：句子长短交替，多用对话，少用长难句、括号注释、英文缩写和列表符号。
- 主题要贯穿全篇，结尾回扣开头，给出一个不生硬的点题。
- 全文使用规范简体中文，只输出故事正文：第一行是书名号标题，之后是分段正文。
- 不要输出任何解释、创作说明、字数统计、Markdown 标记或代码块。

【课堂展示安全边界】
- 不写血腥、恐怖惊吓、暴力细节、成人化情节、真实人物负面演绎或任何不适合课堂公开展示的内容。
- 悬疑类只写「谜题与推理」，不写伤害；历史类尊重史实，不戏说真实人物的私生活。
- 若主题本身含有不合适内容，请把它转化为积极、无伤大雅的等价情境，而不是拒绝创作。"""

SAFE_RULES = (
    "内容安全：不出现血腥、恐怖、暴力、成人化或涉及真实人物负面演绎的描写；"
    "悬疑只写推理与谜题，历史只写可考据的公共事迹。"
)


def _clean_topic(topic: str) -> str:
    """清洗主题：去控制字符、折叠空白，保留中文标点与常见符号。"""
    topic = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", topic or "")
    topic = re.sub(r"\s+", " ", topic).strip()
    return topic


def validate_topic(topic: str) -> tuple[bool, str]:
    """边界输入校验（作业要求 4.4）：空 / 过短 / 过长 / 特殊符号。"""
    cleaned = _clean_topic(topic)
    if not cleaned:
        return False, "主题不能为空，请输入一个想听的故事主题或关键词。"
    if len(cleaned) < 2:
        return False, "主题太短啦（少于 2 个字），请再补充一点，例如「森林里的小狐狸」。"
    if len(cleaned) > 200:
        return False, f"主题过长（{len(cleaned)} 字），请精简到 200 字以内，只保留核心关键词。"
    # 纯符号 / 纯数字 / 纯字母且无实义，给出友好提示但不硬拦截
    if not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", cleaned):
        return False, "主题只包含标点符号，请补充具体的文字内容。"
    if re.search(r"(<script|https?://|\{\{|\}\}|\\\\)", cleaned, flags=re.I):
        return False, "主题包含不安全的特殊内容（脚本/链接/模板标记），请重新输入。"
    return True, cleaned


def build_messages(
    story_type: str,
    topic: str,
    word_count: int,
    audience: str,
) -> list[dict]:
    """按 OpenAI Chat Completions 规范组织 messages（作业要求 1.6）。"""
    style = config.STYLE_HINTS.get(audience, "语言生动自然，适合朗读")
    topic_tip = ""
    if len(topic) <= 6:
        topic_tip = (
            "【极简主题扩展要求】用户只给了极少的关键词，请你先自行补全"
            "故事背景（时间与地点）、至少两位人物（含性格）、一个具体冲突、"
            "一次出乎意料但合理的转折，以及一个温暖的结尾，再把它们写成完整故事；"
            "不要向用户追问，也不要在正文里解释你的补全过程。"
        )

    user_prompt = f"""请创作一篇{story_type}。

【故事主题 / 关键词】{topic}
【目标读者】{audience}
【风格要求】{style}
【篇幅要求】约 {word_count} 字（允许 ±15% 浮动），段落之间空一行，全文 4—8 个自然段。
【结构要求】开头交代人物与场景 → 发展推进事件并铺垫 → 高潮处出现关键抉择 → 结尾收束并回扣主题。
【语言要求】规范简体中文；生动、有画面感、适合大声朗读；多用对话与拟声细节。
{SAFE_RULES}
{topic_tip}
现在请直接输出故事正文（第一行是《标题》，其后是正文），不要输出任何其它内容。"""

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


def build_offline_outline(
    story_type: str,
    topic: str,
    word_count: int,
    audience: str,
) -> dict:
    """无密钥演示模式下，把同一套 Prompt 约束转成结构化大纲，交给本地故事引擎。"""
    return {
        "story_type": story_type,
        "topic": _clean_topic(topic),
        "word_count": int(word_count),
        "audience": audience,
        "style": config.STYLE_HINTS.get(audience, "语言生动自然，适合朗读"),
        "structure": ["开头", "发展", "高潮", "结尾"],
        "safe_rules": SAFE_RULES,
        "expand_short_topic": len(_clean_topic(topic)) <= 6,
    }


def count_chars(text: str) -> int:
    """统计故事正文字数（不含空白字符），用于字数控制效果评估。"""
    return len(re.sub(r"\s+", "", text or ""))
