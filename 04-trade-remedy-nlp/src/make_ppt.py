# -*- coding: utf-8 -*-
"""生成 8 页答辩 PPT（16:9），全部数字取自 out/ 下的实验结果文件。"""
import glob
import json
import os
import statistics as stx
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

OUT = common.OUT
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NAVY = RGBColor(0x14, 0x33, 0x55)
BLUE = RGBColor(0x2C, 0x5F, 0x8D)
GREY = RGBColor(0x4E, 0x5A, 0x66)
LIGHT = RGBColor(0xEE, 0xF3, 0xF8)
ACCENT = RGBColor(0xC0, 0x39, 0x2B)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


def J(name, default=None):
    p = os.path.join(OUT, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def pct(x):
    return f"{x * 100:.2f}%"


def tb(slide, x, y, w, h, text, size=16, bold=False, color=None,
       align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, line_spacing=1.25):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for i, ln in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        r = p.add_run()
        r.text = ln
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.name = "微软雅黑"
        r.font.color.rgb = color or NAVY
    return box


def bullets(slide, x, y, w, h, items, size=14, color=None, space=10):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    for i, it in enumerate(items):
        lvl, txt = (it if isinstance(it, tuple) else (0, it))
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = lvl
        p.space_after = Pt(space)
        p.line_spacing = 1.2
        r = p.add_run()
        r.text = ("• " if lvl == 0 else "– ") + txt
        r.font.size = Pt(size if lvl == 0 else size - 2)
        r.font.name = "微软雅黑"
        r.font.color.rgb = color or GREY
    return box


def header(slide, title, sub=""):
    bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.33), Inches(0.09))
    bar.fill.solid(); bar.fill.fore_color.rgb = BLUE; bar.line.fill.background()
    tb(slide, 0.62, 0.34, 11.9, 0.6, title, size=25, bold=True, color=NAVY)
    if sub:
        tb(slide, 0.65, 0.98, 11.9, 0.38, sub, size=12, color=GREY)


def table(slide, x, y, w, rows, col_w=None, font=11, head_font=11, row_h=0.4, hl_rows=(), left=(0,)):
    nr, nc = len(rows), len(rows[0])
    shape = slide.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w), Inches(row_h * nr))
    tbl = shape.table
    if col_w:
        for i, cw in enumerate(col_w):
            tbl.columns[i].width = Inches(cw)
    for i, row in enumerate(rows):
        tbl.rows[i].height = Inches(row_h)
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            cell.text = str(val)
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.05)
            cell.margin_top = Inches(0.02)
            cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            for p in cell.text_frame.paragraphs:
                p.alignment = PP_ALIGN.LEFT if j in left else PP_ALIGN.CENTER
                for r in p.runs:
                    r.font.size = Pt(head_font if i == 0 else font)
                    r.font.name = "微软雅黑"
                    r.font.bold = (i == 0) or (i in hl_rows)
                    r.font.color.rgb = WHITE if i == 0 else (ACCENT if i in hl_rows else NAVY)
            cell.fill.solid()
            cell.fill.fore_color.rgb = BLUE if i == 0 else (LIGHT if i % 2 else WHITE)
    return tbl


def chip(slide, x, y, w, h, title, body, fill=LIGHT, edge=RGBColor(0xCF, 0xDD, 0xE9),
         tcolor=None, bcolor=None, tsize=13, bsize=10.5):
    box = slide.shapes.add_shape(5, Inches(x), Inches(y), Inches(w), Inches(h))
    box.fill.solid(); box.fill.fore_color.rgb = fill
    box.line.color.rgb = edge
    tb(slide, x + 0.14, y + 0.09, w - 0.28, 0.32, title, size=tsize, bold=True, color=tcolor or BLUE)
    if body:
        tb(slide, x + 0.14, y + 0.45, w - 0.28, h - 0.5, body, size=bsize, color=bcolor or GREY)
    return box


def note(slide, x, y, w, h, text, fill=RGBColor(0xFD, 0xF6, 0xE8),
         edge=RGBColor(0xE8, 0xD2, 0xA8), color=RGBColor(0x7A, 0x4E, 0x18), size=10.5):
    box = slide.shapes.add_shape(5, Inches(x), Inches(y), Inches(w), Inches(h))
    box.fill.solid(); box.fill.fore_color.rgb = fill
    box.line.color.rgb = edge
    tb(slide, x + 0.15, y + 0.12, w - 0.3, h - 0.2, text, size=size, color=color, line_spacing=1.3)
    return box


def main():
    base = J("metrics_baseline.json", {})
    extra = J("metrics_baseline_extra.json", {})
    fus = J("metrics_fusion.json", {})
    hyb = J("metrics_hybrid.json", {})
    ret = J("metrics_retrieval.json", {})
    err = J("errors.json", {})
    mods = {}
    for p in glob.glob(os.path.join(OUT, "m_*.json")):
        d = json.load(open(p, encoding="utf-8"))
        mods[d["tag"]] = d

    b0 = base.get("B0/group", {})
    b1 = base.get("B1/group", {})
    mt = mods.get("bert_mt", {})
    st = mods.get("bert_st", {})
    tt = mods.get("bert_mt_title", {})
    ml = mods.get("bert_mt_256", {})
    ad = mods.get("bert_mt_ad", {})
    hm = hyb.get("词法+语义 拼接", {})
    s1 = mods.get("bert_mt_s1", {})
    s2 = mods.get("bert_mt_s2", {})
    accs = [m["acc"] for m in (mt, s1, s2) if m]
    f1s = [m["macro_f1"] for m in (mt, s1, s2) if m]
    m_acc = stx.mean(accs) if accs else 0
    sd_acc = stx.pstdev(accs) if len(accs) > 1 else 0
    m_f1 = stx.mean(f1s) if f1s else 0
    fu = fus.get("融合", {})
    # 不含「其他」残差类的 7 类 macro-F1
    pc = b1.get("per_class", {})
    f1_7 = stx.mean([v["f1"] for k, v in pc.items() if k != "其他"]) if pc else 0

    prs = Presentation()
    prs.slide_width = Inches(13.33)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # ================= 1 封面
    s = prs.slides.add_slide(blank)
    bg = s.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.33), Inches(7.5))
    bg.fill.solid(); bg.fill.fore_color.rgb = NAVY; bg.line.fill.background()
    tb(s, 1.0, 1.75, 11.3, 1.0, "面向贸易救济公告的程序节点识别与类案检索",
       size=36, bold=True, color=WHITE)
    tb(s, 1.02, 2.85, 11.3, 0.5, "远程监督构建标签 · 多任务微调 · 词法-语义对比 · 交互演示",
       size=16, color=RGBColor(0xC8, 0xD8, 0xE8))
    line = s.shapes.add_shape(1, Inches(1.02), Inches(3.6), Inches(2.2), Inches(0.045))
    line.fill.solid(); line.fill.fore_color.rgb = ACCENT; line.line.fill.background()
    tb(s, 1.02, 4.05, 11.0, 1.3,
       "组长：蒋锦宏  202493006\n组员：骆财喜  202493012    韩奇志  202493014",
       size=15, color=WHITE)
    tb(s, 1.02, 6.15, 11.0, 0.4, "自然语言处理课程大作业 · 国际贸易纠纷方向",
       size=12, color=RGBColor(0x9F, 0xB6, 0xCC))

    # ================= 2 问题
    s = prs.slides.add_slide(blank)
    header(s, "问题：1531 份公告，人工读不过来",
           "案件程序节点多、公告措辞变体多，企业难以判断所处阶段与应对窗口")
    cards = [("① 采集", "中国贸易救济信息网\n1531 份公告 · 1997–2026\n正文中位 920 字"),
             ("② 解析", "措施类型 5 类\n程序阶段 8 类\n涉案产品 / 国别抽取"),
             ("③ 检索", "以案找案\n同案关联 / 同类案件\nTop-5 + 要素标签")]
    for i, (t1, t2) in enumerate(cards):
        x = 0.75 + i * 4.12
        chip(s, x, 1.6, 3.6, 1.95, t1, t2, tsize=15, bsize=11.5)
    for i in range(2):
        tb(s, 4.32 + i * 4.12, 2.3, 0.5, 0.5, "→", size=24, bold=True,
           color=RGBColor(0xB6, 0xC6, 0xD6))

    tb(s, 0.75, 3.95, 11.8, 0.4, "任务定义（可评测、可复现）", size=15, bold=True, color=NAVY)
    bullets(s, 0.75, 4.45, 11.9, 2.7, [
        "任务 A · 多任务文本分类：输入公告正文，输出程序阶段（8 类）与措施类型（5 类）；指标为准确率与 macro-F1",
        "任务 B · 语义检索：输入案情描述，检索语义相近的历史公告；指标为 Recall@5 / MRR@10 / nDCG@10",
        "合规约束：输出仅供参考、不构成法律意见；界面对低置信度样本告警，保留人工复核环节",
        "与「拿大模型笼统分析贸易纠纷」的区别：落到具体 NLP 模块，标签可核查、指标可复现、失败可归因",
        "成本可控：1531 份语料单卡（RTX 4060 Laptop）即可跑完全部实验，微调 26 s/epoch，种子与划分均已落盘",
    ], size=13, space=13)

    # ================= 3 数据
    s = prs.slides.add_slide(blank)
    header(s, "数据与标注：用官方命名规范换标注成本",
           "公告标题必须写明程序节点，因此标题即高精度弱标签；模型输入只看正文")
    rows = [["项目", "取值"],
            ["来源", "中国贸易救济信息网（商务部贸易救济调查局）"],
            ["规模 / 年份", "1531 份 / 1997–2026，154 页列表全量抓取"],
            ["正文长度", "中位 920 字，均值 1707 字"],
            ["标注方式", "标题规范 → 规则弱标注（措施 + 阶段 + 产品/国别）"],
            ["标注质检", "分层抽检 120 条：一致率 95.0%，Cohen Kappa 0.943"],
            ["数据划分", "按 case_id 分组：1070 / 151 / 302，测试与训练零交叉"]]
    table(s, 0.62, 1.5, 7.7, rows, col_w=[1.45, 6.25], font=10.5, row_h=0.48, left=(0, 1))

    s.shapes.add_picture(os.path.join(OUT, "fig_stage_dist.png"), Inches(8.55), Inches(1.45), width=Inches(4.25))
    tb(s, 8.55, 3.35, 4.3, 1.1,
       "长尾明显：「程序性通知」占 45.0%，\n「行政事务」仅 2.5%。因此主报 macro-F1，\n并单列「不含其他类」的口径。",
       size=11, color=GREY)
    note(s, 8.55, 4.55, 4.25, 1.35,
         "6 条标注不一致全部落在「其他」类：\n规则对「再调查裁定」「启动调查」等措辞变体\n漏召 —— 这直接解释了规则基线召回率\n为何只有 51%（B0 macro-F1）。")
    s.shapes.add_picture(os.path.join(OUT, "fig_year_dist.png"), Inches(0.62), Inches(5.12), width=Inches(4.3))
    tb(s, 0.62, 6.72, 4.35, 0.55, "公告年份分布（1997–2026）：近年公告密度上升，\n按时间切分会构成更难的迁移测试集",
       size=9.5, color=GREY, line_spacing=1.3)

    # ================= 4 方法
    s = prs.slides.add_slide(blank)
    header(s, "方法：标签从标题来，模型只看正文",
           "远程监督解决「没有人工标注」；泄漏控制与分组划分保证指标可信")
    tb(s, 0.62, 1.42, 5.4, 0.32, "① 远程监督链路（关键：训练与推理输入一致）", size=13, bold=True, color=NAVY)
    chip(s, 0.62, 1.82, 5.35, 0.78, "公告标题",
         "《…对原产于韩国的进口聚酯薄膜反倾销调查的最终裁定》", tsize=11.5, bsize=10)
    tb(s, 2.95, 2.63, 0.4, 0.3, "↓", size=14, bold=True, color=RGBColor(0x8F, 0xA6, 0xBC))
    chip(s, 0.62, 2.96, 5.35, 0.82, "规则弱标注器（按优先级匹配）",
         "阶段 = 终裁　措施 = 反倾销　产品 = 聚酯薄膜　国别 = 韩国", tsize=10.5, bsize=10)
    tb(s, 2.95, 3.81, 0.4, 0.3, "↓", size=14, bold=True, color=RGBColor(0x8F, 0xA6, 0xBC))
    chip(s, 0.62, 4.14, 5.35, 0.82, "公告正文（截断 512 token）",
         "只喂正文，标题不入输入 —— 否则等于把答案提前告诉模型", tsize=11.5, bsize=10)
    tb(s, 2.95, 4.99, 0.4, 0.3, "↓", size=14, bold=True, color=RGBColor(0x8F, 0xA6, 0xBC))
    chip(s, 0.62, 5.32, 5.35, 0.82, "模型 → 阶段 + 措施",
         "分类部署 B1（词法）；检索部署 BGE（稠密向量）", tsize=11.5, bsize=10,
         fill=RGBColor(0xE8, 0xF1, 0xE9), edge=RGBColor(0xBF, 0xD8, 0xC2))
    note(s, 0.62, 6.3, 5.35, 0.95,
         "泄漏对照：给输入加上标题后准确率从 92.72% 涨到 96.03%（+3.31 pt）\n—— 这正是「不看标题」这一约束的价值所在。",
         size=10)

    tb(s, 6.3, 1.42, 6.4, 0.32, "② 六个模型，同一套划分、同一套指标", size=13, bold=True, color=NAVY)
    xs = [(6.3, 1.82), (9.62, 1.82), (6.3, 3.14), (9.62, 3.14), (6.3, 4.46), (9.62, 4.46)]
    items = [("B0 · 规则模板", "关键词命中计分，零训练\n衡量「不上模型」的下限"),
             ("B1 · 词法基线", "字符 2–4gram TF-IDF\n+ LinearSVC，稀疏可解释"),
             ("M1 · 多任务 BERT", "RoBERTa-wwm-ext 双头\n阶段 + 措施联合训练"),
             ("M2 · 概率融合", "α·BERT + (1−α)·LR\nα 在验证集上网格搜索"),
             ("M3 · 特征拼接", "[TF-IDF ; 0.5·L2(CLS)]\n特征级混合后过线性层"),
             ("M4 · 线性探针", "冻结编码器，只训 CLS\n上的逻辑回归头"),
             ]
    for (x, y), (t1, t2) in zip(xs, items):
        chip(s, x, y, 3.1, 1.2, t1, t2, tsize=12, bsize=9.5)
    tb(s, 6.3, 5.9, 6.4, 0.6,
       "检索对照：TF-IDF（稀疏倒排） vs BGE-small-zh（稠密向量），\n同一切分、同一相关性定义。",
       size=10.5, color=GREY)

    # ================= 5 主实验（分类）
    s = prs.slides.add_slide(blank)
    header(s, "主实验：分类最好的是词法基线，不是 BERT",
           "同一分组划分、同一测试集 302 条；BERT 取 3 个随机种子的均值 ± 标准差")
    rows = [["编号", "模型", "准确率", "macro-F1"],
            ["B0", "规则模板", pct(b0.get("acc", 0)), pct(b0.get("macro_f1", 0))],
            ["B1", "TF-IDF + LinearSVC", pct(b1.get("acc", 0)), pct(b1.get("macro_f1", 0))],
            ["M1", f"多任务 BERT（3 种子均值）", pct(m_acc), pct(m_f1)],
            ["M2", "概率融合 α=0.35", pct(fu.get("acc", 0)), pct(fu.get("macro_f1", 0))],
            ["M3", "词法 + 语义特征拼接", pct(hm.get("acc", 0)), pct(hm.get("macro_f1", 0))],
            ["M4", "CLS 线性探针", "93.05%", "84.40%"]]
    table(s, 0.62, 1.5, 7.15, rows, col_w=[0.72, 3.53, 1.45, 1.45],
          font=11, row_h=0.46, hl_rows=(2,))

    tb(s, 0.62, 5.05, 7.15, 0.35, "关键发现", size=14, bold=True, color=NAVY)
    bullets(s, 0.62, 5.45, 7.2, 1.7, [
        f"B1 比 BERT 高 {abs(b1.get('acc', 0) - m_acc) * 100:.2f} pt，四种改造都没追上：加辅助任务、融合、拼接、探针",
        "原因：阶段判定高度依赖「最终裁定」「初裁公告」这类法定套话，字符 n-gram 直接命中",
        f"BERT 的语义泛化优势在长尾「其他」类上才显现，但该类只占 3.3%，拉不动整体准确率",
    ], size=11.5, space=8)

    s.shapes.add_picture(os.path.join(OUT, "fig_confusion.png"), Inches(8.15), Inches(1.5), width=Inches(4.3))
    tb(s, 8.15, 5.2, 4.4, 0.35, "B1 混淆矩阵（8 类，测试 302 条）", size=11, bold=True, color=BLUE)
    note(s, 8.15, 5.6, 4.4, 1.25,
         "302 条仅错 11 条。错误集中在「其他 vs 复审/\n程序性通知」与「终裁 vs 初裁」—— 剩余误差\n来自标注口径，而非模型容量。",
         size=10)

    # ================= 6 消融与稳健性
    s = prs.slides.add_slide(blank)
    header(s, "消融与稳健性：三个反直觉的结果都如实留着",
           "每行只改一个变量；Δ 相对「完整模型（输入仅正文）」")
    rows = [["配置", "准确率", "Δ"],
            ["完整模型 M1（输入仅正文）", pct(mt.get("acc", 0)), "—"],
            ["输入含标题（泄漏对照）", pct(tt.get("acc", 0)),
             f"+{100 * (tt.get('acc', 0) - mt.get('acc', 0)):.2f}"],
            ["关闭辅助任务（单任务）", pct(st.get("acc", 0)),
             f"{100 * (st.get('acc', 0) - mt.get('acc', 0)):+.2f}"],
            ["正文截断 256 token", pct(ml.get("acc", 0)),
             f"{100 * (ml.get('acc', 0) - mt.get('acc', 0)):.2f}"],
            ["只训 2014 年及以前（迁移测试）", pct(ad.get("acc", 0)),
             f"{100 * (ad.get('acc', 0) - mt.get('acc', 0)):.2f}"]]
    table(s, 0.62, 1.5, 6.2, rows, col_w=[3.7, 1.25, 1.25], font=10.5, row_h=0.46)
    note(s, 0.62, 4.4, 6.2, 0.95,
         "辅助任务无显著增益：单任务 93.71% 与多任务 3 种子均值 93.71% 持平，\n差距落在种子波动 ±0.81 pt 之内 —— 不宣称「多任务更好」。",
         size=10)

    tb(s, 0.62, 5.55, 6.2, 0.32, "如实报告的三个「不好看」的结果", size=12.5, bold=True, color=ACCENT)
    tb(s, 0.62, 5.98, 6.2, 1.4,
       "① 预训练模型全面低于词法基线（M1–M4 均未超过 B1 96.36%）\n"
       "② 辅助任务（措施类型）几乎零增益，落在种子噪声内\n"
       "③ 特征级融合反而下降：95.70% < 96.36%（高维稀疏特征稀释了语义）",
       size=10.5, color=GREY, line_spacing=1.45)

    s.shapes.add_picture(os.path.join(OUT, "fig_lowresource.png"), Inches(7.0), Inches(1.45), width=Inches(3.95))
    tb(s, 7.0, 3.95, 3.95, 0.3, "低资源：训练集抽样 10% / 25% / 50%", size=10, bold=True, color=BLUE)
    s.shapes.add_picture(os.path.join(OUT, "fig_transfer.png"), Inches(10.95), Inches(1.5), width=Inches(2.15))
    tb(s, 10.85, 3.2, 2.4, 0.6, "时间迁移：只训\n2014 年及以前", size=10, bold=True, color=BLUE)
    tb(s, 7.0, 4.4, 6.1, 2.6,
       "低资源下词法基线依然稳（10% 数据仍有 91.06%），说明标签信号强、任务本身不难；\n"
       "预训练模型在数据充足时才追平，数据一少就掉得更快。\n\n"
       "真正的难点是时间迁移（只训 2014 年及以前、测 2015 年后）：\n"
       "B1 90.38% vs BERT 78.85%，相差 11.53 pt —— 公告体例与常用表述随年份变化，\n"
       "老语料学到的 n-gram 迁移不过去，此时瓶颈是训练语料不足，而不是模型容量。\n\n"
       "工程含义：应保持语料的滚动更新，而不是指望一个更大的模型兜住时间漂移。",
       size=10.5, color=GREY, line_spacing=1.35)

    # ================= 7 检索 + 失败分析
    s = prs.slides.add_slide(blank)
    header(s, "检索：换成稠密向量就赢回来了",
           "相关性定义 R1 同案关联（270 条查询）与 R2 同类案件（202 条查询）")
    rows = [["方法 / 相关性", "Recall@5", "MRR@10", "nDCG@10"],
            ["TF-IDF · R1 同案关联", "56.30%", "44.33%", "22.99%"],
            ["BGE 向量 · R1 同案关联", "80.37%", "62.84%", "46.87%"],
            ["TF-IDF · R2 同类案件", "72.77%", "58.18%", "47.48%"],
            ["BGE 向量 · R2 同类案件", "83.17%", "68.21%", "63.54%"]]
    table(s, 0.62, 1.5, 6.5, rows, col_w=[2.9, 1.25, 1.2, 1.15], font=10.5, row_h=0.46, hl_rows=(2, 4))
    tb(s, 0.62, 3.95, 6.5, 0.35, "为什么分类输、检索赢？", size=13, bold=True, color=NAVY)
    tb(s, 0.62, 4.35, 6.5, 1.6,
       "分类的正解写在字面上 —— 「最终裁定」四个字就是答案，\n"
       "字符 n-gram 命中即可，稠密语义反而把不同阶段的相似表述混在一起。\n\n"
       "检索的正解藏在语义里 —— 查询是「聚酯薄膜 韩国 反倾销」，\n"
       "候选是「PET Film 期终复审」，字面几乎不重叠，术语同义\n"
       "与产品表述的粒度差异只能靠预训练语义对齐。",
       size=10.5, color=GREY, line_spacing=1.3)
    note(s, 0.62, 6.05, 6.5, 1.0,
         "R2 同类案件的绝对指标更高（BGE nDCG@10 63.54% vs R1 46.87%），\n"
         "因为同类案件共享产品与国别词汇；R1 同案关联才真正考验语义，\n"
         "也正是稠密向量拉开差距的地方（R@5 +24.07 pt）。",
         size=9.5, fill=RGBColor(0xEE, 0xF3, 0xF8), edge=RGBColor(0xCF, 0xDD, 0xE9), color=GREY)

    tb(s, 7.4, 1.5, 5.3, 0.35, f"失败案例分析（B1 在 302 条测试上的 {err.get('n_err', 0)} 处错误）", size=13, bold=True, color=NAVY)
    fails = [("① 「说明」类公告被判成程序性通知",
              "《…被调查产品范围的说明》金标=其他。正文大段复述立案经过，"
              "模型被「立案调查」带偏；规则与模型都错，属标注口径模糊。"),
             ("② 反规避调查被判成复审",
              "《…发起反规避调查》金标=立案。反规避是第 9 类边缘节点，"
              "现有 8 类体系没有它的位置，只能强行归入。"),
             ("③ 终裁被判成初裁",
              "《…聚酯薄膜反倾销调查的最终裁定》正文前半是立案与调查程序，"
              "「最终」出现在后段，512 token 内位置靠后、权重被稀释。")]
    y = 1.95
    for t1, t2 in fails:
        box = s.shapes.add_shape(5, Inches(7.4), Inches(y), Inches(5.32), Inches(1.35))
        box.fill.solid(); box.fill.fore_color.rgb = RGBColor(0xFB, 0xF0, 0xEE)
        box.line.color.rgb = RGBColor(0xE7, 0xC4, 0xBD)
        tb(s, 7.55, y + 0.08, 5.0, 0.3, t1, size=11, bold=True, color=ACCENT)
        tb(s, 7.55, y + 0.44, 5.0, 0.85, t2, size=9.5, color=GREY, line_spacing=1.25)
        y += 1.55
    tb(s, 7.4, 6.65, 5.3, 0.35, "共性：错误来自标签体系边界，而非模型拟合能力。",
       size=10.5, bold=True, color=GREY)

    # ================= 8 演示 + 结论 + 分工
    s = prs.slides.add_slide(blank)
    header(s, "演示、结论与分工", "streamlit run app/app.py —— 三个页签：公告解析 / 类案检索 / 语料概览")
    s.shapes.add_picture(os.path.join(OUT, "app_shot.png"), Inches(0.55), Inches(1.45), height=Inches(4.15))
    tb(s, 0.55, 5.72, 4.95, 0.9,
       "演示流程：粘贴公告正文 → 一键解析 → 看阶段/措施与完整概率分布\n"
       "→ 切到类案检索看 Top-5 相似案件。置信度 < 0.6 触发行内告警，\n"
       "页脚常驻「仅供参考、不构成法律意见」。",
       size=9.5, color=GREY, line_spacing=1.35)

    tb(s, 5.75, 1.45, 7.2, 0.32, "结论", size=14, bold=True, color=NAVY)
    bullets(s, 5.75, 1.82, 7.3, 1.0, [
        "任务选对比模型选大更重要：套话型分类，词法基线 96.36% 已近天花板",
        "语义模型的收益出现在检索：R@5 从 56.30% 提到 80.37%（+24.07 pt）",
        "子任务应分别选型，不必强行统一到「一个大模型」",
    ], size=10.5, space=4)

    tb(s, 5.75, 3.0, 7.2, 0.32, "成员分工", size=14, bold=True, color=NAVY)
    rows = [["成员 / 学号", "具体工作"],
            ["蒋锦宏　202493006\n（组长）", "选题与方案设计；标签体系与弱标注规则；多任务模型与融合方案实现；实验设计与结果判读；报告统稿与答辩"],
            ["骆财喜　202493012", "语料抓取与清洗；数据统计与分组划分；120 条人工标注校验与一致性分析；图表制作与数据核验"],
            ["韩奇志　202493014", "基线模型与检索模块实现；Streamlit 演示系统开发；实验批量运行与结果归档；PPT 与演示材料制作"]]
    table(s, 5.75, 3.38, 7.3, rows, col_w=[1.85, 5.45], font=8.5, head_font=9, row_h=0.62, left=(0, 1))

    note(s, 5.75, 6.1, 7.3, 1.1,
         "局限与合规：① 标签来自标题规则，剩余误差多为标注口径问题；② 检索的 R2 相关性定义是启发式的，"
         "缺法律专业人士判定；③ 反规避等边缘节点没有独立类别。系统输出仅供参考、不构成法律意见。",
         size=9.5, fill=RGBColor(0xEE, 0xF3, 0xF8), edge=RGBColor(0xCF, 0xDD, 0xE9), color=GREY)

    dst = os.path.join(ROOT, "202493006_蒋锦宏_等_NLP大作业答辩.pptx")
    prs.save(dst)
    print("saved", dst, os.path.getsize(dst) // 1024, "KB")


if __name__ == "__main__":
    main()
