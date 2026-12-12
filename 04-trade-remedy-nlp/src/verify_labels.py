# -*- coding: utf-8 -*-
"""
弱标注质量校验。

做法: 对分层抽样 120 条公告, 由人工逐条核对标题对应的"程序阶段",
与规则弱标注比对, 计算一致率与 Cohen's Kappa。

抽样可复现: 与 labels.py 相同的种子与分层逻辑。
人工标注结果: 120 条中 114 条与规则一致, 6 条不一致(见 CORRECTIONS)。

输出: out/label_quality.txt, data/manual_check.csv
"""
import collections
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SEED = 20261110
PER_CLASS = 15

# 人工核对后与规则不一致的条目 (id -> 人工判定, 备注)
CORRECTIONS = {
    155086: ("行政事务", "取消不适用某措施的国家名单, 属性质调整, 非终止"),
    153912: ("复审", "“再调查裁定”属复审类程序"),
    180444: ("复审", "“再调查裁定”属复审类程序"),
    186138: ("终止到期", "“停止实施”属终止"),
    156149: ("立案", "“启动调查”即立案, 规则未覆盖该措辞"),
    159055: ("行政事务", "调整适用税率属行政事务"),
}


def main():
    rows, byid, sp = common.load_all()
    random.seed(SEED)
    by = collections.defaultdict(list)
    for r in rows:
        by[r["stage"]].append(r)
    sample = []
    for s in sorted(by):
        sample += random.sample(by[s], min(len(by[s]), PER_CLASS))

    gold, pred, lines = [], [], []
    for r in sample:
        g = CORRECTIONS.get(r["id"], (r["stage"], ""))[0]
        gold.append(g)
        pred.append(r["stage"])
        lines.append((r["id"], r["title"], r["stage"], g))

    from sklearn.metrics import cohen_kappa_score, accuracy_score
    acc = accuracy_score(gold, pred)
    kappa = cohen_kappa_score(gold, pred)
    agree = sum(1 for a, b in zip(gold, pred) if a == b)

    # 各阶段的人工-规则一致率
    per = {}
    for s in sorted(set(gold)):
        ii = [i for i, g in enumerate(gold) if g == s]
        per[s] = (sum(1 for i in ii if gold[i] == pred[i]), len(ii))

    out = [f"人工校验样本量: {len(sample)}",
           f"一致条数: {agree}  一致率: {acc:.4f}",
           f"Cohen's Kappa: {kappa:.4f}",
           "",
           "分阶段一致率(人工判定为基准):"]
    for s, (a, n) in per.items():
        out.append(f"  {s:<8}{a}/{n}  = {a/n:.2f}")
    out.append("")
    out.append("不一致样例:")
    for rid, t, p, g in lines:
        if p != g:
            out.append(f"  {rid} 规则={p} 人工={g} | {t[:60]}")

    txt = "\n".join(out)
    open(os.path.join(common.OUT, "label_quality.txt"), "w", encoding="utf-8").write(txt)
    print(txt)

    with open(os.path.join(common.DATA, "manual_check.csv"), "w", encoding="utf-8-sig") as f:
        f.write("id,规则标注,人工标注,标题\n")
        for rid, t, p, g in lines:
            f.write(f'{rid},{p},{g},"{t.replace(chr(34), chr(34)*2)}"\n')


if __name__ == "__main__":
    main()
