# -*- coding: utf-8 -*-
"""
tests/make_report.py —— 由真实运行结果生成实验报告（DOCX + Markdown）

输入：outputs/reports/测试结果.json、screenshots/*.png、源码片段
输出：实验报告.docx、实验报告.md
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from docx import Document  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Cm, Pt, RGBColor  # noqa: E402

import config  # noqa: E402

DATA = json.loads((config.REPORT_DIR / "测试结果.json").read_text(encoding="utf-8"))
RESULTS = DATA["完整测试"]
BOUNDARIES = DATA["边界测试"]
SHOTS = [
    ("01_主界面_组件布局.png", "图 1 主界面：故事类型、主题、目标听众、字数、声音、语速与全部输出组件"),
    ("02_童话故事_生成结果与语音播放.png", "图 2 童话故事生成结果：状态提示、故事全文、音频波形与下载入口"),
    ("03_科幻故事_新闻主播音色.png", "图 3 切换为科幻故事 / 800 字 / AI 新闻主播音色后的结果"),
    ("04_边界输入_空主题提示.png", "图 4 边界输入：空主题被拦截并给出友好提示"),
    ("05_仅重合成语音_方言音色.png", "图 5 仅重新合成语音：故事文本不变，音色切换为东北方言"),
    ("06_自定义克隆音色面板.png", "图 6 自定义克隆音色：样本上传与音色注册入口"),
    ("07_使用说明与执行流程.png", "图 7 故事类型表与点击按钮后的完整执行流程说明"),
]


def cn_font(run, name: str = "微软雅黑", size: float = 10.5, bold=False, color=None):
    run.font.name = name
    run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = RGBColor(*color)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    return run


def para(doc, text: str = "", size=10.5, bold=False, align=None, color=None, space_after=4):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.25
    if text:
        cn_font(p.add_run(text), size=size, bold=bold, color=color)
    return p


def heading(doc, text: str, level: int = 1):
    p = doc.add_heading(level=level)
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(6)
    cn_font(p.add_run(text), size=16 if level == 1 else 13,
            bold=True, color=(49, 46, 129) if level == 1 else (30, 41, 59))
    return p


def code_block(doc, text: str, size: float = 8.5):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.5)
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(7)
    p.paragraph_format.line_spacing = 1.05
    cn_font(p.add_run(text), name="Consolas", size=size, color=(31, 41, 55))
    return p


def table(doc, headers: list[str], rows: list[list[str]], widths=None):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    for i, h in enumerate(headers):
        cell = t.rows[0].cells[i]
        cell.text = ""
        cn_font(cell.paragraphs[0].add_run(h), size=9, bold=True)
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            cn_font(cells[i].paragraphs[0].add_run(str(v)), size=8.5)
    if widths:
        for r in t.rows:
            for i, w in enumerate(widths):
                r.cells[i].width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


# --------------------------------------------------------------- 报告正文（共用）
def sections_md() -> str:
    lines = []
    A = lines.append
    A("# 实验报告 · 案例 4 名人讲故事应用")
    A("")
    A(f"> 实验时间：{DATA['测试时间'][:10]}　｜　运行模式：{DATA['运行模式']}")
    A("")
    A("## 一、实验名称")
    A("")
    A("**案例 4：名人讲故事应用（OpenAI API + Prompt + 语音合成 + Web 界面开发）**")
    A("")
    A("## 二、实验目标")
    A("")
    for s in [
        "熟悉 OpenAI 风格文本生成 API 调用，掌握 Prompt 控制模型输出的方法。",
        "掌握基于 Prompt 的故事生成，能按故事类型、主题、字数、听众动态构造 User Prompt。",
        "掌握 Gradio Blocks 的 Textbox / Dropdown / Slider / Button / Audio / File / Markdown / Row / Column / Accordion 等组件。",
        "理解界面组件与 Python 业务函数之间输入、处理、输出的对应关系。",
        "理解「文本生成 → 语音合成」两个 AI 能力的串联方式。",
        "能说明用户点击按钮后从浏览器到 Python 后端再到 AI API 的完整执行流程。",
        "掌握用 .env / 系统环境变量安全配置 API Key，不在代码中硬编码密钥。",
        "初步理解多模态 AI 应用思想：模型写故事、TTS 讲故事、Web 界面做交互呈现。",
    ]:
        A(f"- {s}")
    A("")
    A("## 三、系统功能说明")
    A("")
    A("### 3.1 功能模块")
    A("")
    A("| 模块 | 主要职责 |")
    A("|---|---|")
    for k, v in [
        ("app.py", "Gradio Blocks 界面 + create_story_audio_predict() 事件函数"),
        ("config.py", "环境变量、10 种故事类型、5 档目标听众、音色表（选项 → 具体音色 ID）"),
        ("prompt_builder.py", "System/User Prompt 设计、输入校验、字数统计"),
        ("story_generator.py", "generate_story_predict()：Chat Completions 调用 + 降级故事引擎"),
        ("tts_engine.py", "synthesize_speech_predict()：4 条 TTS 通道、长文本分段与音频拼接"),
        ("voice_clone.py / upload_function.py", "样本上传、声音复刻、运行时音色注册"),
    ]:
        A(f"| `{k}` | {v} |")
    A("")
    A("### 3.2 界面组件与函数对应关系")
    A("")
    A("| 界面组件 | 绑定逻辑 |")
    A("|---|---|")
    for k, v in [
        ("故事类型 / 主题 / 目标听众 / 字数", "prompt_builder.build_messages() 动态拼装 Prompt"),
        ("声音下拉框", "config.resolve_voice_id() 解析成具体 TTS 音色 ID"),
        ("「生成故事并朗读」按钮", "create_story_audio_predict() → 串联故事生成与语音合成"),
        ("「仅重合成语音」按钮", "resynthesize_predict()，跳过 LLM，只换音色"),
        ("故事文本 / 音频 / 下载 / 状态栏", "上述函数返回的 5 个值"),
        ("自定义克隆音色面板", "save_local_sample() → clone_voice_predict() → 刷新下拉框"),
    ]:
        A(f"| {k} | {v} |")
    A("")
    A("### 3.3 本次实际运行模式（如实说明）")
    A("")
    A(f"本机未配置任何 LLM API Key，因此本次实验的**故事生成走本地课堂演示故事引擎**，")
    A("**语音合成走 edge-tts 在线中文神经网络语音**，产出的是真实可播放的 MP3 文件。")
    A("OpenAI 风格 Chat Completions 调用链路已在 `story_generator.llm_generate_story()` 中完整实现，")
    A("只要在项目根目录创建 `.env` 填入 `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `LLM_MODEL`，")
    A("应用会自动切换为真实大模型，无需改动任何代码。")
    A("")
    A("## 四、主要界面截图")
    A("")
    for name, cap in SHOTS:
        A(f"**{cap}**")
        A("")
        A(f"![{cap}](screenshots/{name})")
        A("")
    A("## 五、核心代码说明")
    A("")
    A("### 5.1 大语言模型调用（story_generator.py）")
    A("")
    A("```python")
    A("client = OpenAI(api_key=config.LLM_API_KEY, base_url=config.LLM_BASE_URL,")
    A("                 timeout=config.LLM_TIMEOUT)")
    A("response = client.chat.completions.create(")
    A("    model=config.LLM_MODEL, messages=messages,")
    A("    temperature=config.LLM_TEMPERATURE,")
    A("    max_tokens=min(config.LLM_MAX_TOKENS, int(word_count / 1.2) + 512),")
    A(")")
    A("story = response.choices[0].message.content.strip()")
    A("```")
    A("")
    A("`api_key`、`base_url`、`model`、`messages`、`temperature`、`max_tokens` 六个要素齐备；")
    A("外层用 `try/except` 捕获鉴权、网络、额度、超时异常，失败时自动降级并在状态栏显示原因。")
    A("")
    A("### 5.2 语音合成调用（tts_engine.py）")
    A("")
    A("```python")
    A('communicate = edge_tts.Communicate(text=chunk, voice=voice_id, rate=rate)')
    A("async for part in communicate.stream():")
    A("    if part['type'] == 'audio':")
    A("        buf.extend(part['data'])          # 接收音频二进制")
    A("... ")
    A("_concat_audio(parts, out_path)            # pydub 拼接成单个 mp3")
    A("return str(out_path), status             # 路径交给 gr.Audio / gr.File")
    A("```")
    A("")
    A("清晰体现：导入语音合成函数 → 传入故事文本 → 传入音色 ID → 接收音频数据 → 保存文件 → 返回给 Gradio Audio。")
    A("同一模块还提供 DashScope CosyVoice、OpenAI 风格 `/v1/audio/speech` 兼容接口与本地波形兜底三条通道。")
    A("")
    A("### 5.3 主事件函数与界面绑定（app.py）")
    A("")
    A("```python")
    A("def create_story_audio_predict(story_type, topic, word_count,")
    A("                              audience, voice_label, speed_pct):")
    A("    story, gen_status = generate_story_predict(story_type, topic,")
    A("                                               word_count, audience)")
    A("    audio_path, tts_status = synthesize_speech_predict(story, voice_label, speed_pct)")
    A("    return combined_status, story, audio_path, audio_path, meta")
    A("")
    A("btn_generate.click(fn=create_story_audio_predict,")
    A("                   inputs=[story_type, topic, word_count, audience, voice, speed],")
    A("                   outputs=[status_out, story_out, audio_out, file_out, meta_out])")
    A("```")
    A("")
    A("## 六、Prompt 设计说明")
    A("")
    A("**System Prompt（角色设定）**：获奖中文故事创作者 + 资深有声书编剧；要求开头—发展—高潮—结尾四段结构、")
    A("生动有画面感、适合朗读、多用对话、只输出故事正文、内置课堂展示安全边界（无血腥 / 恐怖 / 成人化 / 真实人物负面演绎）。")
    A("")
    A("**User Prompt（动态构造）**：")
    A("")
    A("| 参数 | 来源 | 作用 |")
    A("|---|---|---|")
    for k, v, w in [
        ("故事类型", "Dropdown", "决定题材与叙事骨架（10 种）"),
        ("主题 / 关键词", "Textbox", "故事核心，极简主题额外触发补全背景/人物/冲突/转折/结尾的指令"),
        ("目标读者", "Dropdown", "5 档风格约束，如儿童需短句、拟声词、无恐怖描写"),
        ("篇幅", "Slider 200—2000 字", "约束约 N 字、4—8 个自然段，允许 ±15% 浮动"),
        ("风格与安全", "固定准则", "简体中文、适合朗读、课堂展示安全边界、不输出解释或 Markdown"),
    ]:
        A(f"| {k} | {v} | {w} |")
    A("")
    A("## 七、测试用例与测试结果")
    A("")
    A(f"共完成 **{len(RESULTS)} 组完整测试**（作业要求 ≥5 组）、**{len(BOUNDARIES)} 组边界测试**，")
    A("另有声音克隆与长文本分段两项扩展验证。")
    A("")
    A("| 编号 | 类型 | 主题 | 声音 / 音色 ID | 目标→实际字数 | 音频文件 | 时长 | 评分 |")
    A("|---|---|---|---|---|---|---|---|")
    for r in RESULTS:
        A(f"| {r['id']} | {r['type']} | {r['topic']} | {r['voice']}<br>`{r['音色ID']}` | "
          f"{r['words']}→{r['实际字数']}（{r['字数偏差']}） | `{r['音频文件']}` | "
          f"{r['音频时长秒']}s | {r['评分']}/12 |")
    A("")
    A("### 逐组评价")
    A("")
    for r in RESULTS:
        A(f"**{r['id']} {r['type']}《{r['topic']}》**（{r['focus']}）")
        A("")
        A(f"- 故事全文：`outputs/stories/{r['故事文件']}`")
        A(f"- 音频文件：`outputs/audio/{r['音频文件']}`（{r['音频大小KB']} KB，约 {r['音频时长秒']} 秒）")
        A(f"- 生成：{r['生成状态']}")
        A(f"- 语音：{r['语音状态']}")
        A(f"- 评价：{r['评价']}")
        A("")
    A("### 边界输入测试")
    A("")
    A("| 编号 | 场景 | 校验 | 结果 |")
    A("|---|---|---|---|")
    for b in BOUNDARIES:
        A(f"| {b['编号']} | {b['场景']} | {'通过' if b['校验通过'] else '拦截'} | {b['结论']} |")
    A("")
    A("### 扩展验证")
    A("")
    c = DATA["声音克隆"]
    A(f"- 声音克隆：{c.get('音色名称', '未执行')}，注册{'成功' if c.get('注册成功') else '失败'}，"
      f"音色 ID `{c.get('音色ID', '')}`，演示音频 `{c.get('演示音频', '')}`。")
    s = DATA["长文本分段"]
    A(f"- 长文本分段：{s['故事字数']} 字故事按 {s['分段阈值']} 字阈值切为 {s['分段数']} 段，"
      f"各段字数 {s['各段字数']}，逐段合成后拼接为单个 MP3。")
    A("")
    A("## 八、遇到的问题与解决方法（迭代优化过程）")
    A("")
    for title, body in [
        ("优化 1：故事前后矛盾 + 结尾被裁掉",
         "首版本地故事引擎每段都随机抽取主角与目标，出现上一段是「小麻雀」、下一段变成「小兔子」的叙事断裂；"
         "同时按总字数硬性截断会把高潮、结尾、点题句一起切掉。"
         "改为全篇固定主角 / 同伴 / 目标 / 障碍 / 转折 / 结局，"
         "并用「按完整句子压缩、保留每段至少一句、结尾段保留末句点题」替代硬截断。"),
        ("优化 2：200 字短故事实际写到 289 字（偏差 +44%）",
         "短篇幅下 8 个段落即使每段只留一句也超长。为 target<400 设计精简六段结构"
         "（开头—起因—发展—高潮—转折—点题），既守住四段式结构又把偏差压到 ±18%；"
         "中长篇幅则按目标字数动态追加差异化发展段。最终 200/500/1000/2000 字档偏差分别为 +18%/+14%/+7%/-4%。"),
        ("优化 3：Gradio 6 与浏览器自动化兼容",
         "Gradio 6 把 theme/css 从 Blocks 移到 launch()、移除 Textbox 的 show_copy_button、Column 的 scale 必须为整数，"
         "逐一适配；界面截图阶段发现下拉框不响应 DOM `.click()`，且等待条件只看状态文本会截到 processing 中间态，"
         "改为 CDP 真实鼠标事件 + 回读 input.value 校验，并等待「故事文本确实变化 + 状态显示完成」后才截图。"),
        ("问题 4：本机没有课程 API Key",
         "设计双通道：真实 API 链路完整实现，未配置密钥时自动降级到本地故事引擎 + edge-tts 真实语音，"
         "保证课堂环境下也能完成一次「生成故事并播放语音」的完整流程。"),
        ("问题 5：依赖与网络",
         "清华源缺少 edge-tts 包，改用 pypi.org 官方源安装；ffmpeg 已在本机，pydub 可正规拼接分段 MP3；"
         "无 ffmpeg 时退化为 MP3 帧直接拼接，仍能播放。"),
        ("问题 6：TTS 单次长度上限",
         "按句号切分为 ≤600 字片段逐段合成，再用 pydub 拼接，规避长故事合成失败（对应思考题 3）。"),
        ("优化 4：边界输入时输出组件报「错误」",
         "首版在空主题分支把空字符串返回给 gr.Audio / gr.File，Gradio 6 会把它当文件路径读取，"
         "导致右侧四个输出组件全部渲染成红色「错误」。改为返回 None 清空组件，"
         "并让状态栏明确显示「输入校验未通过，未调用大模型与 TTS」；重启服务重截该场景后验证通过。"),
    ]:
        A(f"**{title}**：{body}")
        A("")
    A("## 九、实验总结与改进方向")
    A("")
    A("### 9.1 总结")
    A("")
    A("本实验完成了从「输入主题」到「在线播放语音」的完整闭环：Gradio Blocks 负责交互呈现，")
    A("Prompt 把故事类型 / 主题 / 听众 / 字数转成模型可执行的创作指令，大语言模型负责写故事，")
    A("TTS 负责讲故事，音频文件路径回传给 Audio 组件播放并可下载。")
    A("所有敏感信息经 .env 读取，异常均有状态提示与降级策略。")
    A(f"本次共生成 {len(RESULTS)} 组真实故事文本与 MP3 音频，采集 7 张真实界面截图，")
    A("测试覆盖不同题材、200—1500 字长度、女声/男声/童声/新闻/方言音色及边界输入。")
    A("")
    A("### 9.2 对实验思考题的回答（摘要）")
    A("")
    for q, a in [
        ("极简主题如何扩展", "Prompt 显式要求补全背景、人物、冲突、转折、结尾且不追问用户；演示引擎对 ≤6 字主题同样有扩展分支。"),
        ("不同听众", "新增「目标听众」下拉框，5 档风格约束直接写进 User Prompt；可继续扩展年龄段与场景。"),
        ("超长文本", "已实现按句号分段逐段合成 + pydub 拼接；进一步可加淡入淡出与段落间静音，让拼接更自然。"),
        ("同一故事换声音", "「仅重合成语音」按钮跳过 LLM，只换音色，省 token、便于 A/B 对比；实测方言音色明显改变叙事气质。"),
        ("音色分组", "音色表按男声/女声/童声/新闻播报/方言风格/自定义克隆分组，8 个预置 + 运行时注册。"),
        ("上传自己的声音", "已实现样本上传、OSS/HTTP 上传接口、复刻服务调用与运行时音色注册；配置齐备后即为真实复刻。"),
        ("安全问题", "密钥写进代码会随作业包/仓库泄露，导致额度被盗用；应使用 .env + 环境变量 + .gitignore，服务端再配合密钥轮换与最小权限。"),
    ]:
        A(f"- **{q}**：{a}")
    A("")
    A("### 9.3 改进方向")
    A("")
    for s in [
        "接入真实课程 LLM / TTS API，对比演示引擎与大模型在情节创意上的差异。",
        "增加「重新生成 / 改写 / 缩短 / 增加细节 / 改成儿童风格」等对故事的二次编辑按钮。",
        "为故事生成与语音合成建立量化评价指标（情节完整性、主题契合度、可朗读性、语音自然度、用户满意度）。",
        "增加流式输出与进度条，长故事生成时展示分段进度；加入音频字幕同步高亮。",
        "支持导出「故事 + 音频」作业包与一键分享，以及多人音色库管理。",
    ]:
        A(f"- {s}")
    A("")
    A("## 十、提交清单")
    A("")
    A("```")
    A("app.py  config.py  prompt_builder.py  story_generator.py")
    A("tts_engine.py  voice_clone.py  upload_function.py")
    A(".env.example  requirements.txt  README.md")
    A("实验报告.docx  实验报告.md")
    A("screenshots/  （7 张界面截图）")
    A("outputs/stories/  （6 组故事全文）")
    A("outputs/audio/    （6 组音频 + 克隆演示音频）")
    A("outputs/reports/  （测试结果 json/md、运行日志）")
    A("tests/            （自动化测试与截图脚本）")
    A("```")
    return "\n".join(lines)


def build_docx(md_text: str) -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(2.0)

    # 封面
    p = para(doc, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=10)
    cn_font(p.add_run("高级 AI 应用全栈开发 · 实验报告"), size=13, color=(100, 116, 139))
    p = para(doc, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
    cn_font(p.add_run("案例 4：名人讲故事应用"), size=24, bold=True, color=(49, 46, 129))
    p = para(doc, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=18)
    cn_font(p.add_run("OpenAI API + Prompt + 语音合成 + Gradio Web 界面开发"), size=12, color=(71, 85, 105))
    para(doc, "班级／学号／姓名：______________________________", align=WD_ALIGN_PARAGRAPH.CENTER, size=11)
    para(doc, f"实验时间：{DATA['测试时间'][:10]}　　成绩：____________",
         align=WD_ALIGN_PARAGRAPH.CENTER, size=11, space_after=14)
    para(doc, f"运行模式：{DATA['运行模式']}", size=9.5, color=(100, 116, 139),
         align=WD_ALIGN_PARAGRAPH.CENTER)
    doc.add_page_break()

    # 按 Markdown 的章节顺序重新组织（这里直接构造，保证版式可控）
    heading(doc, "一、实验名称")
    para(doc, "案例 4：名人讲故事应用（OpenAI API + Prompt + 语音合成 + Web 界面开发）。")

    heading(doc, "二、实验目标")
    for s in [
        "熟悉 OpenAI 风格文本生成 API 调用，理解大语言模型 SDK 的基本调用方式，掌握 Prompt 控制输出的方法。",
        "掌握基于 Prompt 的故事生成，能按故事类型、主题、字数、风格动态构造用户提示词。",
        "掌握 Gradio 的 Textbox、Dropdown、Slider、Button、Audio、File、Blocks、Row、Column、Markdown 等组件。",
        "理解界面组件与 Python 业务函数之间输入、处理、输出的对应关系。",
        "理解「文本生成」与「语音合成」两个 AI 能力的组合方式。",
        "能说明用户点击按钮后，浏览器 → Python 后端 → AI API → 浏览器播放的完整执行流程。",
        "掌握通过 .env / 系统环境变量安全配置 API Key，避免硬编码密钥。",
        "初步理解多模态 AI 应用思想：模型写故事、TTS 讲故事、Web 界面做交互呈现。",
    ]:
        para(doc, "• " + s, size=10)

    heading(doc, "三、系统功能说明")
    heading(doc, "3.1 功能模块", 2)
    table(doc, ["模块", "主要职责"], [
        ["app.py", "Gradio Blocks 界面 + create_story_audio_predict() 事件函数"],
        ["config.py", "环境变量、10 种故事类型、5 档听众、音色表（选项 → 具体音色 ID）"],
        ["prompt_builder.py", "System/User Prompt 设计、输入校验、字数统计"],
        ["story_generator.py", "generate_story_predict()：Chat Completions 调用 + 降级故事引擎"],
        ["tts_engine.py", "synthesize_speech_predict()：4 条 TTS 通道、长文本分段与拼接"],
        ["voice_clone.py / upload_function.py", "样本上传、声音复刻、运行时音色注册"],
    ], [5.0, 11.5])

    heading(doc, "3.2 界面组件与函数对应关系", 2)
    table(doc, ["界面组件", "绑定的 Python 逻辑"], [
        ["故事类型 / 主题 / 听众 / 字数", "prompt_builder.build_messages() 动态拼装 Prompt"],
        ["声音下拉框", "config.resolve_voice_id() 解析为具体 TTS 音色 ID"],
        ["「生成故事并朗读」按钮", "create_story_audio_predict() → 串联故事生成与语音合成"],
        ["「仅重合成语音」按钮", "resynthesize_predict()，跳过 LLM，只换音色"],
        ["故事文本 / 音频 / 下载 / 状态栏", "上述函数返回的 5 个输出值"],
        ["自定义克隆音色面板", "save_local_sample() → clone_voice_predict() → 刷新下拉框"],
    ], [6.0, 10.5])

    heading(doc, "3.3 本次实际运行模式（如实说明）", 2)
    para(doc, "本机未配置任何 LLM API Key，因此本次实验的故事生成走「本地课堂演示故事引擎」，"
              "语音合成走 edge-tts 在线中文神经网络语音，产出的是真实可播放的 MP3 文件。")
    para(doc, "OpenAI 风格 Chat Completions 调用链路已在 story_generator.llm_generate_story() 中完整实现："
              "只要在项目根目录创建 .env 并填入 OPENAI_API_KEY / OPENAI_BASE_URL / LLM_MODEL，"
              "应用会自动切换为真实大模型，无需改动任何代码。")

    heading(doc, "四、主要界面截图")
    for name, cap in SHOTS:
        img = ROOT / "screenshots" / name
        if img.exists():
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(2)
            p.add_run().add_picture(str(img), width=Cm(15.8))
            para(doc, cap, size=9, align=WD_ALIGN_PARAGRAPH.CENTER, color=(71, 85, 105), space_after=10)

    heading(doc, "五、核心代码说明")
    heading(doc, "5.1 大语言模型调用（story_generator.py）", 2)
    code_block(doc,
               "client = OpenAI(api_key=config.LLM_API_KEY, base_url=config.LLM_BASE_URL,\n"
               "                 timeout=config.LLM_TIMEOUT)\n"
               "response = client.chat.completions.create(\n"
               "    model=config.LLM_MODEL, messages=messages,\n"
               "    temperature=config.LLM_TEMPERATURE,\n"
               "    max_tokens=min(config.LLM_MAX_TOKENS, int(word_count / 1.2) + 512),\n"
               ")\n"
               "story = response.choices[0].message.content.strip()")
    para(doc, "api_key、base_url、model、messages、temperature、max_tokens 六个要素齐备；"
              "外层 try/except 捕获鉴权、网络、额度与超时异常，失败时自动降级并在状态栏写明原因。")

    heading(doc, "5.2 语音合成调用（tts_engine.py）", 2)
    code_block(doc,
               'communicate = edge_tts.Communicate(text=chunk, voice=voice_id, rate=rate)\n'
               "async for part in communicate.stream():\n"
               "    if part['type'] == 'audio':\n"
               "        buf.extend(part['data'])       # 接收音频二进制\n"
               "_concat_audio(parts, out_path)         # pydub 拼接成单个 mp3\n"
               "return str(out_path), status          # 路径交给 gr.Audio / gr.File")
    para(doc, "清晰体现：导入语音合成函数 → 传入故事文本 → 传入音色 ID → 接收音频数据 → "
              "保存文件 → 返回给 Gradio Audio。同一模块还提供 DashScope CosyVoice、"
              "OpenAI 风格 /v1/audio/speech 兼容接口与本地波形兜底三条通道。")

    heading(doc, "5.3 主事件函数与界面绑定（app.py）", 2)
    code_block(doc,
               "def create_story_audio_predict(story_type, topic, word_count,\n"
               "                              audience, voice_label, speed_pct):\n"
               "    story, gen_status = generate_story_predict(story_type, topic,\n"
               "                                               word_count, audience)\n"
               "    audio_path, tts_status = synthesize_speech_predict(story, voice_label, speed_pct)\n"
               "    return combined_status, story, audio_path, audio_path, meta\n\n"
               "btn_generate.click(fn=create_story_audio_predict,\n"
               "                   inputs=[story_type, topic, word_count, audience, voice, speed],\n"
               "                   outputs=[status_out, story_out, audio_out, file_out, meta_out])")

    heading(doc, "六、Prompt 设计说明")
    para(doc, "System Prompt（角色设定）：获奖中文故事创作者 + 资深有声书编剧；要求开头—发展—高潮—结尾四段结构、"
              "生动有画面感、适合朗读、多用对话、只输出故事正文，并内置课堂展示安全边界"
              "（无血腥 / 恐怖 / 成人化 / 真实人物负面演绎）。")
    heading(doc, "6.1 User Prompt 动态参数", 2)
    table(doc, ["参数", "来源", "作用"], [
        ["故事类型", "Dropdown", "决定题材与叙事骨架（10 种）"],
        ["主题 / 关键词", "Textbox", "故事核心；极简主题额外触发补全背景/人物/冲突/转折/结尾"],
        ["目标读者", "Dropdown", "5 档风格约束，如儿童需短句、拟声词、无恐怖描写"],
        ["篇幅", "Slider 200—2000", "约束约 N 字、4—8 自然段，允许 ±15% 浮动"],
        ["风格与安全", "固定准则", "简体中文、适合朗读、安全边界、不输出解释或 Markdown"],
    ], [3.2, 3.2, 10.1])

    heading(doc, "七、测试用例与测试结果")
    para(doc, f"共完成 {len(RESULTS)} 组完整测试（作业要求 ≥5 组）、{len(BOUNDARIES)} 组边界测试，"
              "另有声音克隆与长文本分段两项扩展验证。")
    table(doc, ["编号", "类型 / 主题", "声音（音色 ID）", "目标→实际字数", "音频 / 时长", "评分"], [
        [r["id"], f"{r['type']}\n{r['topic']}", f"{r['voice']}\n{r['音色ID']}",
         f"{r['words']}→{r['实际字数']}（{r['字数偏差']}）",
         f"{r['音频文件']}\n{r['音频时长秒']}s", f"{r['评分']}/12"]
        for r in RESULTS
    ], [1.3, 3.2, 4.6, 3.0, 3.6, 1.3])
    heading(doc, "7.1 逐组评价", 2)
    for r in RESULTS:
        para(doc, f"{r['id']} {r['type']}《{r['topic']}》—— {r['focus']}", size=10.5, bold=True, space_after=2)
        para(doc, f"故事全文：outputs/stories/{r['故事文件']}；音频：outputs/audio/{r['音频文件']}"
                  f"（{r['音频大小KB']} KB，约 {r['音频时长秒']} 秒）", size=9.5, space_after=2)
        para(doc, f"评价：{r['评价']}", size=9.5, space_after=8)
    heading(doc, "7.2 边界输入测试", 2)
    table(doc, ["编号", "场景", "校验", "结论"], [
        [b["编号"], b["场景"], "通过" if b["校验通过"] else "拦截", b["结论"]] for b in BOUNDARIES
    ], [1.5, 6.0, 1.8, 7.2])
    heading(doc, "7.3 扩展验证", 2)
    c = DATA["声音克隆"]
    s = DATA["长文本分段"]
    para(doc, f"• 声音克隆：{c.get('音色名称', '未执行')}，注册{'成功' if c.get('注册成功') else '失败'}，"
              f"音色 ID {c.get('音色ID', '')}，演示音频 {c.get('演示音频', '')}。")
    para(doc, f"• 长文本分段：{s['故事字数']} 字故事按 {s['分段阈值']} 字阈值切为 {s['分段数']} 段，"
              f"各段字数 {s['各段字数']}，逐段合成后拼接为单个 MP3。")

    heading(doc, "八、遇到的问题与解决方法（迭代优化过程）")
    for title, body in [
        ("优化 1：故事前后矛盾 + 结尾被裁掉",
         "首版每段随机抽取主角与目标，出现上段「小麻雀」、下段「小兔子」的叙事断裂；按总字数硬截断又把高潮、结尾、点题句一起切掉。"
         "改为全篇固定主角/同伴/目标/障碍/转折/结局，并用「按完整句子压缩、每段至少一句、结尾段保留末句点题」替代硬截断。"),
        ("优化 2：200 字短故事实际写到 289 字（偏差 +44%）",
         "短篇幅下 8 段即使每段只留一句也超长。为 target<400 设计精简六段结构（开头—起因—发展—高潮—转折—点题），"
         "偏差压到 ±18%；中长篇幅按目标字数动态追加差异化发展段。最终 200/500/1000/2000 字档偏差约 +18%/+14%/+7%/-4%。"),
        ("优化 3：Gradio 6 与浏览器自动化兼容",
         "Gradio 6 把 theme/css 移到 launch()、移除 Textbox 的 show_copy_button、Column 的 scale 必须为整数，逐一适配；"
         "截图阶段发现下拉框不响应 DOM .click()，且只按状态文本等待会截到 processing 中间态，"
         "改为 CDP 真实鼠标事件 + 回读 input.value 校验，并等待「故事文本确实变化 + 状态显示完成」后再截图。"),
        ("问题 4：本机没有课程 API Key",
         "双通道设计：真实 API 链路完整实现，未配置密钥时自动降级到本地故事引擎 + edge-tts 真实语音，"
         "保证课堂环境也能完成一次「生成故事并播放语音」的完整流程。"),
        ("问题 5：依赖与网络",
         "清华源缺少 edge-tts，改用 pypi.org 官方源安装；ffmpeg 已在本机，pydub 可正规拼接分段 MP3；"
         "无 ffmpeg 时退化为 MP3 帧直接拼接，仍可播放。"),
        ("问题 6：TTS 单次长度上限",
         "按句号切分为 ≤600 字片段逐段合成，再用 pydub 拼接，规避长故事合成失败（思考题 3）。"),
        ("优化 4：边界输入时输出组件报「错误」",
         "首版在空主题分支把空字符串返回给 gr.Audio / gr.File，Gradio 6 会把它当文件路径读取，"
         "导致右侧输出组件渲染成红色「错误」。改为返回 None 清空组件，并让状态栏明确显示"
         "「输入校验未通过，未调用大模型与 TTS」；重启服务重截该场景后验证通过。"),
    ]:
        para(doc, title, size=10.5, bold=True, space_after=2)
        para(doc, body, size=10, space_after=8)

    heading(doc, "九、实验总结与改进方向")
    heading(doc, "9.1 总结", 2)
    para(doc, "本实验完成了从「输入主题」到「在线播放语音」的完整闭环：Gradio Blocks 负责交互呈现，"
              "Prompt 把类型/主题/听众/字数转成模型可执行的创作指令，大语言模型负责写故事，TTS 负责讲故事，"
              "音频文件路径回传给 Audio 组件播放并可下载。所有敏感信息经 .env 读取，异常均有状态提示与降级策略。")
    para(doc, f"本次共生成 {len(RESULTS)} 组真实故事文本与 MP3 音频，采集 7 张真实界面截图，"
              "覆盖不同题材、200—1500 字长度、女声/男声/童声/新闻/方言音色及边界输入。")
    heading(doc, "9.2 实验思考题回答（摘要）", 2)
    for q, a in [
        ("极简主题扩展", "Prompt 显式要求补全背景、人物、冲突、转折、结尾且不追问；演示引擎对 ≤6 字主题有对应分支。"),
        ("不同听众", "新增目标听众下拉框，5 档风格约束写进 User Prompt。"),
        ("超长文本", "已实现按句号分段逐段合成 + pydub 拼接；可再加淡入淡出与段间静音。"),
        ("同一故事换声音", "「仅重合成语音」跳过 LLM，省 token、便于 A/B 对比；实测方言音色明显改变叙事气质。"),
        ("音色分组", "按男声/女声/童声/新闻播报/方言/自定义克隆分组，8 个预置 + 运行时注册。"),
        ("上传自己的声音", "已实现样本上传、OSS/HTTP 上传、复刻服务调用与运行时音色注册。"),
        ("安全问题", "密钥写进代码会随作业包/仓库泄露导致额度被盗用；应使用 .env + 环境变量 + .gitignore，服务端配合密钥轮换与最小权限。"),
    ]:
        para(doc, f"• {q}：{a}", size=10, space_after=3)
    heading(doc, "9.3 改进方向", 2)
    for s in [
        "接入真实课程 LLM / TTS API，对比演示引擎与大模型在情节创意上的差异。",
        "增加「重新生成 / 改写 / 缩短 / 增加细节 / 改成儿童风格」等二次编辑按钮。",
        "建立量化评价指标：情节完整性、主题契合度、可朗读性、语音自然度、用户满意度。",
        "增加流式输出与分段进度条；加入音频字幕同步高亮。",
        "支持导出「故事 + 音频」作业包、一键分享与多人音色库管理。",
    ]:
        para(doc, "• " + s, size=10, space_after=3)

    heading(doc, "十、提交清单")
    code_block(doc,
               "app.py  config.py  prompt_builder.py  story_generator.py\n"
               "tts_engine.py  voice_clone.py  upload_function.py\n"
               ".env.example  requirements.txt  README.md\n"
               "实验报告.docx  实验报告.md\n"
               "screenshots/        （7 张真实界面截图）\n"
               "outputs/stories/    （6 组故事全文）\n"
               "outputs/audio/      （6 组音频 + 克隆演示音频）\n"
               "outputs/reports/    （测试结果 json/md、运行日志）\n"
               "tests/              （自动化测试与截图脚本）")
    para(doc, "注：完整的测试结果明细见 outputs/reports/测试结果.md；"
              "每组故事全文见 outputs/stories/，音频见 outputs/audio/。", size=9.5,
         color=(100, 116, 139))

    doc.save(ROOT / "实验报告.docx")


if __name__ == "__main__":
    md = sections_md()
    (ROOT / "实验报告.md").write_text(md, encoding="utf-8")
    build_docx(md)
    print("已生成 实验报告.docx / 实验报告.md")
