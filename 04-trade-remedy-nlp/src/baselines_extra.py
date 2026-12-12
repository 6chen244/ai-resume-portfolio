# -*- coding: utf-8 -*-
"""
基线在"迁移"与"低资源"两个设置下的对照结果, 与 BERT 实验设置完全一致,
保证对比公平。
"""
import json
import os
import random
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
from baselines import rule_predict, tfidf_svm  # noqa: E402

SEED = 20261109


def main():
    rows, byid, sp = common.load_all()
    Xtr_all, ytr_all, mtr_all = common.select(byid, sp["train"], use_title=False)
    Xte, yte, mte = common.select(byid, sp["test"], use_title=False)
    res = {}

    # ---------------- 迁移: 仅用反倾销训练, 测非反倾销
    keep_tr = [i for i, m in enumerate(mtr_all) if m == "反倾销"]
    keep_te = [i for i, m in enumerate(mte) if m != "反倾销"]
    Xtr = [Xtr_all[i] for i in keep_tr]; ytr = ytr_all[keep_tr]
    Xt = [Xte[i] for i in keep_te]; yt = yte[keep_te]
    p0 = [rule_predict(t) for t in Xt]
    r, t = common.report(yt, p0, labels=common.STAGES, name="B0/迁移")
    print(t); res["B0/迁移"] = r
    p1 = tfidf_svm(Xtr, ytr, Xt)
    r, t = common.report(yt, p1, labels=common.STAGES, name="B1/迁移")
    print(t); res["B1/迁移"] = r
    res["迁移_说明"] = {"n_train": len(Xtr), "n_test": len(Xt)}

    # ---------------- 低资源: 逐步缩减训练集
    for frac in (0.1, 0.25, 0.5):
        rng = random.Random(SEED)
        idx = rng.sample(range(len(Xtr_all)), max(30, int(len(Xtr_all) * frac)))
        Xtr = [Xtr_all[i] for i in idx]; ytr = ytr_all[idx]
        p1 = tfidf_svm(Xtr, ytr, Xte)
        r, t = common.report(yte, p1, labels=common.STAGES, name=f"B1/低资源{int(frac*100)}%")
        print(t.splitlines()[0]); res[f"B1/frac{frac}"] = r
        res[f"B1/frac{frac}"]["n_train"] = len(Xtr)

    common.save_json(res, os.path.join(common.OUT, "metrics_baseline_extra.json"))
    print("已保存 -> out/metrics_baseline_extra.json")


if __name__ == "__main__":
    main()
