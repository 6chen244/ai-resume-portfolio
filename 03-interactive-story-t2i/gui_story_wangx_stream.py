"""
gui_story_wangx_stream.py —— 主程序（Gradio Blocks 界面 + 游戏逻辑 + 事件链）
============================================================================
工作流（对应实验要求的数据流与处理链）：

    用户输入 / 点击
        ↓
    [1] 故事生成   DeepSeek stream=True → async generator → 打字机式流式显示
        ↓
    [2] 图像提示词转换链  故事段落 → Prompt Engineering → 单条绘图提示词
        ↓
    [3] 图片生成  wanx2.1-t2i-turbo（SDK / HTTP）→ 下载保存到 output/
        ↓
    [4] 结果展示  左栏故事 + 右栏配图 / Prompt + 底部选择区

事件链通过 click().then().then().then() 串联，每一步只做一件事。
会话状态由 gr.State 按浏览器会话隔离，配合 asyncio 流式处理支持多用户并发。

运行：python gui_story_wangx_stream.py
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path

import gradio as gr

from z_tools_func import (
    DEMO_SCENES,
    OUTPUT_DIR,
    WORLDS,
    append_turn,
    async_stream_chat,
    demo_next_scene,
    demo_stream,
    get_llm_client,
    get_settings,
    init_session,
    normalize_image_prompt,
    parse_choices,
    prepare_messages,
    stream_image_prompt,
)
from wanx_t2i_tools import generate_scene_image

SETTINGS = get_settings()
CLIENT = get_llm_client(SETTINGS)

WELCOME = """**准备开始你的冒险。**

选择上方的世界观，点击「开始游戏」，系统会为你生成第一幕场景、给出四个行动选项，
并自动为这一幕绘制配图。之后每一次选择都会改变后续剧情。

> 未配置 API Key 时自动进入**演示模式**：内置分支剧情 + 本地程序化插画，
> 流程、流式输出与事件链与在线模式完全一致，可直接运行与演示。
"""

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400;500;700&display=swap');
.gradio-container {font-family: 'Noto Sans SC', 'Microsoft YaHei', sans-serif !important;
    background: linear-gradient(180deg, #f6f9f5 0%, #fbfaf6 100%) !important;}
#app-title {padding: 18px 24px; border-radius: 16px; color: #fff;
    background: linear-gradient(120deg, #20533c 0%, #3c7a55 55%, #b3854a 100%);
    box-shadow: 0 8px 24px rgba(32,83,60,.18); margin-bottom: 14px;}
#app-title h1 {color: #fff !important; margin: 0 0 6px 0; font-size: 26px;}
#app-title p {color: #e9f3ea !important; margin: 2px 0; font-size: 13px;}
#story-panel {max-height: 480px; min-height: 480px; overflow-y: auto;
    background: #fff; border: 1px solid #dfe8dd; border-radius: 14px;
    padding: 18px 22px; line-height: 1.85; font-size: 15px;
    box-shadow: inset 0 1px 4px rgba(0,0,0,.03);}
#story-panel h1, #story-panel h2, #story-panel h3 {color: #20533c;}
#story-panel strong {color: #1d4f38;}
#img-panel img {border-radius: 12px; object-fit: cover;}
.gradio-button.primary {border-radius: 10px !important;}
.gradio-button {border-radius: 10px !important; transition: transform .15s ease;}
.gradio-button:hover {transform: translateY(-1px);}
#status-line {font-size: 13px; color: #5b6b5f; padding: 6px 2px;}
#choice-hint {background: #fff; border: 1px solid #dfe8dd; border-radius: 12px;
    padding: 10px 18px; font-size: 14px; line-height: 1.9; min-height: 118px;}
footer {display: none !important;}
"""

# Gradio 4/5 在 Blocks 上设置主题与 CSS；Gradio 6 起改为在 launch() 上设置。
# 这里做版本自适应，保证代码在不同版本 Gradio 下都能直接运行。
_THEME = gr.themes.Soft(primary_hue="emerald")
_GRADIO_MAJOR = int(gr.__version__.split(".")[0])
BLOCKS_STYLE = {} if _GRADIO_MAJOR >= 6 else {"theme": _THEME, "css": CSS}
LAUNCH_STYLE = {"theme": _THEME, "css": CSS} if _GRADIO_MAJOR >= 6 else {}


# --------------------------------------------------------------------------
# 工具函数
# --------------------------------------------------------------------------
def list_saves() -> list[str]:
    return sorted([p.name for p in OUTPUT_DIR.glob("story_*.json")], reverse=True)


def resolve_choice(raw: str, radio: str, options: list[str]) -> tuple[int, str]:
    """把「1」「2. xxx」「自由输入」统一成 (选项序号, 选择文本)。"""
    value = (radio or raw or "").strip()
    if not value:
        return 1, "直接深入丛林，快速前进，节省时间"
    digit = value[0]
    if digit in "1234" and (len(value) == 1 or value[1] in ".、)． "):
        idx = int(digit)
        return idx, options[idx - 1] or value
    for i, opt in enumerate(options, 1):
        if opt and (opt in value or value in opt):
            return i, opt
    # 自由输入：在线模式下直接作为玩家行动交给 LLM
    return 1, value


# --------------------------------------------------------------------------
# [1] 故事生成（流式）
# --------------------------------------------------------------------------
async def start_story_predict_stream(world_key: str, session: dict):
    """开始游戏：初始化会话，流式输出第一幕。"""
    s = init_session(world_key)
    if SETTINGS.demo_text or CLIENT is None:
        text = DEMO_SCENES[0]["body"].replace("{prev}", "")
        stream = demo_stream(text)
    else:
        messages = list(s["history"]) + [{
            "role": "user",
            "content": "游戏开始。请输出第一幕：介绍世界、主角与同行角色，并给出四个选择。",
        }]
        stream = async_stream_chat(CLIENT, messages, SETTINGS)

    buf = ""
    async for piece in stream:
        buf += piece
        yield buf, s
    s = append_turn(s, "开始冒险", buf)
    s["round"] = 1
    s["story_text"] = buf
    yield buf, s


async def continue_story_predict_stream(raw: str, radio: str, session: dict, story_text: str):
    """继续游戏：把玩家选择追加到上下文，流式输出下一幕。"""
    s = (dict(session) if session and session.get("history")
         else init_session((session or {}).get("world", "失落丛林·古遗迹")))
    options = parse_choices(story_text)
    idx, label = resolve_choice(raw, radio, options)
    user_msg = f"玩家选择：{label}。请据此推进一幕，保持与前文一致，并重新给出四个新选项。"

    # 上下文窗口管理：轮次过多时把早期剧情压成摘要，在线模式用 LLM 摘要
    s["history"] = await prepare_messages(s, SETTINGS, CLIENT)
    demo = SETTINGS.demo_text or CLIENT is None
    if demo:
        # 离线分支引擎内部已推进 round 与 scene_id
        text, s = demo_next_scene(s, idx)
        stream = demo_stream(text)
    else:
        messages = list(s["history"]) + [{"role": "user", "content": user_msg}]
        stream = async_stream_chat(CLIENT, messages, SETTINGS)

    buf = ""
    async for piece in stream:
        buf += piece
        yield buf, s
    s = append_turn(s, user_msg, buf)
    if not demo:
        s["round"] = s.get("round", 0) + 1
    s["story_text"] = buf
    s["last_choice"] = label
    yield buf, s


# --------------------------------------------------------------------------
# [2] 图像提示词转换链（流式）
# --------------------------------------------------------------------------
async def start_img_prompt_predict_stream(story_text: str, session: dict):
    """第二层提示工程：把文学段落转写为一条绘图提示词。"""
    world = (session or {}).get("world", "失落丛林·古遗迹")
    buf = ""
    async for piece in stream_image_prompt(story_text, SETTINGS, CLIENT, world):
        buf += piece
        yield buf
    final = normalize_image_prompt(buf, world)
    if final != buf:
        yield final


# --------------------------------------------------------------------------
# [3] 配图生成（异步执行，避免阻塞事件循环）
# --------------------------------------------------------------------------
async def img_gen_predict(prompt: str, session: dict):
    world = (session or {}).get("world", "失落丛林·古遗迹")
    path, method = await asyncio.to_thread(generate_scene_image, prompt, world)
    s = dict(session or {})
    s["image_prompt"] = prompt
    s["image_path"] = path
    return path, s, f"**配图状态**：{method} · 第 {s.get('round', 1)} 幕 · 图片已保存至 output/"


# --------------------------------------------------------------------------
# [4] 界面辅助：选项刷新 / 保存 / 加载 / 重置
# --------------------------------------------------------------------------
def _short(text: str, limit: int = 15) -> str:
    text = text.strip()
    return text[:limit] + ("…" if len(text) > limit else "")


def choice_hint_text(options: list[str]) -> str:
    """把本幕四个选项渲染成一个 Markdown 面板。

    注意：Gradio 6 的 Radio choices 是强类型 Literal，运行时动态替换 choices
    会让提交的新值被服务端校验拒绝。因此选项文本走 Markdown 面板 + 按钮 value，
    Radio 只保留固定的 1~4 编号，既直观又不会出现类型不匹配的运行时错误。
    """
    lines = ["**本幕可选行动**（也可在下方自由输入你想要的行动）\n"]
    for i, text in enumerate(options or [], 1):
        lines.append(f"{i}. {text or '自由行动'}")
    if not options:
        lines = ["**本幕可选行动**：点击「开始游戏」后显示\n"] + [f"{i}. 选项 {i}" for i in range(1, 5)]
    return "\n".join(lines)


def button_updates(options: list[str]) -> list[dict]:
    """四个快捷按钮显示各选项摘要（按钮 value 可安全动态更新）。"""
    return [gr.update(value=f"{i}. {_short(t) if t else '选项 ' + str(i)}")
            for i, t in enumerate(options or [], 1)] or [
               gr.update(value=f"{i}. 选项 {i}") for i in range(1, 5)]


def refresh_choice_buttons(story_text: str):
    """事件链第 2 步：刷新选项面板、四个快捷按钮，并清空 Radio 的选择。"""
    options = parse_choices(story_text)
    return (choice_hint_text(options), gr.update(value=None), *button_updates(options))


def quick_choice(idx: int, story_text: str):
    """四个快捷按钮：写入选择框并清空 Radio，随后由事件链触发继续游戏。"""
    options = parse_choices(story_text)
    label = options[idx - 1] if options and options[idx - 1] else f"选项 {idx}"
    return str(idx), gr.update(value=None), f"**已选择**：{idx}. {label}"


def save_story(session: dict):
    if not session or not session.get("story_text"):
        return "尚未生成故事，请先开始游戏。", gr.update(choices=list_saves())
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = OUTPUT_DIR / f"story_{stamp}.json"
    txt_path = OUTPUT_DIR / f"story_{stamp}.txt"
    payload = {
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "world": session.get("world"),
        "round": session.get("round"),
        "session": session,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"世界观：{session.get('world')}", f"总轮次：{session.get('round')}", "=" * 40]
    for turn in session.get("turns", []):
        lines += [f"\n【第 {turn['round']} 幕】", turn.get("story", ""), "\n- 玩家行动 -", turn.get("choice", ""), "\n" + "-" * 40]
    lines += ["\n【当前配图提示词】", session.get("image_prompt", ""), "\n【配图文件】", session.get("image_path", "")]
    txt_path.write_text("\n".join(lines), encoding="utf-8")
    return f"{json_path}  |  {txt_path}", gr.update(choices=list_saves(), value=None)


def load_story(filename: str, session: dict):
    if not filename:
        return (gr.update(), session, "", None, choice_hint_text([]), gr.update(value=None),
                "未选择存档。", "**配图状态**：等待加载", *button_updates([]))
    path = OUTPUT_DIR / filename
    if not path.exists():
        return (gr.update(), session, "", None, choice_hint_text([]), gr.update(value=None),
                "存档不存在。", "**配图状态**：加载失败", *button_updates([]))
    data = json.loads(path.read_text(encoding="utf-8"))
    s = data.get("session", {})
    story = s.get("story_text", "")
    img = s.get("image_path") or None
    if img and not Path(img).exists():
        img = None
    options = parse_choices(story)
    return (story, s, s.get("image_prompt", ""), img,
            choice_hint_text(options), gr.update(value=None), str(path),
            f"**配图状态**：已载入第 {s.get('round', 1)} 幕存档", *button_updates(options))


def reset_game(world_key: str):
    return (WELCOME, init_session(world_key), "", None,
            choice_hint_text([]), gr.update(value=None),
            "", "", "**配图状态**：等待开始新冒险", *button_updates([]))


# --------------------------------------------------------------------------
# Gradio Blocks 布局
# --------------------------------------------------------------------------
def build_app() -> gr.Blocks:
    with gr.Blocks(title="交互式冒险故事生成系统", **BLOCKS_STYLE) as app:
        with gr.Row(elem_id="app-title"):
            gr.Markdown(
                "# 交互式冒险故事生成系统\n"
                "LLM 分支叙事 · 场景提示词转换链 · 通义万相文生图 · Gradio 事件链\n"
                f"当前运行模式：**{SETTINGS.mode_label}**  |  文本模型：`{SETTINGS.text_model}`  |  图像模型：`{SETTINGS.image_model}`"
            )

        with gr.Row():
            world_dd = gr.Dropdown(
                choices=list(WORLDS.keys()), value="失落丛林·古遗迹",
                label="世界观 / 角色设定", scale=3,
            )
            start_btn = gr.Button("开始游戏", variant="primary", scale=1)
            reset_btn = gr.Button("重新开始", scale=1)

        with gr.Accordion("工作流说明：用户输入 → 故事生成 → 图像提示词 → 配图生成 → 结果展示", open=False):
            gr.Markdown(
                "本系统由三个核心环节顺序构成：**① DeepSeek 流式分支叙事**（每幕给出 4 个互斥选项）；"
                "**② 提示词转换链**（把文学段落转写成绘图提示词）；**③ 通义万相 wanx2.1-t2i-turbo 配图**。"
                "三者通过 `click().then().then().then()` 事件链串联；对话历史存于 `gr.State`，"
                "超过阈值自动摘要压缩，并以 `asyncio` 桥接同步 SDK 流式响应。"
            )

        with gr.Row(equal_height=False):
            with gr.Column(scale=5):
                story_md = gr.Markdown(WELCOME, elem_id="story-panel", label="故事进展")
            with gr.Column(scale=5):
                story_img = gr.Image(label="场景配图", type="filepath", height=420, elem_id="img-panel")
                prompt_box = gr.Textbox(label="图像提示词 Prompt", lines=4,
                                        placeholder="由第 2 步自动生成的绘图提示词…")

        status_box = gr.Markdown("**配图状态**：等待开始冒险", elem_id="status-line")

        with gr.Row():
            with gr.Column(scale=5):
                choice_hint = gr.Markdown(choice_hint_text([]), elem_id="choice-hint")
            with gr.Column(scale=1):
                choice_radio = gr.Radio(
                    choices=["1", "2", "3", "4"], value=None,
                    label="按编号快速选择", scale=1,
                )
        with gr.Row():
            opt_buttons = [gr.Button(f"选项 {i}", scale=1) for i in range(1, 5)]

        with gr.Row():
            choice_box = gr.Textbox(
                label="下一步选择（输入 1 / 2 / 3 / 4，或直接写下你想要的行动）",
                placeholder="例如：1  或  先让向导带路，避开沼泽", scale=4,
            )
            continue_btn = gr.Button("继续游戏", variant="primary", scale=1)
            save_btn = gr.Button("保存故事", scale=1)

        with gr.Row():
            load_dd = gr.Dropdown(choices=list_saves(), label="读取存档", scale=3)
            load_btn = gr.Button("加载进度", scale=1)

        path_box = gr.Textbox(label="保存故事记录文件路径", lines=2, interactive=False)

        session_state = gr.State({})          # 每个浏览器会话独立的状态
        story_ref = gr.State("")              # 供快捷按钮读取当前故事文本

        # ---- 事件链：故事 → 选项 → 图像提示词 → 配图 ----
        def wire_chain(event):
            return (event
                    .then(refresh_choice_buttons, inputs=[story_md],
                          outputs=[choice_hint, choice_radio] + opt_buttons)
                    .then(start_img_prompt_predict_stream, inputs=[story_md, session_state], outputs=[prompt_box])
                    .then(img_gen_predict, inputs=[prompt_box, session_state],
                          outputs=[story_img, session_state, status_box]))

        # 先同步 story_ref（快捷按钮需要它），再接主链
        def wire_full(event):
            return wire_chain(event.then(lambda text: text, inputs=[story_md], outputs=[story_ref]))

        wire_full(start_btn.click(
            start_story_predict_stream,
            inputs=[world_dd, session_state],
            outputs=[story_md, session_state],
        ))

        wire_full(continue_btn.click(
            continue_story_predict_stream,
            inputs=[choice_box, choice_radio, session_state, story_md],
            outputs=[story_md, session_state],
        ))

        for i, btn in enumerate(opt_buttons, 1):
            wire_full(btn.click(
                lambda text, n=i: quick_choice(n, text or ""),
                inputs=[story_ref],
                outputs=[choice_box, choice_radio, status_box],
            ).then(
                continue_story_predict_stream,
                inputs=[choice_box, choice_radio, session_state, story_md],
                outputs=[story_md, session_state],
            ))

        # 保存 / 加载 / 重置
        save_btn.click(save_story, inputs=[session_state], outputs=[path_box, load_dd])
        load_btn.click(load_story, inputs=[load_dd, session_state],
                       outputs=[story_md, session_state, prompt_box, story_img,
                                choice_hint, choice_radio, path_box, status_box] + opt_buttons)
        reset_btn.click(reset_game, inputs=[world_dd],
                        outputs=[story_md, session_state, prompt_box, story_img,
                                 choice_hint, choice_radio, choice_box, path_box,
                                 status_box] + opt_buttons)

    return app


if __name__ == "__main__":
    app = build_app()
    app.queue(default_concurrency_limit=8)
    app.launch(server_name="127.0.0.1", server_port=7860, share=False,
               inbrowser=False, **LAUNCH_STYLE)
