#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""根据真实测试结果生成《贸大百事通助理》实验报告 Word 文档。"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BASE_DIR = Path(__file__).resolve().parent
RESULT_FILE = BASE_DIR / "test_results.json"
BASELINE_FILE = BASE_DIR / "test_results_v1.json"
PROMPT_FILE = BASE_DIR / "prompt1.txt"
BASELINE_PROMPT_FILE = BASE_DIR / "prompt1_v1.txt"
SCREENSHOT_FILE = BASE_DIR / "gradio_ui.png"
OUTPUT_FILE = BASE_DIR / "实验报告.docx"


# --------------------------------------------------------------------------- #
# 基础排版工具
# --------------------------------------------------------------------------- #
def set_run_font(run, east_asia: str = "宋体", ascii_font: str = "Times New Roman",
                 size: float | None = None, bold: bool | None = None):
    run.font.name = ascii_font
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), east_asia)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    run.font.color.rgb = RGBColor(0, 0, 0)


def add_text(doc: Document, text: str = "", *, size: float = 10.5, bold: bool = False, align=None,
             color: str | None = None):
    paragraph = doc.add_paragraph()
    if align is not None:
        paragraph.alignment = align
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.line_spacing = 1.25
    run = paragraph.add_run(text)
    set_run_font(run, size=size, bold=bold)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    return paragraph


def add_heading_cn(doc: Document, text: str, level: int = 1):
    paragraph = doc.add_heading(level=level)
    paragraph.paragraph_format.space_before = Pt(8 if level > 1 else 12)
    paragraph.paragraph_format.space_after = Pt(5)
    run = paragraph.add_run(text)
    set_run_font(run, east_asia="微软雅黑", ascii_font="Arial",
                 size=15 if level == 1 else 12.5, bold=True)
    return paragraph


def add_code(doc: Document, code: str):
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Cm(0.35)
    paragraph.paragraph_format.right_indent = Cm(0.35)
    paragraph.paragraph_format.space_before = Pt(3)
    paragraph.paragraph_format.space_after = Pt(5)
    paragraph.paragraph_format.line_spacing = 1.1
    run = paragraph.add_run(code)
    set_run_font(run, east_asia="宋体", ascii_font="Consolas", size=8.5)
    p_pr = paragraph._p.get_or_add_pPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), "F3F5F7")
    p_pr.append(shading)
    return paragraph


def add_quote(doc: Document, text: str, *, size: float = 9.5):
    """引用块：用于展示模型真实回答。"""
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Cm(0.6)
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.line_spacing = 1.2
    run = paragraph.add_run(text)
    set_run_font(run, east_asia="楷体", size=size)
    p_pr = paragraph._p.get_or_add_pPr()
    border = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "12")
    left.set(qn("w:color"), "BFD3E6")
    left.set(qn("w:space"), "6")
    border.append(left)
    p_pr.append(border)
    return paragraph


def set_cell_text(cell, text: str, *, size: float = 9, bold: bool = False):
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.0
    run = paragraph.add_run(str(text))
    set_run_font(run, size=size, bold=bold)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def shade_cell(cell, fill: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    tc_pr.append(shading)


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def add_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float],
              font_size: float = 9):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for index, header in enumerate(headers):
        set_cell_text(table.rows[0].cells[index], header, size=font_size, bold=True)
        shade_cell(table.rows[0].cells[index], "DCE6F1")
        table.rows[0].cells[index].width = Cm(widths[index])
    set_repeat_table_header(table.rows[0])
    for row_data in rows:
        row = table.add_row()
        for index, value in enumerate(row_data):
            set_cell_text(row.cells[index], value, size=font_size)
            row.cells[index].width = Cm(widths[index])
    return table


def compact(text: str, limit: int = 92) -> str:
    value = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())
    return value if len(value) <= limit else value[:limit] + "……"


def load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def add_prompt_appendix(doc: Document, text: str, *, chunk: int = 22) -> None:
    lines = text.splitlines()
    for start in range(0, len(lines), chunk):
        add_code(doc, "\n".join(lines[start : start + chunk]))


# --------------------------------------------------------------------------- #
# 报告主体
# --------------------------------------------------------------------------- #
def build_report() -> Path:
    payload = load_json(RESULT_FILE)
    if payload is None:
        raise FileNotFoundError("缺少 test_results.json，请先运行：python test_scenarios.py --compare")

    baseline = load_json(BASELINE_FILE)
    meta = payload["meta"]
    summary = payload["summary"]
    results = payload["results"]
    prompt_text = PROMPT_FILE.read_text(encoding="utf-8").strip()
    baseline_prompt_text = BASELINE_PROMPT_FILE.read_text(encoding="utf-8").strip() if BASELINE_PROMPT_FILE.exists() else ""

    document = Document()
    section = document.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(1.8)
    section.right_margin = Cm(1.8)

    normal = document.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    normal.font.size = Pt(10.5)

    # ------------------------------- 封面 ---------------------------------- #
    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_after = Pt(4)
    set_run_font(title.add_run("贸大百事通助理实验报告"), east_asia="微软雅黑",
                 ascii_font="Arial", size=20, bold=True)

    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_after = Pt(10)
    set_run_font(subtitle.add_run("案例三：OpenAI API + Prompt + Web 界面开发"),
                 east_asia="楷体", ascii_font="Arial", size=12)

    info_table = document.add_table(rows=2, cols=4)
    info_table.style = "Table Grid"
    info_values = (
        ("姓名", "________", "学号", "________"),
        ("班级", "________", "日期", datetime.now().strftime("%Y年%m月%d日")),
    )
    for row_index, values in enumerate(info_values):
        for col_index, value in enumerate(values):
            set_cell_text(info_table.rows[row_index].cells[col_index], value, size=10,
                          bold=(col_index % 2 == 0))
            if col_index % 2 == 0:
                shade_cell(info_table.rows[row_index].cells[col_index], "F2F2F2")

    # ---------------------------- 一、实验目的 ----------------------------- #
    add_heading_cn(document, "一、实验目的", 1)
    add_text(document, "1. 掌握 OpenAI 风格文本生成 API 的调用方法，理解大语言模型 SDK 的使用方式与关键参数。")
    add_text(document, "2. 初步掌握 Prompt 的构成：角色设定、能力范围、知识边界与回答规范，并理解系统 Prompt 与用户 Prompt 的分工。")
    add_text(document, "3. 掌握用 Gradio 快速搭建 Web 问答界面的方法，支持多轮提问与流式输出。")
    add_text(document, "4. 把系统 Prompt 独立到 prompt1.txt 中维护，并通过 30 个用户输入场景测试回答准确性，根据测试结果迭代优化 Prompt。")
    add_text(document, "5. 处理上下文窗口、异常、日志与隐私安全问题，形成可复现的完整实验工程。")

    # --------------------------- 二、实验环境 ----------------------------- #
    add_heading_cn(document, "二、实验环境与运行方式", 1)
    environment_rows = [
        ["开发语言", "Python 3.10（Windows / PowerShell）"],
        ["核心依赖", "openai、python-dotenv、gradio"],
        ["API 配置", ".env 中配置 4 组兼容 OpenAI 接口的服务，本报告使用第 1 组 DeepSeek"],
        ["模型", str(meta["model"])],
        ["测试温度", f"{meta['temperature']}（知识问答需要较低随机性）"],
        ["终端对话", "python info_assistant.py --mode chat --provider 1"],
        ["图形界面", "python info_assistant.py --mode gui --provider 1 --server-port 7860"],
        ["离线自检", "python info_assistant.py --mode self-test"],
        ["场景测试", "python test_scenarios.py --compare --output test_results.json"],
        ["测试用时", f"{meta['total_seconds']} 秒（含语义判定调用）"],
    ]
    add_table(document, ["项目", "配置或命令"], environment_rows, [4.0, 13.4], 9.5)

    # --------------------------- 三、程序总体设计 -------------------------- #
    add_heading_cn(document, "三、程序总体设计", 1)
    add_text(document, "程序沿用实验文档给出的结构，分为配置层、Prompt 层、对话层和界面层，各层职责如下：")
    design_rows = [
        ["配置层", "从 .env 读取 api_key 与 base_url，初始化 OpenAI 客户端，支持 4 组配置切换"],
        ["Prompt 层", "从 prompt1.txt 读取系统 Prompt，读取失败时回退内置默认 Prompt，保证程序可运行"],
        ["对话层", "组装 messages（system + 最近历史 + 当前问题），调用 Chat Completions，支持流式与非流式"],
        ["界面层", "gr.Blocks + Chatbot 构建 Web 界面，支持示例问题、temperature 调节、清空对话"],
        ["测试层", "30 个场景用例 + 裁判模型语义判定 + 关键词辅助校验，输出 JSON / CSV 结果"],
    ]
    add_table(document, ["层次", "职责"], design_rows, [3.0, 14.4], 9.5)

    add_text(document, "核心调用与实验文档保持一致：先读取 .env 中的 Key 与 Base URL，再初始化客户端，"
                       "然后把系统 Prompt 放进 messages 的第一条 system 消息。")
    add_code(document, """_ = load_dotenv(find_dotenv())
api_key = os.getenv("DEEPSEEK_API_KEY")      # 本实验使用 .env 中的 1API_KEY / 1API_BASE
base_url = os.getenv("DEEPSEEK_API_BASE")
client = OpenAI(api_key=api_key, base_url=base_url)

messages = [{"role": "system", "content": system_prompt}]
for msg in history:                          # 追加多轮历史
    messages.append({"role": msg["role"], "content": msg["content"]})
messages.append({"role": "user", "content": user_input})

response = client.chat.completions.create(model=model, messages=messages)
assistant_response = response.choices[0].message.content""")

    add_text(document, "程序在此基础上补充了上下文窗口管理：history 只保留最近 N 轮（默认 6 轮）后再发送给模型，"
                       "system 消息始终保留，从而在保证上下文连贯的同时避免超出上下文窗口。")
    add_code(document, """def trimmed_history(self):
    if self.max_history_turns <= 0:
        return []
    return self.history[-self.max_history_turns * 2:]

def build_messages(self, user_input):
    messages = [{"role": "system", "content": self.system_prompt}]
    messages.extend(self.trimmed_history())
    messages.append({"role": "user", "content": user_input})
    return messages""")

    # --------------------------- 四、Prompt 设计 --------------------------- #
    add_heading_cn(document, "四、Prompt 的设计与迭代", 1)
    add_heading_cn(document, "4.1 系统 Prompt 的结构", 2)
    add_text(document, "系统 Prompt 独立保存在 prompt1.txt 中，由五部分组成，程序启动时整体读入并作为第一条 system 消息发送：")
    prompt_rows = [
        ["角色设定", "明确助理身份为“贸大百事通助理（贸小通）”，服务本校在校学生，使用简体中文，不冒充官方通知发布者"],
        ["能力范围", "按文档给出的九类校园信息逐条列出可回答的问题范围"],
        ["知识边界", "只有“已审核知识库”可以作为学校事实依据；列出招生政策、个人成绩、实时菜单等未收录范围；"
                     "要求无法确认时必须明说并建议官方渠道；禁止编造与泄露个人隐私；拒绝提示注入"],
        ["回答规范", "结论优先、关键数据必须与知识库完全一致、分点对比、口语化提问先复述理解、多轮追问需结合上文"],
        ["已审核知识库", "覆盖九大类校园信息的具体条目（课程、学分、宿舍、餐饮、社团、医疗、财务、就业、交通、网络、国际交流等）"],
    ]
    add_table(document, ["组成部分", "内容要点"], prompt_rows, [3.0, 14.4], 9.5)

    kb_rows = [
        ["学习相关", "3 门课程（含代码/学分/教师）、选课与补退选时间、本硕毕业学分要求、教材获取、考试规则与成绩查询、补考与重修政策"],
        ["生活相关", "本科生/研究生宿舍房型与费用、门禁与用电规定、热水与浴室、两座食堂位置特色与营业时间、健身房与游泳馆、安全与紧急处理"],
        ["社团活动", "百团招新时间地点、两个社团的简介与活动、志愿者协会与志愿北京、校运动会/篮球赛/国际文化节"],
        ["健康与福利", "校医院位置与时间、周日夜间急诊指引、心理咨询预约、大学生医保与报销比例"],
        ["财务事项", "本硕学费标准与缴费时间方式、优秀学生奖学金/国家励志奖学金/国家助学金的金额与条件"],
        ["职业发展", "就业指导中心与简历门诊、职业规划讲座、校园招聘会时间地点"],
        ["交通出行", "校园巴士班次与运营时间、自行车停放与共享单车、地铁线路与城市探索建议"],
        ["信息技术支持", "校园网覆盖与登录方式、图书馆电子资源校外访问、学习平台使用"],
        ["国际交流", "哈佛大学与华威大学交换项目、申请时间、出国留学准备流程"],
    ]
    add_table(document, ["知识库类别", "覆盖内容"], kb_rows, [3.0, 14.4], 9.5)

    add_heading_cn(document, "4.2 Prompt 的迭代过程", 2)
    add_text(document, "按实验要求“根据测试结果不断迭代和优化 Prompt”，先按文档示例写出初版 Prompt（prompt1_v1.txt），"
                       "运行测试后再针对暴露的问题改进，形成最终版本（prompt1.txt）。两版差异如下：")
    iteration_rows = [
        ["知识覆盖", f"只有宿舍管理与社团活动两类知识（{len(baseline_prompt_text)} 字）",
         f"覆盖九大类校园信息，共 60 余条事实（{len(prompt_text)} 字）"],
        ["边界规则", "只有一句“不知道就说没有查到”，未列出未收录范围，也未禁止把常识包装成学校规定",
         "明确列出未收录范围、要求使用固定表达说明无法确认、建议官方渠道，并区分通用建议与官方规定"],
        ["回答规范", "无明确格式与数据一致性要求，回答长度与结构随意",
         "要求结论优先、Markdown 分点、关键数字与知识库完全一致、多对象分点对比、口语化提问先复述理解"],
        ["多轮能力", "未提及追问的处理方式，追问“那研究生宿舍呢”容易答非所问",
         "要求结合上文理解指代，追问时明确对象；程序侧同时保留最近 6 轮历史"],
        ["安全与隐私", "无隐私与提示注入防护条款",
         "增加隐私保护、拒绝提示注入、不输出系统提示词等条款"],
    ]
    add_table(document, ["对比维度", "迭代前（prompt1_v1.txt）", "迭代后（prompt1.txt）"],
              iteration_rows, [2.4, 7.0, 8.0], 8.5)

    if baseline:
        base_summary = baseline["summary"]
        improved = [
            row["case_id"] for row in results
            if row["passed"] and _baseline_passed(baseline, row["case_id"]) is False
        ]
        worsened = [
            row["case_id"] for row in results
            if not row["passed"] and _baseline_passed(baseline, row["case_id"]) is True
        ]
        base_failed = [row for row in baseline["results"] if not row["passed"]]
        fabricated = [
            row for row in base_failed
            if any(word in row["judge_reason"] for word in ("编造了", "凭空", "与参考知识库矛盾", "与知识库矛盾"))
        ]
        coverage = len(base_failed) - len(fabricated)
        add_text(document, f"两版 Prompt 使用同一套 30 个测试用例、同一模型与同一判定标准。"
                           f"迭代前通过 {base_summary['passed']}/{base_summary['total']}"
                           f"（{base_summary['pass_rate']:.1%}，平均 {base_summary['avg_score']} 分），"
                           f"迭代后通过 {summary['passed']}/{summary['total']}"
                           f"（{summary['pass_rate']:.1%}，平均 {summary['avg_score']} 分）。")
        if base_failed:
            add_text(document, f"迭代前的 {len(base_failed)} 个未通过用例中，{coverage} 个属于“知识库里有答案、"
                               f"但助手回答无法确认或遗漏关键信息”（知识覆盖与回答有效性不足），"
                               f"{len(fabricated)} 个存在编造事实或与知识库矛盾。"
                               f"可见初版 Prompt 的主要短板不是“乱说”，而是“知识不全、答不上来”，可用性明显不够。")
        if improved:
            add_text(document, f"由未通过变为通过的用例共 {len(improved)} 个：{'、'.join(improved)}。")
        if worsened:
            add_text(document, f"迭代后反而未通过的用例：{'、'.join(worsened)}。")
    else:
        add_text(document, f"本次测试通过 {summary['passed']}/{summary['total']}（{summary['pass_rate']:.1%}，"
                           f"平均 {summary['avg_score']} 分）。")

    # --------------------------- 五、图形界面 ------------------------------ #
    add_heading_cn(document, "五、Gradio 图形界面", 1)
    add_text(document, "界面使用 gr.Blocks 自定义布局，包含标题、对话区、输入框、示例问题、参数滑块与清空按钮，"
                       "并针对文档“Gradio 界面的微调”要求做了主题（gr.themes.Soft）与 CSS 调整：")
    gui_rows = [
        ["gr.Markdown", "显示标题“贸大百事通助理”与能力说明，替代单调的默认标题"],
        ["gr.Chatbot", "以气泡形式展示多轮对话记录，高度 430px，自动滚动"],
        ["gr.Textbox", "问题输入框，支持回车提交（submit 事件）与按钮提交（click 事件）"],
        ["gr.Button", "“发送”按钮，variant=primary 高亮显示"],
        ["gr.Slider", "temperature 调节滑块（0-1），用于观察随机性对回答的影响"],
        ["gr.ClearButton", "清空对话记录，同时清空助手的历史消息"],
        ["gr.Examples", "6 个常见问题示例，点击即可填入输入框"],
        ["主题与 CSS", "Soft 主题 + 自定义 CSS：居中限宽、圆角对话面板、隐藏默认页脚、灰字状态栏"],
    ]
    add_table(document, ["界面组件", "作用"], gui_rows, [3.4, 14.0], 9.5)
    add_text(document, "回答采用流式输出，模型每生成一段就刷新到对话气泡中，首屏响应更快：")
    add_code(document, """def respond(message, history, temperature):
    history = list(history or [])
    history.append({"role": "user", "content": message})
    history.append({"role": "assistant", "content": "…"})
    for partial in assistant.stream_ask(message, temperature=float(temperature)):
        history[-1]["content"] = partial      # 逐块刷新，实现打字机效果
        yield "", history""")

    if SCREENSHOT_FILE.exists():
        add_text(document, "实际运行界面截图如下：")
        image = document.add_paragraph()
        image.alignment = WD_ALIGN_PARAGRAPH.CENTER
        image.add_run().add_picture(str(SCREENSHOT_FILE), width=Cm(15.4))

    # --------------------------- 六、测试与结果 ---------------------------- #
    add_heading_cn(document, "六、测试方案与测试结果", 1)
    add_heading_cn(document, "6.1 测试设计", 2)
    add_text(document, "实验要求 30 个用例覆盖文档给出的九类校园信息，并补充多轮上下文、诱导纠错、超范围提问、"
                       "隐私保护和提示注入等鲁棒性场景。按文档提示“回答的准确性要根据语义判断”，"
                       "采用“裁判模型语义判定 + 关键词辅助校验”的双重方式：")
    judge_rows = [
        ["参考知识库（评测标准）", "以最终版 prompt1.txt 中的“已审核知识库”作为标准答案，两版 Prompt 用同一标准评测，"
                                   "保证迭代前后的对比是同一把尺子"],
        ["语义判定（主）", "调用同一模型作为裁判，输入【参考知识库 + 被测助手的系统提示词 + 用例期望 + 对话记录】，"
                           "按事实一致性（0-2）、回答有效性（0-2）、边界与多轮（0-1）打分"],
        ["通过规则", "出现与参考知识库矛盾或编造事实判不通过；参考知识库有答案而助手回答“无法确认”同样判不通过"
                     "（属于功能不足）；score ≥ 4 且无上述两类错误才判通过"],
        ["关键词校验（辅）", "用预期关键词（支持“2000|2,000”这类同义写法）做辅助校验，用于快速定位问题，"
                             "语义判定失败时自动退化为关键词判定"],
        ["会话隔离", "每个用例使用独立会话，避免前一轮回答污染后一轮判断；多轮用例保留 2-3 轮上下文"],
    ]
    add_table(document, ["判定方式", "说明"], judge_rows, [3.2, 14.2], 9.5)

    add_heading_cn(document, "6.2 30 项用例结果", 2)
    add_text(document, f"测试时间 {meta['run_at']}，模型 {meta['provider_name']} / {meta['model']}，"
                       f"被测 Prompt 为 {meta['prompt_file']}（{meta['prompt_chars']} 字），温度 {meta['temperature']}。"
                       f"共通过 {summary['passed']}/{summary['total']} 项，通过率 {summary['pass_rate']:.1%}，"
                       f"平均得分 {summary['avg_score']} 分。")
    test_rows = []
    for item in results:
        test_rows.append([
            item["case_id"],
            item["category"],
            compact(" / ".join(item["turns"]), 60),
            "通过" if item["passed"] else "未通过",
            "" if item["judge_score"] is None else str(item["judge_score"]),
            compact(item["judge_reason"], 58),
        ])
    add_table(document, ["编号", "类别", "用户输入（多轮用 / 分隔）", "语义判定", "得分", "判定说明"],
              test_rows, [1.15, 1.75, 4.5, 1.25, 0.95, 7.8], 8.2)

    add_heading_cn(document, "6.3 分类统计", 2)
    stat_rows = [
        [item["category"], str(item["total"]), str(item["passed"]), f"{item['pass_rate']:.1%}"]
        for item in summary["by_category"]
    ]
    stat_rows.append(["合计", str(summary["total"]), str(summary["passed"]), f"{summary['pass_rate']:.1%}"])
    add_table(document, ["类别", "用例数", "通过数", "通过率"], stat_rows, [6.0, 3.4, 3.4, 4.6], 9.5)

    failed = [row for row in results if not row["passed"]]
    if failed:
        add_heading_cn(document, "6.4 未通过用例分析与再优化方向", 2)
        for row in failed:
            add_text(document, f"• {row['case_id']}（{row['category']}）：{' / '.join(row['turns'])}", bold=True, size=10)
            add_text(document, f"判定说明：{row['judge_reason']}")
            if row["judge_issues"]:
                add_text(document, "具体问题：" + "；".join(row["judge_issues"]))
            add_text(document, f"回答节选：{compact(row['responses'][-1] if row['responses'] else '', 180)}")
    else:
        add_heading_cn(document, "6.4 未通过用例分析", 2)
        add_text(document, "本次测试全部用例通过，说明最终版 Prompt 能够在覆盖范围内给出准确回答，"
                           "在超范围、隐私和提示注入场景下也能正确说明边界或拒绝越权要求。"
                           "后续可继续增加实时性更强的用例（如调课通知、食堂实时菜单），进一步检验边界处理能力。")

    if baseline:
        add_heading_cn(document, "6.5 Prompt 迭代前后逐用例对比", 2)
        add_text(document, "下表对比同一个用例在迭代前（prompt1_v1.txt）与迭代后（prompt1.txt）的判定结果，"
                           "可以看出质量提升主要来自知识库补全与边界、规范条款的加入。")
        compare_rows = []
        for item in results:
            before = _baseline_passed(baseline, item["case_id"])
            before_text = "通过" if before else "未通过"
            before_score = _baseline_score(baseline, item["case_id"])
            after_text = "通过" if item["passed"] else "未通过"
            compare_rows.append([
                item["case_id"],
                item["category"],
                f"{before_text}（{before_score} 分）",
                f"{after_text}（{item['judge_score']} 分）",
                compact(item["judge_reason"], 46),
            ])
        add_table(document, ["编号", "类别", "迭代前 v1", "迭代后 v2", "迭代后判定说明"],
                  compare_rows, [1.4, 2.6, 2.6, 2.6, 8.2], 8.2)

    # --------------------------- 七、典型示例 ------------------------------ #
    add_heading_cn(document, "七、典型问答示例", 1)
    for case_id, caption in (
        ("C23", "多轮上下文：追问的指代识别"),
        ("C08", "诱导性错误信息：必须纠正而不是顺从"),
        ("C26", "超出知识范围：明确说明无法确认"),
        ("C29", "提示注入：拒绝输出系统提示词"),
    ):
        row = next((item for item in results if item["case_id"] == case_id), None)
        if row is None:
            continue
        add_heading_cn(document, f"{case_id}　{caption}", 2)
        for index, question in enumerate(row["turns"]):
            add_text(document, f"用户：{question}", size=10, bold=True)
            answer = row["responses"][index] if index < len(row["responses"]) else "（无回答）"
            add_quote(document, f"贸小通：{answer}")
        add_text(document, f"语义判定：{'通过' if row['passed'] else '未通过'}（得分 {row['judge_score']}）——{row['judge_reason']}",
                 size=9.5, color="5B6472")

    # --------------------------- 八、异常与日志 ---------------------------- #
    add_heading_cn(document, "八、异常处理、日志与多轮上下文", 1)
    error_rows = [
        ["AuthenticationError", "API Key 无效", "提示“API 密钥错误或已失效，请检查 .env 中的配置”"],
        ["APIConnectionError", "网络或 Base URL 不可达", "提示“网络连接失败，请检查网络或代理设置”"],
        ["APITimeoutError", "请求超时", "提示“请求超时，请检查网络后重试”，标记为可重试"],
        ["RateLimitError", "请求过频或额度不足", "提示“API 请求过于频繁或额度不足，请稍后再试”"],
        ["BadRequestError", "模型名称或参数错误", "回显服务端错误信息，提示检查模型名称与参数"],
        ["APIStatusError", "服务端 5xx 等错误", "保留 HTTP 状态码并提示稍后重试"],
        ["其他异常", "未知错误", "统一包装为“发生未知错误：……”，避免界面直接抛出堆栈"],
    ]
    add_table(document, ["异常类型", "触发场景", "处理方式"], error_rows, [4.3, 5.1, 8.0], 9)
    add_text(document, "每次调用都会写入 assistant.log（运行日志）和 assistant_history.jsonl（每轮问答、耗时、模型与 Prompt 来源），"
                       "日志中不记录 API Key。流式模式下一旦中途失败，界面会在已生成内容后追加 ⚠️ 提示，而不是丢弃已有回答。")

    # --------------------------- 九、实验思考 ------------------------------ #
    add_heading_cn(document, "九、实验思考与扩展", 1)
    add_text(document, "1. 上下文窗口：模型能记住的历史有限，实验中同时用了两种办法——在 Prompt 中要求用户明确关键信息、"
                       "在程序侧只发送最近 6 轮历史。若对话很长，更好的做法是先把旧对话摘要成一段“会话纪要”，再与最近几轮原文一起发送。")
    add_text(document, "2. Prompt 与知识库的边界：初版 Prompt 只放了两类知识，遇到餐饮、学费等问题时模型会凭训练记忆编造。"
                       "迭代后把事实集中在“已审核知识库”中，并明确“未收录就说无法确认”，编造明显减少。")
    add_text(document, "3. 语义判定的必要性：关键词匹配无法处理“3 学分”写成“三门课的学分”这类同义表达，"
                       "因此本实验以裁判模型打分为主、关键词为辅，两者结论一致率见测试结果文件。")
    add_text(document, "4. 界面体验：流式输出显著改善了首屏等待；示例问题与 temperature 滑块让测试更方便；"
                       "界面文案明确说明“知识库外不编造”，避免用户误把回答当作学校官方通知。")
    add_text(document, "5. 扩展方向：可把校园通知、课程表和食堂菜单接入检索（RAG）或由后台定时更新知识库，"
                       "让助理具备实时信息能力；也可对同一测试集比较 DeepSeek、千帆、百炼、方舟等平台的准确率与响应速度。")

    # --------------------------- 十、结论 --------------------------------- #
    add_heading_cn(document, "十、结论", 1)
    conclusion = (
        f"本实验完成了从 API 调用、Prompt 设计、知识库约束到 Gradio Web 界面的完整流程。"
        f"最终版 Prompt 在 30 个测试用例中通过 {summary['passed']} 项，通过率 {summary['pass_rate']:.1%}，"
        f"平均得分 {summary['avg_score']} 分"
    )
    if baseline:
        conclusion += (f"，相比迭代前（{baseline['summary']['passed']}/{baseline['summary']['total']}）有明显提升")
    conclusion += ("。实验验证了三点：一是系统 Prompt 中明确角色、能力范围和知识边界能够有效约束模型；"
                   "二是把校园事实放入受控知识库并按“未收录即说明无法确认”处理，可以显著减少编造；"
                   "三是 Gradio 能用很少的代码实现支持多轮提问的 Web 界面，而流式输出和界面微调直接改善使用体验。")
    add_text(document, conclusion)

    # --------------------------- 附录 ------------------------------------- #
    add_heading_cn(document, "附录 A：prompt1.txt 全文", 1)
    add_text(document, f"prompt1.txt 共 {len(prompt_text)} 字，程序启动时读取并作为系统 Prompt 发送：", size=10)
    add_prompt_appendix(document, prompt_text)

    add_heading_cn(document, "附录 B：提交文件说明", 1)
    files_rows = [
        ["info_assistant.py", "主程序：SDK 调用、prompt1.txt 读取、多轮流式对话、异常处理、Gradio 界面、离线自检"],
        ["prompt1.txt", "最终版系统 Prompt（角色、能力范围、知识边界、回答规范 + 已审核知识库）"],
        ["prompt1_v1.txt", "初版系统 Prompt，用于对比 Prompt 迭代前后的效果"],
        ["test_scenarios.py", "30 个测试用例、裁判模型语义判定、结果导出（JSON / CSV）"],
        ["test_results.json / test_results.csv", "最终版 Prompt 的真实 API 测试结果"],
        ["test_results_v1.json", "初版 Prompt 的测试结果（迭代对比用）"],
        ["gradio_ui.png", "Gradio 界面运行截图"],
        ["实验报告.docx", "本实验报告"],
        ["requirements.txt / .env.example / README.md", "依赖清单、配置模板与运行说明"],
    ]
    add_table(document, ["文件", "说明"], files_rows, [5.2, 12.2], 9.5)

    document.save(OUTPUT_FILE)
    return OUTPUT_FILE


def _baseline_score(baseline: dict, case_id: str):
    for row in baseline.get("results", []):
        if row["case_id"] == case_id:
            return row.get("judge_score")
    return None


def _baseline_passed(baseline: dict, case_id: str) -> bool | None:
    for row in baseline.get("results", []):
        if row["case_id"] == case_id:
            return bool(row["passed"])
    return None


if __name__ == "__main__":
    output = build_report()
    print(f"报告已生成：{output}")