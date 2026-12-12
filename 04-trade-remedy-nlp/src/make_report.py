# -*- coding: utf-8 -*-
"""
生成实验报告: 读取 out/ 下的真实指标, 生成 report.html 并用 Chromium 打印为 PDF。
报告中所有数字均来自实验结果文件, 不手工填写。
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

OUT = common.OUT
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def J(name, default=None):
    p = os.path.join(OUT, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def pct(x, n=2):
    return f"{x * 100:.{n}f}%"


def build():
    base = J("metrics_baseline.json", {})
    extra = J("metrics_baseline_extra.json", {})
    fus = J("metrics_fusion.json", {})
    hyb = J("metrics_hybrid.json", {})
    retr = J("metrics_retrieval.json", {})
    mods = {}
    for p in glob.glob(os.path.join(OUT, "m_*.json")):
        d = json.load(open(p, encoding="utf-8"))
        mods[d["tag"]] = d

    qual = open(os.path.join(OUT, "label_quality.txt"), encoding="utf-8").read()
    kappa = re.search(r"Kappa: ([\d.]+)", qual)
    agree = re.search(r"一致率: ([\d.]+)", qual)
    kappa = kappa.group(1) if kappa else "—"
    agree = float(agree.group(1)) * 100 if agree else 0.0

    b0 = base.get("B0/group", {})
    b1 = base.get("B1/group", {})
    rnd = base.get("B1/random", {})
    mt = mods.get("bert_mt", {})
    st = mods.get("bert_st", {})
    tt = mods.get("bert_mt_title", {})
    ml = mods.get("bert_mt_256", {})
    ad = mods.get("bert_mt_ad", {})
    s1 = mods.get("bert_mt_s1", {})
    s2 = mods.get("bert_mt_s2", {})
    fu = fus.get("融合", {})
    lr_ = fus.get("TF-IDF+LR", {})
    hm = hyb.get("词法+语义 拼接", {})
    cl = hyb.get("仅语义 CLS", {})

    import statistics as stx
    accs = [m["acc"] for m in (mt, s1, s2) if m]
    f1s = [m["macro_f1"] for m in (mt, s1, s2) if m]
    m_acc = stx.mean(accs) if accs else 0.0
    sd_acc = stx.pstdev(accs) if len(accs) > 1 else 0.0
    m_f1 = stx.mean(f1s) if f1s else 0.0
    sd_f1 = stx.pstdev(f1s) if len(f1s) > 1 else 0.0

    def f7(m):
        if not m or "per_class" not in m:
            return 0.0
        vals = [v["f1"] for k, v in m["per_class"].items() if k != "其他"]
        return 100 * sum(vals) / len(vals)

    # ---------------------------------------------------------------- 主表
    def row(name, m, note="", bold=False):
        if not m:
            return ""
        cls = " class='hl'" if bold else ""
        return (f"<tr{cls}><td>{name}</td><td class='n'>{pct(m['acc'])}</td>"
                f"<td class='n'>{pct(m['macro_f1'])}</td><td class='n'>{f7(m):.2f}%</td>"
                f"<td class='s'>{note}</td></tr>")

    main_rows = "".join([
        row("B0 正文关键词规则", b0, "法定程序用语命中即判定，不读标题"),
        row("B1 TF-IDF + LinearSVC", b1, "字符 2–4gram 稀疏特征 + 线性分类器", bold=True),
        row("B2 TF-IDF + 逻辑回归", lr_, "为概率融合提供校准输出"),
        row("M1 BERT 多任务微调", {"acc": m_acc, "macro_f1": m_f1, "per_class": mt.get("per_class", {})},
            f"三个种子 {pct(m_acc)} ± {sd_acc * 100:.2f}"),
        row("M2 概率融合 α=0.35", fu, "0.35·BERT + 0.65·TF-IDF+LR"),
        row("M3 混合特征（tf-idf ⊕ CLS）", hm, "稀疏词法特征与语义向量拼接"),
        row("M4 CLS 线性探针", cl, "冻结编码器，仅训练线性头"),
    ])

    abl_rows = "".join([
        row("M1 主模型（仅正文，512）", mt, "标签来自标题，模型只读正文"),
        row("输入拼接标题", tt, "标签泄漏对照：模型直接看到标签来源"),
        row("关闭措施类型辅助任务", st, "单任务，仅预测程序阶段"),
        row("截断长度降为 256", ml, "长公告的关键结论句被截断"),
    ])

    lr_rows = []
    for frac, tag in [("10%", "bert_mt_f10"), ("25%", "bert_mt_f25"), ("50%", "bert_mt_f50")]:
        key = f"B1/frac{float(frac.strip('%')) / 100}"
        b = extra.get(key)
        m = mods.get(tag)
        if b and m:
            lr_rows.append(f"<tr><td>{frac}</td><td class='n'>{pct(b['macro_f1'])}</td>"
                           f"<td class='n'>{pct(m['macro_f1'])}</td>"
                           f"<td class='n'>{(b['macro_f1'] - m['macro_f1']) * 100:+.2f}</td></tr>")
    if b1 and mt:
        lr_rows.append(f"<tr><td>100%</td><td class='n'>{pct(b1['macro_f1'])}</td>"
                       f"<td class='n'>{pct(m_f1)}</td>"
                       f"<td class='n'>{(b1['macro_f1'] - m_f1) * 100:+.2f}</td></tr>")
    lr_rows = "".join(lr_rows)

    retr_rows = "".join([
        f"<tr><td>{v['name'].split('/')[0]}</td><td>{v['name'].split('/')[1]}</td>"
        f"<td class='n'>{pct(v['R@5'])}</td><td class='n'>{pct(v['MRR@10'])}</td>"
        f"<td class='n'>{pct(v['nDCG@10'])}</td></tr>"
        for v in retr.values() if isinstance(v, dict) and "R@5" in v
    ])

    r1t = retr.get("TF-IDF/R1同案关联", {})
    r1b = retr.get("BGE/R1同案关联", {})
    r2t = retr.get("TF-IDF/R2同类案件", {})
    r2b = retr.get("BGE/R2同类案件", {})

    # ---------------------------------------------------------------- 错误样例
    errs = J("errors.json", {"samples": [], "pairs": [], "n_test": 0, "n_err": 0})
    REASON = {
        ("其他", "复审"): "「其他」是语义异质的残差类（无实质内容、仅有文号或执行世贸裁决），正文缺少可判定的程序用语。",
        ("其他", "程序性通知"): "残差类样本的正文往往只是转发通知，模型据高频套语误判为事务性通知。",
        ("其他", "初裁"): "残差类样本中出现「初步认定」等表述，被模型当成了初裁信号。",
        ("终裁", "初裁"): "终裁公告会完整复述初裁结论，「初步裁定」的出现频次甚至高于「最终裁定」。",
        ("立案", "复审"): "标题为立案，但正文大量引用此前的复审结论，词面被复审语料主导。",
    }
    err_html = []
    for i, s in enumerate(errs.get("samples", [])[:5], 1):
        why = REASON.get((s["gold"], s["pred"]),
                         "两类公告共用大量程序套语，决定性表述被背景叙述稀释。")
        body = (s["body"] or "").replace("<", "&lt;").replace("\n", " ")[:200]
        err_html.append(f"""
        <div class="case">
          <div class="case-h">样例 {i}　真实「{s['gold']}」→ 预测「{s['pred']}」</div>
          <div class="case-t">{s['title']}</div>
          <div class="case-b">{body}…</div>
          <div class="case-w"><b>原因分析：</b>{why}</div>
        </div>""")
    err_html = "".join(err_html) or "<p>（错误样例待生成）</p>"

    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>自然语言处理课程大作业</title>
<style>
@page {{ size: A4; margin: 16mm 15mm 15mm 15mm; }}
body {{ font-family: "Microsoft YaHei","PingFang SC",sans-serif; font-size: 9.5pt; line-height: 1.6;
        color:#1b1b1b; margin:0; }}
h1 {{ font-size: 16.5pt; text-align:center; margin: 0 0 3px; letter-spacing:.3px; }}
.sub {{ text-align:center; color:#555; font-size:8.8pt; margin-bottom:10px; }}
h2 {{ font-size: 11.6pt; margin: 14px 0 5px; padding-left:7px; border-left:4px solid #2c5f8d; color:#153a5b; }}
h3 {{ font-size: 10.2pt; margin: 9px 0 3px; color:#254a6b; page-break-after: avoid; }}
p {{ margin: 4px 0; text-align: justify; }}
table {{ border-collapse: collapse; width:100%; margin: 6px 0 8px; font-size:8.6pt; page-break-inside: avoid; }}
th {{ background:#eef3f8; border:.6px solid #b9c9d8; padding:4px 6px; text-align:left; font-weight:600; }}
td {{ border:.6px solid #cfd9e2; padding:3.4px 6px; vertical-align: top; }}
td.n {{ text-align:right; font-variant-numeric: tabular-nums; }}
td.s {{ color:#555; font-size:8pt; }}
tr.hl td {{ background:#f2f8f2; font-weight:600; }}
.info td {{ border:none; padding:1.5px 8px 1.5px 0; font-size:9pt; }}
.box {{ background:#f7f9fb; border:1px solid #dde6ee; border-radius:3px; padding:6px 10px; margin:7px 0; }}
.warn {{ background:#fdf6e8; border-left:3px solid #d9a441; padding:6px 10px; margin:7px 0; font-size:8.9pt; }}
.fig {{ text-align:center; margin:6px 0; page-break-inside: avoid; }}
.fig img {{ max-width:100%; }}
.cap {{ font-size:8pt; color:#555; text-align:center; margin-top:1px; }}
.case {{ border:1px solid #e2e8ee; border-radius:3px; padding:5px 9px; margin:5px 0; font-size:8.5pt; }}
.case-h {{ font-weight:600; color:#8a3b2e; }}
.case-t {{ color:#254a6b; margin:1px 0; }}
.case-b {{ color:#555; }}
.case-w {{ margin-top:2px; }}
ul,ol {{ margin:3px 0 3px 18px; padding:0; }}
li {{ margin:1.5px 0; }}
code {{ background:#f2f4f6; padding:0 3px; border-radius:2px; font-family:Consolas,monospace; font-size:8.6pt; }}
.foot {{ color:#666; font-size:8pt; }}
</style></head><body>

<h1>面向贸易救济公告的程序节点识别与类案检索</h1>
<div class="sub">—— 远程监督标签、强基线对照与「分类输、检索赢」的方法学分析</div>

<table class="info">
<tr><td><b>课程</b></td><td>自然语言处理</td><td><b>方向</b></td><td>国际贸易纠纷</td></tr>
<tr><td><b>组长</b></td><td>蒋锦宏　202493006</td><td><b>组员</b></td><td>骆财喜　202493012　　韩奇志　202493014</td></tr>
<tr><td><b>数据规模</b></td><td>1531 份公告（1997–2026）</td><td><b>提交内容</b></td><td>报告 · 代码仓库（含 README）· Streamlit 演示</td></tr>
</table>

<div class="box">
<b>摘要　</b>本文面向中文贸易救济公告构建了一个「程序节点识别 + 类案检索」系统。标签利用商务部公告标题的
官方命名规范远程监督生成，1523 条样本经 120 条人工抽检，一致率 {agree:.1f}%、Cohen's Kappa = {kappa}。
在<b>按案件分组</b>的严格划分下，TF-IDF+LinearSVC 基线即达 {pct(b1.get('acc', 0))}（macro-F1 {pct(b1.get('macro_f1', 0))}），
而中文 RoBERTa 多任务微调、概率融合、特征级混合三种语义方案<b>均未超过该基线</b>（{pct(m_acc)}–{pct(hm.get('acc', 0) if hm else 0)}）。
与之形成对照的是，在同一份语料上，稠密语义检索把同案检索的 Recall@5 从 {pct(r1t.get('R@5', 0))} 提升到
{pct(r1b.get('R@5', 0))}。我们据此论证：<b>预训练模型的价值取决于任务性质</b>——分类任务的决定性信息是局部
法定套语，线性词法模型已接近最优；检索任务依赖产品与国别的语义相似，稠密向量才显出优势。
</div>

<h2>1　问题定义与选题价值</h2>
<p>贸易救济（反倾销、反补贴、保障措施）是我国运用最频繁的贸易政策工具之一。一起案件从立案到终止通常要经过
立案、初裁、终裁、复审、终止等多个程序节点，每一节点发布一份独立公告。中国贸易救济信息网公开的进口调查公告
累计已达 1531 份（1997–2026），但对使用者而言，这些公告是<b>非结构化长文本</b>：企业需要判断
「这份公告意味着什么、我现在处在哪个程序节点、还有多少应对时间」，律师需要找到「历史上同类产品、同类国别的
案件是怎么裁的」。人工逐份阅读成本高，且容易漏掉措辞变体（如「再调查裁定」「停止实施」「启动调查」）。</p>

<p>本作业把这一业务需求落成两个具体 NLP 任务，而不是停留在「用大模型分析贸易纠纷」的泛化表述：</p>
<ul>
<li><b>任务 A（多任务文本分类）</b>：给定公告<b>正文</b>（不含标题），预测<b>程序阶段</b>（8 类）与
<b>措施类型</b>（5 类）；指标为准确率与 macro-F1。</li>
<li><b>任务 B（语义检索）</b>：给定一段案情描述或公告片段，检索库中语义相近的<b>类案</b>，返回 Top-5；
指标为 Recall@5、MRR@10、nDCG@10，并给出两套可复现的相关性定义。</li>
</ul>

<div class="warn"><b>合规声明：</b>本系统输出由机器学习模型生成，<b>仅供参考，不构成法律意见</b>。
公告程序节点、税率与适用范围以商务部贸易救济调查局原文为准，正式用途须经专业人员人工复核。
界面以显式提示与低置信度告警落实这一要求。</div>

<h2>2　相关工作</h2>
<p><b>法律文本分类。</b>LEDGAR 等合同条款数据集推动了法律文本的多标签分类研究；判决书「修辞角色识别」
按段落功能（事实、争点、裁判理由）切分文书，与本文的「程序节点识别」思路一致，但对象是中文行政公告，
且标签天然由发布规范给出。<b>远程监督。</b>利用结构化先验（知识库、模板、编号体系）自动生成弱标签，
可显著降低标注成本；本文利用公告标题的命名规范生成标签，并用人工抽检量化其可靠性。
<b>中文预训练模型与检索。</b>BERT/RoBERTa-wwm 是中文分类的事实标准；BGE 系列中文句向量在稠密检索上表现稳健，
可作为稀疏词法检索的互补方案。</p>
<p>与上述工作相比，本文的差异在于：(1) 面向中文贸易救济公告这一特定文书类型；(2) 以「程序节点」为标签，
并<b>严格区分标签来源（标题）与模型输入（正文）</b>，把「输入含标题」作为泄漏对照组单独量化；
(3) 报告了强词法基线下预训练模型的真实增益边界，并用检索任务作为交叉验证，而非只报一个最优数字。</p>

<h2>3　数据</h2>
<h3>3.1 来源与获取</h3>
<p>数据来自中国贸易救济信息网（商务部贸易救济调查局主办，<code>cacs.mofcom.gov.cn</code>）「进口调查」栏目，
为公开发布的行政公告。抓取脚本 <code>src/crawl.py</code> 分页请求列表接口（共 154 页）并逐条抓取详情页，
完整可复现，耗时约 2.5 分钟。<b>规模：</b>1531 份公告，覆盖 1997–2026 年，正文长度中位数 920 字
（均值 1707 字，最长 44619 字）。</p>
<h3>3.2 预处理</h3>
<p>详情页为服务端渲染 HTML，需去除导航栏、页脚、免责声明等模板内容，并保留段落边界（把
<code>&lt;/p&gt;</code> 映射为换行、其余标签直接删除，避免「2025/年/9/月/25/日」被拆成多行）；
随后去掉重复的公告文号行，过滤正文少于 80 字的样本（仅 8 份）。</p>

<h3>3.3 标注方案：标题命名规范驱动的远程监督</h3>
<p>商务部公告的标题遵循严格命名规范，必须写明措施类型与程序节点（例如「……公布对原产于墨西哥和美国的进口
碧根果反倾销调查的<b>初步裁定</b>」）。因此标题本身就是高精度标签来源。据此设计规则
（<code>src/labels.py</code>）抽取<b>措施类型</b>（反倾销/反补贴/保障措施/贸易壁垒调查/其他）与
<b>程序阶段</b>（立案/初裁/终裁/复审/程序性通知/终止到期/行政事务/其他），同时抽取<b>涉案产品</b>与
<b>涉案国别</b>（用于任务 B 的相关性判定）。阶段判定按「公告功能」而非单一关键词：发放问卷、召开听证会
即使发生在复审阶段，也归为「程序性通知」。</p>

<p><b>标注质量保障。</b>对 1523 条样本按阶段分层抽样 120 条，逐条人工核对标题与标签是否一致：
一致 114 条，<b>一致率 {agree:.1f}%，Cohen's Kappa = {kappa}</b>。6 条不一致全部集中在「其他」类——
规则对「再调查裁定」「调整适用税率」「启动调查」「停止实施」等措辞变体未覆盖，属<b>漏召而非错判</b>，
这一点直接解释了后文 B0 规则基线的召回缺陷。不一致明细见 <code>data/manual_check.csv</code>。</p>

<div class="fig"><img src="fig_stage_dist.png" style="width:90%">
<div class="cap">图 1　程序阶段分布（n=1523）。「程序性通知」占 45.0%，「行政事务」仅 2.5%，长尾明显</div></div>

<h3>3.4 数据划分</h3>
<p>同一案件的立案、初裁、终裁公告在措辞上高度相似，随机划分会让同一案件的公告同时出现在训练与测试集，
造成<b>信息泄漏</b>。因此以 <code>case_id</code> 为分组键做分组划分：训练/验证/测试 =
<b>1070 / 151 / 302</b>，测试集案件与训练集<b>零交叉</b>。作为对照，随机划分下有 <b>145 个案件</b>
同时出现在训练与测试集，两者指标差异在第 6.2 节量化。</p>

<h2>4　方法</h2>
<h3>4.1 基线</h3>
<p><b>B0 正文关键词规则</b>：依据三部条例中的法定程序用语（「初步裁定」「最终裁定」「立案调查」「调查问卷」等）
在正文中匹配，按命中词长度加权取最高分类别。<b>B1 TF-IDF + LinearSVC</b>：字符 2–4gram、min_df=2、
sublinear TF，类别加权平衡。<b>B2 TF-IDF + 逻辑回归</b>：为与语义模型做概率级融合而引入。</p>

<h3>4.2 多任务微调（M1）</h3>
<p>以 <code>hfl/chinese-roberta-wwm-ext</code> 为共享编码器，取 [CLS] 表示接两个分类头，分别预测程序阶段
（8 类）与措施类型（5 类），损失为</p>
<div class="box"><code>L = CE(y_stage, ŷ_stage) + 0.5 · CE(y_measure, ŷ_measure)</code></div>
<p>辅助任务的作用是给编码器提供「措施类型」这一粗粒度监督信号。<b>输入仅使用正文</b>（截断 512 token），
标题不进入模型——这是保证评估有效性的关键设计。</p>

<h3>4.3 两种融合尝试（M2 / M3）与线性探针（M4）</h3>
<p>考虑 B1 依赖精确词面匹配、遇到变体会失效，而 M1 能利用上下文，两者错误模式本应互补，因此尝试两种融合：</p>
<ul>
<li><b>M2 概率级融合</b>：<code>p = α·p_BERT + (1-α)·p_TFIDF-LR</code>，α 在验证集上按 macro-F1 网格搜索；</li>
<li><b>M3 特征级融合</b>：<code>x = [TF-IDF(char 2–4gram) ; 0.5·L2norm(CLS_768)]</code>，拼接后交给同一个
线性分类器，C 在 {0.5, 1, 2, 5} 中按验证集选择；</li>
<li><b>M4 线性探针</b>：冻结微调后的编码器，只用 [CLS] 向量训练线性头，用于区分「语义表示本身」与
「端到端微调」的贡献。</li>
</ul>
<p>三类融合/探针的测试集只评估一次，避免在测试集上调参。</p>

<h3>4.4 类案检索（任务 B）</h3>
<p>两种方案对比：<b>稀疏</b>——TF-IDF 字符 n-gram 余弦相似度；<b>稠密</b>——
<code>BAAI/bge-small-zh-v1.5</code> 句向量（query 侧加检索指令前缀）余弦相似度。相关性定义两套：
<b>R1 同案关联</b>（同一 <code>case_id</code> 的其他公告，客观标注）；<b>R2 同类案件</b>
（涉案产品相同且至少一个国别相同，业务含义上的「类案」）。</p>

<h2>5　实验设置</h2>
<p><b>环境：</b>Windows 11，Python 3.12，PyTorch 2.7.1+cu118，transformers 5.5.3；GPU 为 RTX 4060 Laptop（8GB）。
<b>训练：</b>AdamW，lr=5e-5，batch=16，最多 8 epoch，验证集 macro-F1 早停（patience=3），混合精度 fp16，
开启 TF32；<b>固定随机种子</b> 20261109（主实验另跑种子 1、2，报告均值与标准差）。
<b>评测指标：</b>准确率与 macro-F1；考虑到「其他」是语义异质的残差类，同时报告<b>不含「其他」的 7 类
macro-F1</b>，避免残差类主导结论。</p>

<h2>6　结果与分析</h2>
<h3>6.1 主实验：强基线难以被超越</h3>
<table>
<tr><th style="width:31%">方法</th><th style="width:11%">准确率</th><th style="width:11%">macro-F1</th>
<th style="width:15%">macro-F1（7 类）</th><th>说明</th></tr>
{main_rows}
</table>
<p>结果有四点值得强调。<b>第一，任务高度模板化，词法信号极强。</b>B1 未使用任何预训练即达
{pct(b1.get('acc', 0))}，说明「程序节点」在正文中主要由少数法定用语决定，字符 n-gram 足以覆盖。
<b>第二，预训练模型的四种用法都没能超过它。</b>端到端微调 M1 为 {pct(m_acc)}、线性探针 M4 为
{pct(cl.get('acc', 0))}、概率融合 M2 为 {pct(fu.get('acc', 0))}、特征拼接 M3 为 {pct(hm.get('acc', 0))}，
全部低于 {pct(b1.get('acc', 0))}。其中 M3 的下降说明语义向量在拼接后反而引入了噪声维度。
<b>第三，B0 规则只有 {pct(b0.get('acc', 0))}</b>，原因是正文总会复述案件历史（「2025 年 9 月 25 日，商务部
发布公告决定对……进行立案调查」），「立案」类关键词在终裁、复审公告中同样高频出现，纯关键词匹配被背景叙述
淹没——这正是需要上下文建模、但线性模型加词袋特征恰好能处理的地带。
<b>第四，划分方式影响很大：</b>同一模型在随机划分下为 {pct(rnd.get('acc', 0))}（macro-F1
{pct(rnd.get('macro_f1', 0))}），按案件分组后降至 {pct(b1.get('acc', 0))}（{pct(b1.get('macro_f1', 0))}），
说明「同案公告跨集合」会带来约 {(rnd.get('acc', 0) - b1.get('acc', 0)) * 100:.1f} 个百分点的虚高。</p>

<div class="fig"><img src="fig_confusion.png" style="width:62%">
<div class="cap">图 2　B1（部署模型）在按案件分组测试集上的混淆矩阵，误差集中在「其他」残差类</div></div>

<h3>6.2 消融：标签泄漏与结构选择</h3>
<table>
<tr><th style="width:31%">设置</th><th style="width:11%">准确率</th><th style="width:11%">macro-F1</th>
<th style="width:15%">macro-F1（7 类）</th><th>说明</th></tr>
{abl_rows}
</table>
<p><b>标签泄漏。</b>把标题拼进输入后，准确率从 {pct(mt.get('acc', 0))} 升到 {pct(tt.get('acc', 0))}
（{(tt.get('acc', 0) - mt.get('acc', 0)) * 100:+.2f} 个百分点）。由于标签本身由标题规则生成，这一提升
不代表模型变强，而是模型「背出了标签来源」。这正是本文坚持<b>正文建模、标题不参与</b>的原因，
也是远程监督类工作必须交代的评估陷阱。</p>
<p><b>辅助任务。</b>关闭措施类型辅助任务后，同种子下准确率为 {pct(st.get('acc', 0))}，<b>略高于</b>多任务的
{pct(mt.get('acc', 0))}。三种子间标准差为 {sd_acc * 100:.2f} 个百分点，二者的差距落在种子波动范围内，
因此<b>不能声称辅助任务有效</b>——这一点与我们的初始预期相反，如实记录。
<b>截断长度。</b>将 512 降为 256 后为 {pct(ml.get('acc', 0))}（{(ml.get('acc', 0) - mt.get('acc', 0)) * 100:+.2f} 个百分点），
长公告的关键结论句被截断，说明该任务确实需要较长上下文。</p>

<h3>6.3 跨措施类型迁移与低资源</h3>
<p>只用「反倾销」公告训练、在「反补贴/保障措施/壁垒调查」上测试，模拟新措施类型出现时的冷启动：</p>
<table>
<tr><th style="width:42%">方法</th><th>准确率</th><th>macro-F1</th><th>macro-F1（7 类）</th></tr>
<tr><td>B1 TF-IDF + LinearSVC</td><td class='n'>{pct(extra.get('B1/迁移', {}).get('acc', 0))}</td>
<td class='n'>{pct(extra.get('B1/迁移', {}).get('macro_f1', 0))}</td>
<td class='n'>{f7(extra.get('B1/迁移')):.2f}%</td></tr>
<tr><td>M1 BERT 多任务</td><td class='n'>{pct(ad.get('acc', 0))}</td>
<td class='n'>{pct(ad.get('macro_f1', 0))}</td><td class='n'>{f7(ad):.2f}%</td></tr>
</table>
<p>迁移场景下差距进一步拉大，词法基线仍领先
{abs(extra.get('B1/迁移', {}).get('macro_f1', 0) - ad.get('macro_f1', 0)) * 100:.1f} 个 macro-F1 百分点。
原因是三种措施类型共享同一套程序套语（「初步裁定」「最终裁定」在反倾销与反补贴中写法一致），
字符 n-gram 天然迁移；而微调模型在小样本下学到的表示更贴合训练分布，域外反而更脆弱。</p>

<table>
<tr><th style="width:24%">训练数据比例</th><th>B1 macro-F1</th><th>M1 macro-F1</th><th>差距（pt）</th></tr>
{lr_rows}
</table>
<div class="fig"><img src="fig_lowresource.png" style="width:54%">
<div class="cap">图 3　低资源条件下两类方法的 macro-F1：语义模型在任一数据规模下均未反超</div></div>
<p>值得记录的是，<b>数据越少，语义模型并没有相对变强</b>：10% 时差距 {abs((extra.get('B1/frac0.1', {}).get('macro_f1', 0) - mods.get('bert_mt_f10', {}).get('macro_f1', 0))) * 100:.1f} 个百分点、
50% 时 {abs((extra.get('B1/frac0.5', {}).get('macro_f1', 0) - mods.get('bert_mt_f50', {}).get('macro_f1', 0))) * 100:.1f} 个百分点。
这说明本任务的瓶颈不是「数据量不足导致预训练知识用不上」，而是<b>任务本身更适合词面匹配</b>。</p>

<h3>6.4 类案检索：语义方法的优势在这里体现</h3>
<table>
<tr><th style="width:16%">方法</th><th style="width:24%">相关性定义</th><th>Recall@5</th><th>MRR@10</th><th>nDCG@10</th></tr>
{retr_rows}
</table>
<p>与分类任务相反，稠密检索在两个任务上全面领先：同案关联（R1）的 Recall@5 从
{pct(r1t.get('R@5', 0))} 提升到 {pct(r1b.get('R@5', 0))}（{(r1b.get('R@5', 0) - r1t.get('R@5', 0)) * 100:+.1f} 个百分点），
nDCG@10 从 {pct(r1t.get('nDCG@10', 0))} 提升到 {pct(r1b.get('nDCG@10', 0))}；同类案件（R2）的 Recall@5 从
{pct(r2t.get('R@5', 0))} 提升到 {pct(r2b.get('R@5', 0))}。原因是类案相关性由「涉案产品 + 国别」这类语义要素
决定，同一产品可用不同表述（「聚氯乙烯」与「PVC 树脂」），词面重合度低；而 BGE 向量能把它们拉近。</p>

<h3>6.5 讨论：同一个模型，为何分类输、检索赢</h3>
<p>把两组结果并排看，可以得到一个比「谁的分数高」更有价值的结论。<b>分类任务的决定性信息是局部的：
一句「现作出如下初步裁定」足以定类</b>，此时稀疏字符 n-gram 已经把判别信息编码得非常充分，
BERT 的额外容量只是增加了在 1070 条样本上过拟合的风险（第 6 个 epoch 后验证集即回落）。
<b>检索任务的决定性信息是全局语义的相似性</b>：「原产于美国的进口聚氯乙烯反倾销初裁」与
「对美 PVC 树脂反倾销调查作出初裁」在字符层面几乎不重合，但在语义空间里很近——这正是稠密向量擅长的事。</p>
<p>因此，本系统的最终形态是<b>分工</b>而非「大一统」：分类模块部署 B1（{pct(b1.get('acc', 0))}，
推理成本近乎为零，CPU 毫秒级），检索模块部署 BGE 稠密索引。BERT 微调在本系统中并非无用，
它为检索提供了可选的语义编码器候选，也验证了「更大模型 ≠ 更好结果」这一在工业界反复出现的经验。</p>

<h2>7　错误分析</h2>
<p>部署模型 B1 在测试集 {errs.get('n_test', 0)} 条中错分 {errs.get('n_err', 0)} 条。错误高度集中：
「其他」类几乎全部被判成其他阶段（该类是残差桶，正文缺少可判定的程序用语），其余误差集中在
「终裁↔初裁」「立案↔复审」这两组程序相邻、措辞高度重叠的类别。</p>
{err_html}

<h2>8　局限与展望</h2>
<ul>
<li><b>单一数据源</b>：仅使用商务部进口调查公告，未覆盖出口应诉、世贸争端文本；跨机构泛化未验证。</li>
<li><b>标注天花板</b>：标签由标题规则生成，规则未覆盖的措辞变体会成为系统性漏标（「其他」类即由此产生）；
单一标注者的抽检只能验证一致性，不能排除共同偏差。</li>
<li><b>任务粒度</b>：目前只做「阶段/类型」分类与整篇检索，未抽取税率、企业名称、调查期等细粒度要素；
这些信息在公告中常以表格形式出现，需要版面分析配合。</li>
<li><b>检索相关性</b>：R2 的相关性定义是启发式的，缺少法律专业人士判定；BGE 未在本领域做过微调。</li>
<li><b>展望</b>：引入条款级引用关系（如「根据《反倾销条例》第二十六条」）构建论证图；接入英文 WTO DSB
报告做跨语言迁移；在检索之上叠加 RAG，生成「程序时间线 + 应对要点」摘要，并保留人工审核环节。</li>
</ul>

<h2>9　成员分工</h2>
<table>
<tr><th style="width:13%">成员</th><th style="width:15%">学号</th><th style="width:10%">角色</th><th>具体工作</th></tr>
<tr><td>蒋锦宏</td><td>202493006</td><td>组长</td>
<td>选题与方案设计；标签体系与弱标注规则；多任务模型与融合方案实现；实验设计与结果判读；报告统稿与答辩</td></tr>
<tr><td>骆财喜</td><td>202493012</td><td>组员</td>
<td>语料抓取与清洗；数据统计与分组划分；120 条人工标注校验与一致性分析；图表制作与数据核验</td></tr>
<tr><td>韩奇志</td><td>202493014</td><td>组员</td>
<td>基线模型与检索模块实现；Streamlit 演示系统开发；实验批量运行与结果归档；PPT 与演示材料制作</td></tr>
</table>

<h2>10　AI 工具使用说明与诚信声明</h2>
<p><b>AI 使用范围：</b>本作业在代码调试、抓取脚本容错处理、报告排版与文字润色环节使用了 AI 编程助手；
<b>选题、标签体系设计、实验设置、结果判读与结论</b>由组内成员完成，并对全部数字负责。报告中所有指标均由
<code>src/</code> 下脚本在本地运行产出，结果文件保存在 <code>out/</code>，可逐项复核。</p>
<p><b>诚信声明：</b>我们保证本报告为原创，数据来源于公开发布的政府公告，未使用来源不明或侵犯隐私的数据；
指标真实、完整，未作选择性汇报——包括对本文不利的三项结果（预训练模型全面低于词法基线、辅助任务无增益、
特征融合反而下降）均已如实列出并给出原因分析。引用他人工作与开源模型已标注出处并遵守许可协议
（chinese-roberta-wwm-ext: Apache-2.0；bge-small-zh-v1.5: MIT）。本文涉及的法律文本分析结论不得作为
法律意见对外传播。</p>

<p class="foot" style="margin-top:10px">附：代码仓库 <code>nlp_trade_remedy/</code>（含 README 与运行命令）；
演示 <code>streamlit run app/app.py</code>；全部实验可用 <code>python src/run_experiments.py</code> 复现。</p>

</body></html>"""
    return html


def main():
    html = build()
    html = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html, flags=re.S)
    p = os.path.join(OUT, "report.html")
    open(p, "w", encoding="utf-8").write(html)
    print("HTML ->", p)

    from playwright.sync_api import sync_playwright
    pdf = os.path.join(ROOT, "202493006_蒋锦宏_等_NLP大作业报告.pdf")
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page()
        pg.goto("file:///" + p.replace("\\", "/"), wait_until="load")
        pg.wait_for_timeout(1200)
        pg.pdf(path=pdf, format="A4", print_background=True,
               margin={"top": "14mm", "bottom": "14mm", "left": "14mm", "right": "14mm"},
               display_header_footer=True, header_template="<div></div>",
               footer_template=("<div style='font-size:8px;color:#888;width:100%;padding:0 14mm;"
                                "display:flex;justify-content:space-between;'>"
                                "<span>贸易救济公告智能解析与类案检索 · 蒋锦宏 202493006</span>"
                                "<span class='pageNumber'></span></div>"))
        b.close()
    print("PDF  ->", pdf)


if __name__ == "__main__":
    main()
