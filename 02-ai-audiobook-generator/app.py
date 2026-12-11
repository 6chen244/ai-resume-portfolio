# -*- coding: utf-8 -*-
"""
app.py —— 「名人讲故事」Web 应用主程序（Gradio Blocks）

完整链路：输入主题 → 生成故事 → 选择声音 → 合成语音 → 在线播放 / 下载
    [浏览器] --点击--> [create_story_audio_predict]
                        ├─ generate_story_predict   (LLM 或本地演示引擎)
                        └─ synthesize_speech_predict(TTS 通道)
                              └─ 返回 mp3 路径 → gr.Audio / gr.File

运行：python app.py  → 浏览器打开 http://127.0.0.1:7860
配置：复制 .env.example 为 .env 并填入密钥；不填也能在课堂演示模式下完整跑通。
"""
from __future__ import annotations

import json
import random
import time
import traceback
from datetime import datetime
from pathlib import Path

import gradio as gr

import config
import prompt_builder
import story_generator
import tts_engine
import voice_clone

# ------------------------------------------------------------------ 业务函数
INSPIRATIONS = {
    "童话故事": ["勇敢的小动物", "魔法森林", "公主与骑士", "成长与友谊", "森林"],
    "冒险故事": ["森林探险", "海底寻宝", "太空旅行", "神秘岛屿", "一张旧地图"],
    "科幻故事": ["人工智能伙伴", "未来城市", "星际飞船", "机器人觉醒", "记忆备份"],
    "历史故事": ["丝绸之路", "古代发明", "古代名人故事", "一座石桥"],
    "寓言故事": ["诚信故事", "勤奋故事", "智慧故事", "两只田鼠"],
    "悬疑故事": ["神秘信件", "校园谜案", "失踪的宝物", "古堡秘密"],
    "励志故事": ["逆境成长", "坚持梦想", "团队合作", "最后一次机会"],
    "奇幻故事": ["会说话的地图", "失落的咒语", "时间旅人"],
    "校园故事": ["转学生", "运动会", "旧图书馆的纸条"],
    "商业传奇": ["一间小铺子", "第一次失败", "被低估的产品"],
}


def _save_story(story: str, prefix: str = "ui") -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    p = config.STORY_DIR / f"{prefix}_{stamp}.txt"
    p.write_text(story, encoding="utf-8")
    return p


def _log(record: dict) -> None:
    try:
        with (config.REPORT_DIR / "run_log.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass


def create_story_audio_predict(
    story_type: str,
    topic: str,
    word_count: int,
    audience: str,
    voice_label: str,
    speed_pct: int,
) -> tuple[str, str, str, str, str]:
    """
    作业提示 8.3：按钮点击后直接调用的预测函数统一命名为
    create_story_audio_predict(...)，串联「写故事」与「讲故事」两个 AI 能力。
    """
    t0 = time.time()
    empty_meta = "等待生成…"
    try:
        status = (
            f"⏳ **步骤 1/2：正在生成故事**\n\n"
            f"类型：{story_type}｜主题：{topic}｜目标 {word_count} 字｜读者：{audience}"
        )
        story, gen_status = story_generator.generate_story_predict(
            story_type, topic, word_count, audience
        )
        if not story:
            return (
                f"### ❌ 已停止\n\n{gen_status}",
                "", None, None,
                f"输入未通过校验，未调用大模型，也未调用语音合成。时间：{datetime.now():%H:%M:%S}",
            )
        n_chars = prompt_builder.count_chars(story)
        _save_story(story, f"ui_{story_type}")

        audio_path, tts_status = tts_engine.synthesize_speech_predict(
            story, voice_label, speed_pct
        )
        if not audio_path:
            return (
                f"### ⚠️ 故事已生成，但语音合成失败\n\n{gen_status}\n\n{tts_status}",
                story, None, None,
                f"字数 {n_chars}｜音频未生成｜耗时 {time.time() - t0:.1f}s",
            )

        duration = tts_engine.audio_duration_seconds(Path(audio_path))
        profile = config.voice_profile(voice_label)
        combined = (
            f"### ✅ 生成完成，可以点击播放\n\n"
            f"{gen_status}\n\n{tts_status}\n\n"
            f"总耗时 **{time.time() - t0:.1f} 秒**。"
        )
        meta = (
            f"**本次运行**｜时间 {datetime.now():%Y-%m-%d %H:%M:%S}"
            f"｜类型 **{story_type}**｜主题 **{topic}**\n\n"
            f"字数 **{n_chars}**（目标 {word_count}，偏差 {abs(n_chars - word_count) / word_count:.0%}）"
            f"｜声音 **{voice_label}**\n\n"
            f"音色 ID `{config.resolve_voice_id(voice_label)}`（{profile['group']}·{profile['desc']}）"
            f"｜音频时长约 **{duration} 秒**\n\n"
            f"模式：{config.describe_mode()}"
        )
        _log({
            "time": datetime.now().isoformat(timespec="seconds"),
            "story_type": story_type, "topic": topic, "audience": audience,
            "target_chars": word_count, "actual_chars": n_chars,
            "voice": voice_label, "voice_id": config.resolve_voice_id(voice_label),
            "speed_pct": speed_pct, "audio": Path(audio_path).name,
            "duration_s": duration, "elapsed_s": round(time.time() - t0, 2),
            "mode": config.describe_mode(),
        })
        return combined, story, audio_path, audio_path, meta
    except Exception as exc:
        traceback.print_exc()
        return (
            f"### ❌ 运行出错\n\n`{type(exc).__name__}: {exc}`\n\n请查看终端日志。",
            "", None, None, empty_meta,
        )


def resynthesize_predict(
    story_text: str, voice_label: str, speed_pct: int
) -> tuple[str, str, str, str]:
    """思考题 7：只重新合成语音、不重新生成故事（省 token、便于对比音色）。"""
    t0 = time.time()
    audio_path, tts_status = tts_engine.synthesize_speech_predict(
        story_text, voice_label, speed_pct
    )
    if not audio_path:
        return f"### ❌ 语音合成失败\n\n{tts_status}", None, None, "未生成音频"
    dur = tts_engine.audio_duration_seconds(Path(audio_path))
    return (
        f"### ✅ 已用新音色重新朗读（故事文本未改动）\n\n{tts_status}",
        audio_path, audio_path,
        f"仅语音重合成｜音色 {voice_label}｜时长 {dur}s｜耗时 {time.time() - t0:.1f}s",
    )


def clear_all() -> tuple:
    return "### 已清空，等待新的创作。", "", None, None, "等待生成…"


def inspire(story_type: str) -> str:
    return random.choice(INSPIRATIONS.get(story_type, ["森林"]))


def clone_voice_ui(sample, name: str, base_voice_label: str):
    """包装一层，把克隆结果变成 (状态文本, Dropdown 更新)。"""
    _, status, choices, selected = voice_clone.clone_voice_predict(
        sample, name, base_voice_label
    )
    return f"### 🎙️ 音色克隆结果\n\n{status}", gr.update(choices=choices, value=selected)


def mode_text() -> str:
    return (
        f"**当前运行模式**：{config.describe_mode()}　　"
        f"提示：在项目根目录创建 `.env` 并填入 `OPENAI_API_KEY` / `OPENAI_BASE_URL` 即可切换为真实大模型。"
    )


# ------------------------------------------------------------------ 界面
CSS = """
.gradio-container { max-width: 1480px !important; font-family: "Microsoft YaHei", "PingFang SC", sans-serif; }
#app-title { background: linear-gradient(100deg,#eef2ff,#fdf2f8 55%,#fff7ed);
             border: 1px solid #e5e7eb; border-radius: 16px; padding: 18px 24px; }
#app-title h1 { margin: 2px 0 6px 0; font-size: 28px; color: #312e81; }
#app-title p { margin: 2px 0; color: #475569; font-size: 14px; }
#status-box { min-height: 96px; }
.primary-btn { font-weight: 600 !important; }
footer { display: none !important; }
"""

THEME = gr.themes.Soft(primary_hue="indigo", secondary_hue="amber", neutral_hue="slate")

with gr.Blocks(title="名人讲故事 · AI 故事生成与语音朗读") as demo:
    gr.Markdown(
        """
# 🎙️ 名人讲故事 · AI 故事生成与语音朗读
**输入主题 → 生成故事 → 选择声音 → 合成语音 → 在线播放**。综合使用大语言模型、Prompt 设计、TTS 与 Gradio Blocks。
""",
        elem_id="app-title",
    )
    gr.Markdown(mode_text())

    with gr.Row():
        # ------------------------------------------------ 左：输入
        with gr.Column(scale=1, min_width=330):  # 左栏：输入
            gr.Markdown("### 📝 创作设置")
            story_type = gr.Dropdown(
                choices=config.STORY_TYPES, value="童话故事", label="① 故事类型",
                info="10 种类型，覆盖童话 / 科幻 / 历史 / 寓言 / 商业传奇等",
            )
            topic = gr.Textbox(
                label="② 故事主题 / 关键词", lines=2,
                placeholder="例如：勇敢的小动物、人工智能伙伴、丝绸之路…（留空会被拦下）",
            )
            audience = gr.Dropdown(
                choices=config.AUDIENCES, value="儿童（6-12 岁）", label="③ 目标听众",
                info="对应思考题 2：不同听众使用不同的 Prompt 风格约束",
            )
            word_count = gr.Slider(
                minimum=200, maximum=2000, value=500, step=50, label="④ 故事字数",
                info="默认 500 字，范围 200—2000 字",
            )
            voice = gr.Dropdown(
                choices=config.voice_choices(), value=config.DEFAULT_VOICE,
                label="⑤ 讲述声音（名人 / 虚拟音色）",
                info="每个选项绑定一个具体的 TTS 音色 ID，按男声/女声/童声/新闻/方言分组",
            )
            speed = gr.Slider(
                minimum=-30, maximum=30, value=0, step=5, label="⑥ 语速调整（%）",
            )
            with gr.Row():
                btn_generate = gr.Button("🎧 生成故事并朗读", variant="primary", elem_classes=["primary-btn"])
                btn_tts_only = gr.Button("🔁 仅重合成语音")
            with gr.Row():
                btn_inspire = gr.Button("🎲 换个灵感")
                btn_clear = gr.Button("🧹 清空")

            with gr.Accordion("🎙️ 自定义克隆音色（把故事变成「我的声音」）", open=False):
                gr.Markdown(
                    "上传 10—30 秒清晰人声样本即可注册一个专属音色。"
                    "未配置复刻服务时会自动进入演示模式，仍可完整试听流程。"
                )
                sample = gr.File(label="上传声音样本（wav / mp3 / m4a）", file_types=["audio"])
                clone_name = gr.Textbox(label="音色名称", value="我的讲故事声音", lines=1)
                base_voice = gr.Dropdown(
                    choices=config.voice_choices(), value=config.DEFAULT_VOICE,
                    label="演示模式下映射的基础音色",
                )
                btn_clone = gr.Button("✨ 注册克隆音色", variant="secondary")
                clone_status = gr.Markdown("尚未注册克隆音色。")

        # ------------------------------------------------ 右：输出
        with gr.Column(scale=2, min_width=460):
            gr.Markdown("### 📖 生成结果")
            status_out = gr.Markdown("### 等待创作…\n\n填好左侧设置，点击「生成故事并朗读」。", elem_id="status-box")
            story_out = gr.Textbox(
                label="故事文本（可编辑后再点「仅重合成语音」）", lines=16,
            )
            audio_out = gr.Audio(label="🔊 在线播放", type="filepath")
            file_out = gr.File(label="⬇️ 下载音频文件")
            meta_out = gr.Markdown("等待生成…")

    with gr.Accordion("📚 故事类型与推荐主题 / 使用说明", open=False):
        rows = "\n".join(f"| {k} | {v} |" for k, v in config.TOPIC_EXAMPLES.items())
        gr.Markdown(
            f"""
| 故事类型 | 可选主题示例 |
|---|---|
{rows}

**执行流程**：浏览器点击按钮 → `create_story_audio_predict()` → `generate_story_predict()`
（读取 `.env` 中的 API Key / base_url / model，组织 messages 调用 Chat Completions）
→ `synthesize_speech_predict()`（按音色 ID 分段合成并拼接 mp3）→ 返回文件路径给 `gr.Audio` 播放。

**提示**：先生成一次故事，再换声音并点击「仅重合成语音」，可以对比同一故事在不同音色下的表现（思考题 4 / 7）。
"""
        )

    # ------------------------------------------------------------ 事件绑定
    btn_generate.click(
        fn=create_story_audio_predict,
        inputs=[story_type, topic, word_count, audience, voice, speed],
        outputs=[status_out, story_out, audio_out, file_out, meta_out],
    )
    btn_tts_only.click(
        fn=resynthesize_predict,
        inputs=[story_out, voice, speed],
        outputs=[status_out, audio_out, file_out, meta_out],
    )
    btn_inspire.click(fn=inspire, inputs=[story_type], outputs=[topic])
    btn_clear.click(
        fn=clear_all, inputs=[],
        outputs=[status_out, story_out, audio_out, file_out, meta_out],
    )
    btn_clone.click(
        fn=clone_voice_ui,
        inputs=[sample, clone_name, base_voice],
        outputs=[clone_status, voice],
    )


if __name__ == "__main__":
    print("=" * 70)
    print("名人讲故事应用启动中…")
    print(config.describe_mode())
    print("界面地址：http://127.0.0.1:7860")
    print("=" * 70)
    demo.queue().launch(
        server_name="127.0.0.1",
        server_port=7860,
        share=False,
        inbrowser=False,
        show_error=True,
        theme=THEME,
        css=CSS,
    )
