# -*- coding: utf-8 -*-
"""
汇总全部实验结果: 对比表、混淆矩阵、数据分布、低资源曲线, 并抽取典型错误样例。

输出:
  out/summary.md              结果汇总(可直接粘进报告)
  out/results_table.csv       主对比表
  out/fig_stage_dist.png      程序阶段分布
  out/fig_year_dist.png       年份分布
  out/fig_confusion.png       主模型混淆矩阵
  out/fig_lowresource.png     低资源曲线
  out/fig_transfer.png        迁移实验对比
  out/errors.json             错误样例
"""
import collections
import glob
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
OUT = common.OUT


def load_json(p, default=None):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def main():
    base = load_json(os.path.join(OUT, "metrics_baseline.json"), {})
    extra = load_json(os.path.join(OUT, "metrics_baseline_extra.json"), {})
    retr = load_json(os.path.join(OUT, "metrics_retrieval.json"), {})
    models = {}
    for p in glob.glob(os.path.join(OUT, "m_*.json")):
        d = json.load(open(p, encoding="utf-8"))
        models[d["tag"]] = d

    def seeds(tags):
        v = [models[t] for t in tags if t in models]
        if not v:
            return None
        acc = [x["acc"] for x in v]
        mf1 = [x["macro_f1"] for x in v]
        return (float(np.mean(acc)), float(np.std(acc)), float(np.mean(mf1)), float(np.std(mf1)))

    main_seeds = seeds(["bert_mt", "bert_mt_s1", "bert_mt_s2"])
    hyb = load_json(os.path.join(OUT, "metrics_hybrid.json"), {})
    fus = load_json(os.path.join(OUT, "metrics_fusion.json"), {})
    rows = []          # (名称, acc, macro, 备注, 指标字典)
    if "B0/group" in base:
        rows.append(("B0 正文关键词规则", base["B0/group"]["acc"], base["B0/group"]["macro_f1"], "—", base["B0/group"]))
    if "B1/group" in base:
        rows.append(("B1 TF-IDF + LinearSVC", base["B1/group"]["acc"], base["B1/group"]["macro_f1"], "基线", base["B1/group"]))
    if "TF-IDF+LR" in fus:
        rows.append(("B2 TF-IDF + 逻辑回归", fus["TF-IDF+LR"]["acc"], fus["TF-IDF+LR"]["macro_f1"], "基线", fus["TF-IDF+LR"]))
    if main_seeds:
        rows.append(("M1 BERT 多任务微调", main_seeds[0], main_seeds[2], f"3 种子 ±{main_seeds[1]:.4f}",
                     models.get("bert_mt")))
    if "bert_st" in models:
        rows.append(("  − 单任务（仅阶段）", models["bert_st"]["acc"], models["bert_st"]["macro_f1"], "", models["bert_st"]))
    if "bert_mt_title" in models:
        rows.append(("  + 输入含标题（泄漏）", models["bert_mt_title"]["acc"], models["bert_mt_title"]["macro_f1"], "", models["bert_mt_title"]))
    if "bert_mt_256" in models:
        rows.append(("  − 截断 256", models["bert_mt_256"]["acc"], models["bert_mt_256"]["macro_f1"], "", models["bert_mt_256"]))
    if "融合" in fus:
        rows.append(("M2 概率融合（BERT+LR）", fus["融合"]["acc"], fus["融合"]["macro_f1"],
                     f"α={fus['alpha']:.2f}", fus["融合"]))
    for k in ("仅语义 CLS", "词法+语义 拼接"):
        if k in hyb:
            rows.append((f"M3 {k}（本文）" if k.startswith("词法") else f"  {k}", hyb[k]["acc"], hyb[k]["macro_f1"],
                         f"C={hyb[k].get('C','')}", hyb[k]))
    if "bert_mt_ad" in models:
        rows.append(("  迁移：仅反倾销训练", models["bert_mt_ad"]["acc"], models["bert_mt_ad"]["macro_f1"], "", models["bert_mt_ad"]))
    if "B1/迁移" in extra:
        rows.append(("    （同设置基线）", extra["B1/迁移"]["acc"], extra["B1/迁移"]["macro_f1"], "", extra["B1/迁移"]))

    def f7(metrics):
        if not metrics:
            return float("nan")
        vals = [v["f1"] for k, v in metrics["per_class"].items() if k != "其他"]
        return 100 * float(np.mean(vals))

    md = ["| 方法 | 准确率 | macro-F1 | macro-F1(不含“其他”) | 说明 |", "|---|---|---|---|---|"]
    for name, a, f, note, mt in rows:
        md.append(f"| {name} | {a*100:.2f}% | {f*100:.2f}% | {f7(mt):.2f}% | {note} |")

    # 低资源
    lr_rows = []
    for frac, tag in [("10%", "bert_mt_f10"), ("25%", "bert_mt_f25"), ("50%", "bert_mt_f50")]:
        b = extra.get(f"B1/frac{float(frac.strip('%'))/100}")
        m = models.get(tag)
        lr_rows.append((frac, b["macro_f1"] if b else None,
                        m["macro_f1"] if m else None))
    md.append("")
    md.append("| 训练数据比例 | B1 macro-F1 | BERT macro-F1 |")
    md.append("|---|---|---|")
    for frac, b, m in lr_rows + [("100%", base.get("B1/group", {}).get("macro_f1"),
                                 main_seeds[2] if main_seeds else None)]:
        md.append(f"| {frac} | {b*100:.2f}% | {m*100:.2f}% |" if b and m else f"| {frac} | - | - |")

    if retr:
        md.append("")
        md.append("| 检索方法 | 任务 | Recall@5 | MRR@10 | nDCG@10 |")
        md.append("|---|---|---|---|---|")
        for k, v in retr.items():
            md.append(f"| {v['name'].split('/')[0]} | {v['name'].split('/')[1]} | "
                      f"{v['R@5']*100:.2f}% | {v['MRR@10']*100:.2f}% | {v['nDCG@10']*100:.2f}% |")

    txt = "\n".join(md)
    open(os.path.join(OUT, "summary.md"), "w", encoding="utf-8").write(txt)
    print(txt)

    # ------------------------------------------------ 图: 数据分布
    rows_all, byid, sp = common.load_all()
    c = collections.Counter(r["stage"] for r in rows_all)
    order = [s for s in common.STAGES if s in c]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.bar(order, [c[s] for s in order], color="#3b6fb6")
    for i, s in enumerate(order):
        ax.text(i, c[s] + 8, str(c[s]), ha="center", fontsize=9)
    ax.set_ylabel("公告数")
    ax.set_title("程序阶段分布（n=1523）")
    ax.spines[["top", "right"]].set_visible(False)
    plt.tight_layout(); plt.savefig(os.path.join(OUT, "fig_stage_dist.png"), dpi=180); plt.close()

    yr = collections.Counter(r["date"][:4] for r in rows_all)
    years = sorted(yr)
    fig, ax = plt.subplots(figsize=(9, 3.2))
    ax.bar(years, [yr[y] for y in years], color="#5a8f7b")
    ax.set_xticks(years[::3]); ax.tick_params(axis="x", rotation=45, labelsize=8)
    ax.set_ylabel("公告数"); ax.set_title("公告年份分布（1997–2026）")
    ax.spines[["top", "right"]].set_visible(False)
    plt.tight_layout(); plt.savefig(os.path.join(OUT, "fig_year_dist.png"), dpi=180); plt.close()

    # ------------------------------------------------ 图: 混淆矩阵
    m = base.get("B1/group")
    if m:
        cm = np.array(m["confusion"], dtype=float)
        labs = m["labels"]
        cmn = cm / np.clip(cm.sum(1, keepdims=True), 1, None)
        fig, ax = plt.subplots(figsize=(6.6, 5.6))
        im = ax.imshow(cmn, cmap="Blues", vmin=0, vmax=1)
        ax.set_xticks(range(len(labs))); ax.set_yticks(range(len(labs)))
        ax.set_xticklabels(labs, rotation=45, ha="right", fontsize=9)
        ax.set_yticklabels(labs, fontsize=9)
        for i in range(len(labs)):
            for j in range(len(labs)):
                if cm[i, j]:
                    ax.text(j, i, int(cm[i, j]), ha="center", va="center", fontsize=8,
                            color="white" if cmn[i, j] > 0.55 else "#333")
        ax.set_xlabel("预测"); ax.set_ylabel("真实")
        ax.set_title(f"混淆矩阵（B1 TF-IDF+SVM，acc={m['acc']*100:.2f}%）")
        plt.colorbar(im, fraction=0.046)
        plt.tight_layout(); plt.savefig(os.path.join(OUT, "fig_confusion.png"), dpi=180); plt.close()

    # ------------------------------------------------ 图: 低资源曲线
    if lr_rows and any(x[1] and x[2] for x in lr_rows):
        xs = [10, 25, 50, 100]
        b = [extra[f"B1/frac{f}"] ["macro_f1"] * 100 for f in (0.1, 0.25, 0.5)] + [base["B1/group"]["macro_f1"] * 100]
        mm = [models[t]["macro_f1"] * 100 if t in models else np.nan
              for t in ("bert_mt_f10", "bert_mt_f25", "bert_mt_f50", "bert_mt")] 
        fig, ax = plt.subplots(figsize=(6, 3.8))
        ax.plot(xs, b, "o-", label="B1 TF-IDF+SVM", color="#888")
        ax.plot(xs, mm, "s-", label="BERT 多任务", color="#c0392b")
        ax.set_xlabel("训练数据比例 (%)"); ax.set_ylabel("macro-F1 (%)")
        ax.set_title("低资源条件下的性能对比")
        ax.grid(alpha=0.3); ax.legend(); ax.spines[["top", "right"]].set_visible(False)
        plt.tight_layout(); plt.savefig(os.path.join(OUT, "fig_lowresource.png"), dpi=180); plt.close()

    # ------------------------------------------------ 图: 迁移
    if "B1/迁移" in extra and "bert_mt_ad" in models:
        fig, ax = plt.subplots(figsize=(4.6, 3.6))
        vals = [extra["B1/迁移"]["macro_f1"] * 100, models["bert_mt_ad"]["macro_f1"] * 100]
        ax.bar(["TF-IDF+SVM", "BERT"], vals, color=["#888", "#c0392b"], width=0.55)
        for i, v in enumerate(vals):
            ax.text(i, v + 1, f"{v:.2f}", ha="center", fontsize=10)
        ax.set_ylim(0, 100); ax.set_ylabel("macro-F1 (%)")
        ax.set_title("跨措施类型迁移（仅反倾销训练）")
        ax.spines[["top", "right"]].set_visible(False)
        plt.tight_layout(); plt.savefig(os.path.join(OUT, "fig_transfer.png"), dpi=180); plt.close()

    # ------------------------------------------------ 错误样例
    preds = load_json(os.path.join(OUT, "preds_b1.json"), []) or load_json(os.path.join(OUT, "preds_bert_mt.json"), [])
    errs = [p for p in preds if p["gold"] != p["pred"]]
    buckets = collections.Counter((p["gold"], p["pred"]) for p in errs)
    out = {"n_test": len(preds), "n_err": len(errs),
           "pairs": [{"gold": g, "pred": p, "n": n} for (g, p), n in buckets.most_common()],
           "samples": []}
    seen = collections.Counter()
    for e in errs:
        key = (e["gold"], e["pred"])
        if seen[key] >= 2:
            continue
        seen[key] += 1
        out["samples"].append({"id": e["id"], "gold": e["gold"], "pred": e["pred"],
                               "title": e["title"], "body": e["body"][:400]})
    common.save_json(out, os.path.join(OUT, "errors.json"))
    print(f"\n测试集 {len(preds)} 条, 错分 {len(errs)} 条")
    for p in out["pairs"][:6]:
        print(f"  {p['gold']} -> {p['pred']}: {p['n']}")


if __name__ == "__main__":
    main()
