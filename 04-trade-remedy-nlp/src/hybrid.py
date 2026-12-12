# -*- coding: utf-8 -*-
"""
特征级混合模型（最终方案）。

把两类互补特征拼在一起喂给同一个线性分类器:
  稀疏词法特征  TF-IDF(char 2-4gram)        —— 抓住"初步裁定/最终裁定/立案调查"等法定用语
  稠密语义特征  微调后 BERT 的 [CLS] 向量    —— 抓住措辞变体与上下文

对照三组: 仅词法 / 仅语义(线性探针) / 二者拼接。
正则化强度 C 在验证集上选取, 测试集只评估一次。
"""
import os
import sys

import numpy as np
import scipy.sparse as spm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_OFFLINE", "1")


def encode(model_path, texts, max_len=512, batch=16):
    import torch
    from transformers import AutoTokenizer
    from train_bert import MultiTask
    ckpt = torch.load(os.path.join(model_path, "model.pt"), map_location="cpu", weights_only=False)
    net = MultiTask(model_path, len(ckpt["stages"]), len(ckpt["measures"]), pretrained=False)
    net.load_state_dict(ckpt["state"])
    net.eval()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    net.to(dev)
    tok = AutoTokenizer.from_pretrained(model_path)
    out = []
    with torch.no_grad():
        for i in range(0, len(texts), batch):
            enc = tok(texts[i:i + batch], padding=True, truncation=True,
                      max_length=max_len, return_tensors="pt").to(dev)
            o = net.encoder(**enc)
            out.append(o.last_hidden_state[:, 0].float().cpu().numpy())
    return np.vstack(out)


def main():
    import pickle
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.preprocessing import normalize
    from sklearn.svm import LinearSVC
    from sklearn.metrics import f1_score

    rows, byid, sp = common.load_all()
    Xtr, ytr, _ = common.select(byid, sp["train"])
    Xva, yva, _ = common.select(byid, sp["val"])
    Xte, yte, _ = common.select(byid, sp["test"])
    S = common.STAGES

    # ---- 词法
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2,
                          max_features=300000, sublinear_tf=True)
    Ttr, Tva, Tte = vec.fit_transform(Xtr), vec.transform(Xva), vec.transform(Xte)

    # ---- 语义 (微调后的 [CLS])
    mp = os.path.join(common.OUT, "model")
    Ctr = encode(mp, Xtr)
    Cva = encode(mp, Xva)
    Cte = encode(mp, Xte)
    np.savez(os.path.join(common.OUT, "cls_feats.npz"), train=Ctr, val=Cva, test=Cte)
    Cn = lambda A: normalize(A)          # L2 归一化, 与 TF-IDF 尺度对齐

    results = {}
    for name, A, B, C in [("仅词法 TF-IDF", Ttr, Tva, Tte),
                          ("仅语义 CLS", spm.csr_matrix(Cn(Ctr)), spm.csr_matrix(Cn(Cva)), spm.csr_matrix(Cn(Cte))),
                          ("词法+语义 拼接", spm.hstack([Ttr, spm.csr_matrix(Cn(Ctr) * 0.5)]),
                           spm.hstack([Tva, spm.csr_matrix(Cn(Cva) * 0.5)]),
                           spm.hstack([Tte, spm.csr_matrix(Cn(Cte) * 0.5)]))]:
        best = (-1, None)
        for Cval in (0.5, 1.0, 2.0, 5.0):
            clf = LinearSVC(C=Cval, class_weight="balanced", random_state=20261109, max_iter=5000)
            clf.fit(A, ytr)
            f = f1_score(yva, clf.predict(B), average="macro", zero_division=0)
            if f > best[0]:
                best = (f, Cval, clf)
        _, Cv, clf = best
        pred = clf.predict(C)
        r, t = common.report(yte, pred, labels=S, name=f"{name} (C={Cv})")
        print(t.splitlines()[0])
        r["C"] = Cv
        results[name] = r

    common.save_json(results, os.path.join(common.OUT, "metrics_hybrid.json"))
    with open(os.path.join(common.OUT, "hybrid_tfidf.pkl"), "wb") as f:
        pickle.dump(vec, f)
    print("已保存 -> out/metrics_hybrid.json")


if __name__ == "__main__":
    main()
