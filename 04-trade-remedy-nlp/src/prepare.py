# -*- coding: utf-8 -*-
"""
数据划分。

关键设计: **按案件分组划分**。同一案件的立案/初裁/终裁公告措辞高度相似,
若随机划分, 模型可凭"同一案件的措辞记忆"得高分, 评估会虚高。
因此以 case_id 为分组键做 GroupShuffleSplit, 保证测试集案件完全未见过。
(报告中的随机划分对照用于量化这一泄漏)

输出: data/splits.json  {train:[id...], val:[...], test:[...], random_test:[...]}
"""
import json
import os
import random
import collections

import numpy as np
from sklearn.model_selection import GroupShuffleSplit, StratifiedShuffleSplit

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
SEED = 20261109


def load():
    rows = [json.loads(l) for l in open(os.path.join(DATA, "labeled.jsonl"), encoding="utf-8")]
    rows = [r for r in rows if len(r["body"]) >= 80]
    for r in rows:
        r["group"] = r["case_id"] or "nocase_" + str(r["id"])
    return rows


def main():
    rows = load()
    idx = np.arange(len(rows))
    groups = np.array([r["group"] for r in rows])
    y = np.array([r["stage"] for r in rows])

    gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED)
    tr_i, te_i = next(gss.split(idx, y, groups))
    gss2 = GroupShuffleSplit(n_splits=1, test_size=0.125, random_state=SEED + 1)
    tr2_i, va_i = next(gss2.split(tr_i, y[tr_i], groups[tr_i]))
    tr_i, va_i = tr_i[tr2_i], tr_i[va_i]

    # 对照: 不看案件的随机划分(同样测试集比例)
    sss = StratifiedShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED)
    r_tr, r_te = next(sss.split(idx, y))

    out = {
        "train": [rows[i]["id"] for i in tr_i],
        "val": [rows[i]["id"] for i in va_i],
        "test": [rows[i]["id"] for i in te_i],
        "random_train": [rows[i]["id"] for i in r_tr],
        "random_test": [rows[i]["id"] for i in r_te],
        "seed": SEED,
    }
    json.dump(out, open(os.path.join(DATA, "splits.json"), "w"), indent=1)

    def dist(ids):
        c = collections.Counter(r["stage"] for r in rows if r["id"] in set(ids))
        return dict(c.most_common())

    print(f"总样本 {len(rows)}  案件数 {len(set(groups))}")
    print(f"train {len(tr_i)}  val {len(va_i)}  test {len(te_i)}")
    print("按案件分组 - 测试集分布:", dist(out["test"]))
    print("随机划分   - 测试集分布:", dist(out["random_test"]))
    inter = set(groups[te_i]) & set(groups[tr_i])
    print("分组划分下 训练/测试 共有案件数:", len(inter), "(应为 0)")
    rinter = set(groups[r_te]) & set(groups[r_tr])
    print("随机划分下 训练/测试 共有案件数:", len(rinter))
    print("splits.json 已保存")


if __name__ == "__main__":
    main()
