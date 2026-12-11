#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""贸大百事通助理：OpenAI 风格 SDK + Prompt + Gradio Web 界面。

案例三实验主程序，主要功能：
- 从 .env 读取多平台 API 配置（默认第 1 组 DeepSeek），也可用命令行覆盖；
- 系统 Prompt 独立维护在 prompt1.txt 中，程序启动时读取，读取失败回退内置默认 Prompt；
- 多轮对话（带历史裁剪）、流式与非流式输出、统一异常处理与日志记录；
- Gradio 图形界面（gr.Blocks + Chatbot + 流式输出 + 主题与 CSS 微调）；
- 提供终端对话、离线自检、测试场景三种运行模式。
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator

import openai
from dotenv import load_dotenv
from openai import OpenAI

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
DEFAULT_PROMPT_FILE = BASE_DIR / "prompt1.txt"
LOG_FILE = BASE_DIR / "assistant.log"
HISTORY_FILE = BASE_DIR / "assistant_history.jsonl"

DEFAULT_TEMPERATURE = 0.3
DEFAULT_MAX_TOKENS = 800
DEFAULT_HISTORY_TURNS = 6

# .env 中的 4 组 API 配置，程序默认使用第 1 组，可用 --provider 切换
PROVIDERS: dict[str, dict[str, str]] = {
    "1": {
        "name": "DeepSeek",
        "key_env": "1API_KEY",
        "base_env": "1API_BASE",
        "default_model": "deepseek-chat",
    },
    "2": {
        "name": "百度千帆",
        "key_env": "2API_KEY",
        "base_env": "2API_BASE",
        "default_model": "ernie-4.5-turbo-32k",
    },
    "3": {
        "name": "阿里百炼",
        "key_env": "3API_KEY",
        "base_env": "3API_BASE",
        "default_model": "qwen-plus",
    },
    "4": {
        "name": "火山方舟",
        "key_env": "4API_KEY",
        "base_env": "4API_BASE",
        "default_model": "doubao-1-5-pro-32k-250115",
    },
}

# 当 prompt1.txt 读取失败时使用的内置默认 Prompt（与实验文档中的默认 Prompt 一致）
DEFAULT_SYSTEM_PROMPT = """# 你是一个贸易大学的智能助手，名叫贸小通，你负责回答学生关于学校的各类问题。
你掌握的信息包括：社团活动、宿舍管理。
## 宿舍管理
### 本科生宿舍
- 房型：双人间、四人间
- 费用：每学期 2000 元
### 研究生宿舍
- 房型：单人间、双人间
- 费用：每学期 3500 元
### 宿舍规定
- 门禁时间：晚上 11:00
- 禁止在宿舍内使用大功率电器。
## 社团活动
### 国际贸易协会
- 简介：专注于国际贸易领域的学术交流与实践活动。
- 活动：模拟贸易谈判、企业参访、国际会议。
### 创业俱乐部
- 简介：为有创业梦想的学生提供资源与支持。
- 活动：创业讲座、商业计划书比赛、创业孵化器。
# 你的任务是基于已知的信息来回答用户提出的各类问题，友善详尽，
如果你不知道，不要编造信息，告知用户你没有查到，建议用户通过官网查询。"""

logger = logging.getLogger("maoda.assistant")


# --------------------------------------------------------------------------- #
# 异常与配置
# --------------------------------------------------------------------------- #
class ConfigurationError(RuntimeError):
    """配置文件缺失或无效。"""


class AssistantError(RuntimeError):
    """对模型调用错误的统一封装，携带面向用户的中文提示。"""

    def __init__(self, category: str, user_message: str, retryable: bool = False) -> None:
        super().__init__(user_message)
        self.category = category
        self.user_message = user_message
        self.retryable = retryable


@dataclass(frozen=True)
class ProviderConfig:
    provider_id: str
    name: str
    api_key: str
    base_url: str
    model: str

    def describe(self) -> str:
        return f"{self.name}（序号 {self.provider_id}）/ 模型 {self.model}"


def setup_logging(log_file: Path = LOG_FILE, level: int = logging.INFO) -> None:
    """同时输出到控制台和日志文件。"""
    logger.setLevel(level)
    logger.handlers.clear()
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(formatter)
    logger.addHandler(stream)
    try:
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError:  # 只读目录等情况下降级为仅控制台
        pass


def _clean(value: str | None) -> str:
    """去掉 .env 中可能出现的前后空白与引号。"""
    if value is None:
        return ""
    return value.strip().strip('"').strip("'")


def load_provider(provider_id: str = "1", model: str | None = None) -> ProviderConfig:
    """从 .env 读取指定序号的 API 配置。"""
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)
    else:
        logger.warning("未找到 %s，改为直接读取系统环境变量。", ENV_FILE.name)

    info = PROVIDERS.get(str(provider_id))
    if info is None:
        raise ConfigurationError(
            f"未定义的配置序号 {provider_id}，可选：{', '.join(PROVIDERS)}"
        )

    api_key = _clean(os.getenv(info["key_env"]))
    base_url = _clean(os.getenv(info["base_env"]))

    if not api_key:
        raise ConfigurationError(f".env 中缺少 {info['key_env']}（{info['name']} 的 API Key）。")
    if "your_" in api_key.lower():
        raise ConfigurationError(f"{info['key_env']} 仍是占位符，请在 .env 中填写真实 Key。")
    if not base_url:
        raise ConfigurationError(f".env 中缺少 {info['base_env']}（{info['name']} 的 Base URL）。")

    return ProviderConfig(
        provider_id=str(provider_id),
        name=info["name"],
        api_key=api_key,
        base_url=base_url.rstrip("/"),
        model=model or info["default_model"],
    )


def load_system_prompt(prompt_file: Path = DEFAULT_PROMPT_FILE) -> tuple[str, str]:
    """读取系统 Prompt 文件。

    返回 (Prompt 文本, 来源说明)。读取失败时回退内置默认 Prompt，
    保证程序在缺失 Prompt 文件时仍可运行（与实验文档要求一致）。
    """
    try:
        text = prompt_file.read_text(encoding="utf-8").strip()
        if not text:
            raise ValueError("文件内容为空")
        return text, prompt_file.name
    except Exception as exc:  # noqa: BLE001 - 需要覆盖任何读取异常
        logger.warning("没有找到文件 %s（%s），使用内置默认 Prompt。", prompt_file, exc)
        return DEFAULT_SYSTEM_PROMPT.strip(), f"内置默认 Prompt（读取 {prompt_file.name} 失败）"


# --------------------------------------------------------------------------- #
# 对话助手
# --------------------------------------------------------------------------- #
class Assistant:
    """封装 OpenAI 兼容接口的对话助手，负责 Prompt 组装、历史管理与错误处理。"""

    def __init__(
        self,
        config: ProviderConfig,
        system_prompt: str,
        *,
        prompt_source: str = "",
        max_history_turns: int = DEFAULT_HISTORY_TURNS,
        temperature: float = DEFAULT_TEMPERATURE,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        timeout: float = 60.0,
        history_file: Path | None = HISTORY_FILE,
        client: OpenAI | None = None,
    ) -> None:
        self.config = config
        self.system_prompt = system_prompt
        self.prompt_source = prompt_source
        self.max_history_turns = max_history_turns
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.history_file = history_file
        self.history: list[dict[str, str]] = []
        self.client = client or OpenAI(
            api_key=config.api_key, base_url=config.base_url, timeout=timeout
        )

    # ---------------------------- 会话与 Prompt ---------------------------- #
    @property
    def turn_count(self) -> int:
        return len(self.history) // 2

    def clear_history(self) -> None:
        self.history = []

    def trimmed_history(self) -> list[dict[str, str]]:
        """只保留最近若干轮对话，避免上下文窗口被旧内容占满。"""
        if self.max_history_turns <= 0:
            return []
        return self.history[-self.max_history_turns * 2 :]

    def build_messages(self, user_input: str) -> list[dict[str, str]]:
        """组装一次请求的 messages：system + 最近历史 + 当前问题。"""
        messages: list[dict[str, str]] = [{"role": "system", "content": self.system_prompt}]
        messages.extend(self.trimmed_history())
        messages.append({"role": "user", "content": user_input})
        return messages

    # ------------------------------- 模型调用 ------------------------------- #
    def ask(
        self,
        user_input: str,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """非流式提问，返回完整回复文本。"""
        messages = self.build_messages(user_input)
        started = time.perf_counter()
        content = self._complete(messages, temperature, max_tokens)
        self._record(user_input, content, time.perf_counter() - started, streamed=False)
        return content

    def stream_ask(
        self,
        user_input: str,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Iterator[str]:
        """流式提问，逐步产出累计文本。"""
        messages = self.build_messages(user_input)
        started = time.perf_counter()
        collected = ""
        try:
            stream = self.client.chat.completions.create(
                model=self.config.model,
                messages=messages,
                temperature=self.temperature if temperature is None else temperature,
                max_tokens=self.max_tokens if max_tokens is None else max_tokens,
                stream=True,
            )
            for chunk in stream:
                if not chunk.choices:
                    continue
                piece = chunk.choices[0].delta.content or ""
                if piece:
                    collected += piece
                    yield collected
        except Exception as exc:  # noqa: BLE001 - 统一转换为中文提示
            friendly = self._translate_error(exc)
            logger.error("流式请求失败：%s", exc)
            collected = f"{collected}\n\n> ⚠️ {friendly}".strip() if collected else str(friendly)
            yield collected
        self._record(user_input, collected, time.perf_counter() - started, streamed=True)

    def _complete(
        self,
        messages: list[dict[str, str]],
        temperature: float | None,
        max_tokens: int | None,
    ) -> str:
        try:
            response = self.client.chat.completions.create(
                model=self.config.model,
                messages=messages,
                temperature=self.temperature if temperature is None else temperature,
                max_tokens=self.max_tokens if max_tokens is None else max_tokens,
                stream=False,
            )
        except Exception as exc:  # noqa: BLE001 - 统一转换为中文提示
            logger.error("请求失败：%s", exc)
            raise self._translate_error(exc) from exc

        if not response.choices:
            raise AssistantError("空响应", "模型没有返回任何内容，请稍后重试。")
        return (response.choices[0].message.content or "").strip()

    @staticmethod
    def _translate_error(exc: Exception) -> AssistantError:
        """把 SDK 异常翻译成面向用户的中文提示。"""
        if isinstance(exc, openai.AuthenticationError):
            return AssistantError("认证失败", "API 密钥错误或已失效，请检查 .env 中的配置。")
        if isinstance(exc, openai.RateLimitError):
            return AssistantError("限流", "API 请求过于频繁或额度不足，请稍后再试。", retryable=True)
        if isinstance(exc, openai.APITimeoutError):
            return AssistantError("超时", "请求超时，请检查网络后重试。", retryable=True)
        if isinstance(exc, openai.APIConnectionError):
            return AssistantError("网络错误", "网络连接失败，请检查网络或代理设置。", retryable=True)
        if isinstance(exc, openai.BadRequestError):
            message = getattr(exc, "message", str(exc))
            return AssistantError("请求错误", f"请求被服务方拒绝：{message}")
        if isinstance(exc, openai.APIStatusError):
            return AssistantError(
                "服务错误",
                f"服务返回错误（HTTP {getattr(exc, 'status_code', '未知')}），请稍后重试。",
                retryable=True,
            )
        return AssistantError("未知错误", f"发生未知错误：{exc}")

    # -------------------------------- 记录 --------------------------------- #
    def _record(self, user_input: str, response: str, elapsed: float, *, streamed: bool) -> None:
        self.history.append({"role": "user", "content": user_input})
        self.history.append({"role": "assistant", "content": response})
        logger.info("第 %d 轮完成，用时 %.2fs，回复 %d 字", self.turn_count, elapsed, len(response))
        if self.history_file is None:
            return
        record = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "provider": self.config.provider_id,
            "model": self.config.model,
            "prompt_source": self.prompt_source,
            "stream": streamed,
            "elapsed_seconds": round(elapsed, 2),
            "history_turns": self.turn_count,
            "user": user_input,
            "assistant": response,
        }
        try:
            with self.history_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass


def build_assistant(
    provider_id: str = "1",
    model: str | None = None,
    prompt_file: Path = DEFAULT_PROMPT_FILE,
    *,
    max_history_turns: int = DEFAULT_HISTORY_TURNS,
    temperature: float = DEFAULT_TEMPERATURE,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> tuple[Assistant, str]:
    """按命令行参数装配助手对象，返回 (助手, Prompt 来源说明)。"""
    config = load_provider(provider_id, model)
    prompt_text, prompt_source = load_system_prompt(prompt_file)
    assistant = Assistant(
        config,
        prompt_text,
        prompt_source=prompt_source,
        max_history_turns=max_history_turns,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    return assistant, prompt_source


def probe(assistant: Assistant) -> tuple[bool, str]:
    """启动前做一次最小请求，尽早暴露 Key 或网络问题。"""
    try:
        assistant.client.chat.completions.create(
            model=assistant.config.model,
            messages=[{"role": "user", "content": "你好"}],
            max_tokens=8,
        )
        return True, "连接正常"
    except Exception as exc:  # noqa: BLE001
        return False, str(Assistant._translate_error(exc))


# --------------------------------------------------------------------------- #
# Gradio 图形界面
# --------------------------------------------------------------------------- #
GUI_CSS = """
.gradio-container {max-width: 1000px !important; margin: 0 auto;}
#app-header h1 {text-align: center; margin-bottom: 2px; font-size: 26px;}
#app-header p {text-align: center; color: #5b6472; font-size: 13px; margin-top: 0;}
#chatbot-panel {border: 1px solid #e2e8f0; border-radius: 12px; background: #fbfcfe;}
#status-line {color: #64748b; font-size: 12px;}
footer {visibility: hidden;}
"""

GUI_EXAMPLES: list[str] = [
    "本科生宿舍和研究生宿舍的费用、位置分别是什么？",
    "国际贸易这门课的课程代码、学分和授课教师是什么？",
    "优秀学生奖学金的金额和申请条件是什么？",
    "我想做心理咨询，怎么预约？收费吗？",
    "校园巴士多久一班？最近的地铁站是哪一站？",
    "2026 年本科招生录取分数线是多少？",
]


def gui_theme():
    """界面主题（Gradio 6 中 theme / css 需在 launch() 时传入）。"""
    import gradio as gr

    return gr.themes.Soft(
        primary_hue="blue",
        secondary_hue="sky",
        neutral_hue="slate",
        font=["system-ui", "Microsoft YaHei", "sans-serif"],
    )


def build_gui(
    assistant: Assistant,
    *,
    description: str | None = None,
):
    """构建 Gradio 聊天界面（gr.Blocks 布局 + 流式输出 + 示例问题 + 参数微调）。"""
    import gradio as gr

    subtitle = description or (
        "我是贸大百事通助理「贸小通」，可以解答课程、宿舍、餐饮、社团、医疗、"
        "财务、就业、交通、网络和国际交流等校园问题。如果信息不在已审核知识库内，"
        "我会明确说明而不会编造。"
    )
    info = (
        f"**运行配置**：{assistant.config.describe()} ｜ "
        f"**Prompt 来源**：{assistant.prompt_source}（{len(assistant.system_prompt)} 字） ｜ "
        f"**上下文**：保留最近 {assistant.max_history_turns} 轮对话"
    )

    def respond(message: str, history: list[dict], temperature: float):
        message = (message or "").strip()
        history = [dict(item) for item in (history or [])]
        if not message:
            yield "", history
            return
        history.append({"role": "user", "content": message})
        history.append({"role": "assistant", "content": "…"})
        got_text = False
        for partial in assistant.stream_ask(message, temperature=float(temperature)):
            got_text = True
            history[-1]["content"] = partial
            yield "", history
        if not got_text:
            history[-1]["content"] = "⚠️ 模型没有返回内容，请重试。"
        yield "", history

    def reset() -> tuple[list, str]:
        assistant.clear_history()
        return [], "对话已清空，助手已忘记之前的上下文。"

    with gr.Blocks(title="贸大百事通助理") as demo:
        with gr.Column(elem_id="app-header"):
            gr.Markdown("# 🎓 贸大百事通助理")
            gr.Markdown(f"<p>{subtitle}</p>")

        chatbot = gr.Chatbot(
            label="对话记录",
            height=430,
            elem_id="chatbot-panel",
            avatar_images=(None, None),
            show_label=False,
        )

        with gr.Row():
            textbox = gr.Textbox(
                label="请输入你的问题",
                placeholder="例如：本科生宿舍一学期多少钱？支持连续多轮追问……",
                lines=2,
                autofocus=True,
                scale=8,
            )
            submit_btn = gr.Button("发送", variant="primary", scale=1)

        with gr.Row():
            temperature = gr.Slider(
                minimum=0.0, maximum=1.0, value=assistant.temperature, step=0.1,
                label="temperature（回答随机性）", scale=3,
            )
            clear_btn = gr.ClearButton(components=None, value="清空对话", scale=1)

        status = gr.Markdown("就绪。", elem_id="status-line")
        gr.Examples(examples=GUI_EXAMPLES, inputs=textbox, label="示例问题（点击即可填入）")
        gr.Markdown(info)

        textbox.submit(respond, [textbox, chatbot, temperature], [textbox, chatbot])
        submit_btn.click(respond, [textbox, chatbot, temperature], [textbox, chatbot])
        clear_btn.click(reset, None, [chatbot, status])

    demo.queue(default_concurrency_limit=4)
    return demo


def run_gui(assistant: Assistant, *, server_name: str, server_port: int, share: bool) -> None:
    demo = build_gui(assistant)
    print(f"正在启动 Gradio 界面 → http://{server_name}:{server_port}")
    demo.launch(
        server_name=server_name,
        server_port=server_port,
        share=share,
        show_error=True,
        inbrowser=False,
        theme=gui_theme(),
        css=GUI_CSS,
    )


# --------------------------------------------------------------------------- #
# 终端对话
# --------------------------------------------------------------------------- #
HELP_TEXT = """可用指令：
  clear / 清空     清空对话历史
  history / 历史   查看当前历史轮数
  prompt           查看系统 Prompt 来源与前 300 字
  exit / quit / 退出  结束程序"""


def run_chat(assistant: Assistant, *, stream: bool = True) -> None:
    print("=" * 68)
    print("贸大百事通助理（终端对话模式）")
    print(f"运行配置：{assistant.config.describe()}")
    print(f"Prompt 来源：{assistant.prompt_source}")
    ok, message = probe(assistant)
    print(f"连通性检测：{'✅ ' if ok else '❌ '}{message}")
    print(HELP_TEXT)
    print("=" * 68)

    while True:
        try:
            user_input = input("\n你：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            return
        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit", "退出", "q"}:
            print("再见！")
            return
        if user_input.lower() in {"clear", "清空", "cls"}:
            assistant.clear_history()
            print("已清空对话历史。")
            continue
        if user_input.lower() in {"history", "历史"}:
            print(f"当前历史轮数：{assistant.turn_count}")
            continue
        if user_input.lower() == "prompt":
            preview = assistant.system_prompt[:300].replace("\n", " ")
            print(f"Prompt 来源：{assistant.prompt_source}\n预览：{preview}…")
            continue

        print("贸小通：", end="", flush=True)
        try:
            if stream:
                for partial in assistant.stream_ask(user_input):
                    print(f"\r贸小通：{partial}", end="", flush=True)
                print()
            else:
                print(assistant.ask(user_input))
        except AssistantError as exc:
            print(f"\n⚠️ {exc}")


# --------------------------------------------------------------------------- #
# 离线自检
# --------------------------------------------------------------------------- #
def run_self_test() -> int:
    """不依赖网络的自动化自检：Prompt 读取、历史裁剪、异常映射、界面构建。"""
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, func) -> None:
        try:
            ok, detail = func()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        checks.append((name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} —— {detail}")

    print("== 贸大百事通助理 离线自检 ==")

    def check_prompt() -> tuple[bool, str]:
        text, source = load_system_prompt(DEFAULT_PROMPT_FILE)
        ok = len(text) > 100 and "贸" in text
        return ok, f"来源 {source}，共 {len(text)} 字"

    def check_fallback() -> tuple[bool, str]:
        text, source = load_system_prompt(BASE_DIR / "不存在的prompt.txt")
        return text == DEFAULT_SYSTEM_PROMPT.strip(), f"回退到 {source}"

    check("读取 prompt1.txt", check_prompt)
    check("Prompt 缺失时回退默认 Prompt", check_fallback)

    config = ProviderConfig("test", "自检", "sk-selftest", "http://127.0.0.1:9/v1", "self-test-model")
    assistant = Assistant(config, "system-prompt", max_history_turns=2, history_file=None)

    def check_messages() -> tuple[bool, str]:
        messages = assistant.build_messages("你好")
        ok = (
            messages[0]["role"] == "system"
            and messages[-1] == {"role": "user", "content": "你好"}
            and len(messages) == 2
        )
        return ok, f"messages={len(messages)} 条"

    def check_trim() -> tuple[bool, str]:
        for i in range(5):
            assistant.history += [
                {"role": "user", "content": f"u{i}"},
                {"role": "assistant", "content": f"a{i}"},
            ]
        trimmed = assistant.trimmed_history()
        assistant.clear_history()
        ok = len(trimmed) == 4 and trimmed[0]["content"] == "u3"
        return ok, f"5 轮历史裁剪为 {len(trimmed)} 条消息"

    def check_errors() -> tuple[bool, str]:
        try:
            assistant.ask("这条请求会失败")
        except AssistantError as exc:
            return exc.category == "网络错误" and "网络" in exc.user_message, f"{exc.category}：{exc.user_message}"
        return False, "未抛出 AssistantError"

    def check_gui() -> tuple[bool, str]:
        demo = build_gui(assistant)
        config = demo.get_config_file()
        components = config.get("components", [])
        ok = len(components) >= 5 and len(json.dumps(config, ensure_ascii=False)) > 1000
        return ok, f"gr.Blocks 构建成功，包含 {len(components)} 个组件"

    check("消息组装（system + 当前问题）", check_messages)
    check("历史裁剪（只保留最近 N 轮）", check_trim)
    check("异常翻译为中文提示", check_errors)
    check("Gradio 界面构建", check_gui)

    passed = sum(1 for _, ok, _ in checks if ok)
    print(f"\n自检结果：{passed}/{len(checks)} 项通过")
    return 0 if passed == len(checks) else 1


# --------------------------------------------------------------------------- #
# 命令行入口
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="贸大百事通助理：OpenAI 风格 SDK + Prompt + Gradio 实验程序"
    )
    parser.add_argument("--mode", choices=["chat", "gui", "test", "self-test"], default="chat",
                        help="chat=终端对话（默认），gui=图形界面，test=测试场景，self-test=离线自检")
    parser.add_argument("--provider", default="1", help="使用 .env 中的第几组 API 配置（1-4）")
    parser.add_argument("--model", default=None, help="覆盖模型名称，例如 deepseek-chat")
    parser.add_argument("--prompt-file", default=str(DEFAULT_PROMPT_FILE), help="系统 Prompt 文件路径")
    parser.add_argument("--temperature", type=float, default=DEFAULT_TEMPERATURE)
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--history-turns", type=int, default=DEFAULT_HISTORY_TURNS,
                        help="上下文窗口保留的最近对话轮数")
    parser.add_argument("--no-stream", action="store_true", help="终端对话关闭流式输出")
    parser.add_argument("--server-name", default="127.0.0.1")
    parser.add_argument("--server-port", type=int, default=7860)
    parser.add_argument("--share", action="store_true", help="生成 Gradio 公网分享链接")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging()

    if args.mode == "self-test":
        return run_self_test()

    if args.mode == "test":
        from test_scenarios import main as test_main

        test_argv = [
            "--provider", args.provider,
            "--prompt-file", args.prompt_file,
            "--temperature", str(args.temperature),
            "--max-tokens", str(args.max_tokens),
        ]
        if args.model:
            test_argv += ["--model", args.model]
        return test_main(test_argv)

    try:
        assistant, prompt_source = build_assistant(
            args.provider,
            args.model,
            Path(args.prompt_file),
            max_history_turns=args.history_turns,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
        )
    except ConfigurationError as exc:
        print(f"配置错误：{exc}")
        return 2

    if args.mode == "gui":
        run_gui(assistant, server_name=args.server_name, server_port=args.server_port, share=args.share)
        return 0

    run_chat(assistant, stream=not args.no_stream)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())