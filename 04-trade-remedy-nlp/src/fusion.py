# -*- coding: utf-8 -*-
"""
词法 + 语义融合（改进方案）。

动机: 公告文本高度模板化, 字符 n-gram 对法定程序用语非常敏感, 但遇到措辞变体
(再调查/启动调查/停止实施) 就失效; 预训练模型能利用上下文, 但小样本下易过拟合。
两者错误模式互补, 因此按验证集调权做概率级融合:

    p = α · p_BERT + (1 - α) · p_TFIDF

α 在验证集上按 macro-F1 网格搜索, 测试集只用最优 α 评估一次。
"""
import os
import sys
import json

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


def tfidf_logreg(Xtr, ytr, Xva, Xte):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    clf = make_pipeline(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2,
                        max_features=300000, sublinear_tf=True),
        LogisticRegression(C=5.0, max_iter=3000, class_weight="balanced",
                           random_state=20261109),
    )
    clf.fit(Xtr, ytr)
    classes = list(clf.classes_)
    pv, pt = clf.predict_proba(Xva), clf.predict_proba(Xte)
    # 补全缺失类别(某些类在训练集中可能未出现)
    full_v = np.zeros((len(pv), len(common.STAGES)))
    full_t = np.zeros((len(pt), len(common.STAGES)))
    for j, c in enumerate(classes):
        k = common.STAGES.index(c)
        full_v[:, k] = pv[:, j]
        full_t[:, k] = pt[:, j]
    return full_v, full_t


def main():
    rows, byid, sp = common.load_all()
    Xtr, ytr, _ = common.select(byid, sp["train"])
    Xva, yva, _ = common.select(byid, sp["val"])
    Xte, yte, _ = common.select(byid, sp["test"])

    npz = np.load(os.path.join(common.OUT, "probs_bert_mt.npz"))
    bv, bt = npz["val"], npz["test"]

    lv, lt = tfidf_logreg(Xtr, ytr, Xva, Xte)

    S = common.STAGES
    res = {}

    # 单模型
    for name, pv, pt in [("TF-IDF+LR", lv, lt), ("BERT", bv, bt)]:
        r, t = common.report(yva, [S[i] for i in pv.argmax(1)], labels=S, name=f"val/{name}")
        r2, t2 = common.report(yte, [S[i] for i in pt.argmax(1)], labels=S, name=name)
        print(t2)
        res[name] = r2

    # 验证集网格搜索 α
    best = (None, -1)
    for a in np.arange(0, 1.01, 0.05):
        pf = a * bv + (1 - a) * lv
        from sklearn.metrics import f1_score
        f = f1_score(yva, [S[i] for i in pf.argmax(1)], average="macro", zero_division=0)
        if f > best[1]:
            best = (float(a), float(f))
    alpha = best[0]
    print(f"\n验证集最优 α={alpha:.2f} (val macro-F1={best[1]:.4f})")

    pf = alpha * bt + (1 - alpha) * lt
    r, t = common.report(yte, [S[i] for i in pf.argmax(1)], labels=S, name=f"融合 α={alpha:.2f}")
    print(t)
    res["融合"] = r
    res["alpha"] = alpha
    common.save_json(res, os.path.join(common.OUT, "metrics_fusion.json"))

    # 与单一模型的逐类对比
    md = ["| 阶段 | TF-IDF+LR F1 | BERT F1 | 融合 F1 |", "|---|---|---|---|"]
    for k in S:
        md.append(f"| {k} | {res['TF-IDF+LR']['per_class'][k]['f1']*100:.2f} | "
                  f"{res['BERT']['per_class'][k]['f1']*100:.2f} | "
                  f"{res['融合']['per_class'][k]['f1']*100:.2f} |")
    txt = "\n".join(md)
    open(os.path.join(common.OUT, "fusion_detail.md"), "w", encoding="utf-8").write(txt)
    print(txt)


if __name__ == "__main__":
    main()
