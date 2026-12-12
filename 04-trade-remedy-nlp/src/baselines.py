# -*- coding: utf-8 -*-
"""
两个基线:
  B0  正文关键词规则  —— 只用正文中的法定程序用语, 不读标题
  B1  TF-IDF 字符 n-gram + 线性 SVM —— 传统机器学习, 不使用预训练语言模型

两者都在"按案件分组"的测试集上评估, 另报随机划分结果以量化泄漏。
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

# ---------------------------------------------------------------- B0 规则
# 依据《反倾销条例》《反补贴条例》《保障措施条例》中的程序用语
CUES = {
    "程序性通知": ["调查问卷", "问卷", "听证会", "听证", "信息披露", "披露", "应诉登记", "登记",
                   "实地核查", "核查", "征求意见"],
    "终止到期": ["终止", "到期", "停止征收", "不再征收", "撤销"],
    "行政事务": ["更名", "名称变更", "继承"],
    "复审": ["期终复审", "期中复审", "日落复审", "复审", "复核"],
    "终裁": ["最终裁定", "终裁"],
    "初裁": ["初步裁定", "初裁", "临时反倾销", "临时反补贴", "临时保障措施"],
    "立案": ["立案调查", "立案", "发起调查", "决定对"],
}
PRIORITY = ["立案", "初裁", "终裁", "复审", "程序性通知", "终止到期", "行政事务"]


def rule_predict(text: str) -> str:
    best, best_score = "其他", 0.0
    for label in PRIORITY:
        score = sum(len(c) for c in CUES[label] if c in text)
        if score > best_score:
            best, best_score = label, score
    return best


# ---------------------------------------------------------------- B1 TF-IDF + SVM
def tfidf_svm(Xtr, ytr, Xte):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.svm import LinearSVC
    from sklearn.pipeline import make_pipeline
    clf = make_pipeline(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2,
                        max_features=300000, sublinear_tf=True),
        LinearSVC(C=1.0, class_weight="balanced", random_state=20261109, max_iter=5000),
    )
    clf.fit(Xtr, ytr)
    return clf.predict(Xte)


def main():
    rows, byid, sp = common.load_all()
    results = {}

    for split_name, tr_key, te_key in [("group", "train", "test"), ("random", "random_train", "random_test")]:
        Xtr, ytr, _ = common.select(byid, sp[tr_key], use_title=False)
        Xte, yte, _ = common.select(byid, sp[te_key], use_title=False)

        pred0 = [rule_predict(t) for t in Xte]
        r0, t0 = common.report(yte, pred0, labels=common.STAGES, name=f"B0 正文规则/{split_name}")
        print(t0)

        pred1 = tfidf_svm(Xtr, ytr, Xte)
        r1, t1 = common.report(yte, pred1, labels=common.STAGES, name=f"B1 TF-IDF+SVM/{split_name}")
        print(t1)
        if split_name == "group":     # 部署模型 = B1, 导出其预测供错误分析
            common.save_json([{"id": i, "gold": g, "pred": p_, "text": t,
                               "title": byid[i]["title"], "body": byid[i]["body"]}
                              for i, g, p_, t in zip(sp["test"], yte, pred1, Xte)],
                             os.path.join(common.OUT, "preds_b1.json"))

        results[f"B0/{split_name}"] = r0
        results[f"B1/{split_name}"] = r1

    common.save_json(results, os.path.join(common.OUT, "metrics_baseline.json"))
    print("指标已保存 -> out/metrics_baseline.json")


if __name__ == "__main__":
    main()
