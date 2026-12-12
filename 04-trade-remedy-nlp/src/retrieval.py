# -*- coding: utf-8 -*-
"""
类案检索模块。

两套相关性标准(都在代码里显式定义, 可复现):
  R1 同案关联:   同一 case_id 的另一份公告为相关  —— 客观标注, 用于定量评测
  R2 同类案件:   涉案产品相同 且 至少一个涉案国别相同 —— 业务意义上的"类案"

方法:
  TF-IDF 字符 n-gram + 余弦相似度   (基线, 稀疏词面匹配)
  BGE 中文句向量 + 余弦相似度        (改进, 稠密语义匹配)

指标: Recall@5, MRR@10, nDCG@10
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

BGE = "BAAI/bge-small-zh-v1.5"
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_OFFLINE", "1")


# ---------------------------------------------------------------- 指标
def recall_at_k(rank_lists, k):
    return float(np.mean([1.0 if any(r < k for r in rs) else 0.0 for rs in rank_lists]))


def mrr(rank_lists, k=10):
    out = []
    for rs in rank_lists:
        v = 0.0
        for r in rs:
            if r < k:
                v = 1.0 / (r + 1)
                break
        out.append(v)
    return float(np.mean(out))


def ndcg_at_k(rank_lists, n_rel, k=10):
    out = []
    for rs, n in zip(rank_lists, n_rel):
        dcg = sum(1.0 / np.log2(r + 2) for r in rs if r < k)
        idcg = sum(1.0 / np.log2(i + 2) for i in range(min(n, k)))
        out.append(dcg / idcg if idcg > 0 else 0.0)
    return float(np.mean(out))


# ---------------------------------------------------------------- 两种向量
def tfidf_matrix(texts):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.preprocessing import normalize
    v = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2,
                        max_features=300000, sublinear_tf=True)
    return normalize(v.fit_transform(texts))


def bge_matrix(texts, batch=32):
    import torch
    from transformers import AutoModel, AutoTokenizer
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(BGE)
    m = AutoModel.from_pretrained(BGE).to(dev).eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(texts), batch):
            enc = tok(texts[i:i + batch], padding=True, truncation=True,
                      max_length=512, return_tensors="pt").to(dev)
            h = m(**enc).last_hidden_state[:, 0]
            out.append(torch.nn.functional.normalize(h, dim=-1).cpu().numpy())
    return np.vstack(out)


# ---------------------------------------------------------------- 评测
def evaluate(mat, queries, corpus_ids, rel_fn, name):
    """mat: (N,D) 已归一化; queries: [(qi, rel_ids_set)]"""
    import scipy.sparse as spm
    S = mat @ mat.T
    sparse = spm.issparse(S)
    ranks, nrels = [], []
    for qi, rel in queries:
        sims = np.asarray(S[qi].todense()).ravel() if sparse else np.array(S[qi], copy=True)
        sims[qi] = -1e9                       # 排除自身
        order = np.argsort(-sims)[:50]
        got = [corpus_ids[j] for j in order]
        pos = [i for i, cid in enumerate(got) if cid in rel]
        ranks.append(pos)
        nrels.append(len(rel))
    return {"name": name, "n_query": len(queries),
            "R@5": round(recall_at_k(ranks, 5), 4),
            "MRR@10": round(mrr(ranks, 10), 4),
            "nDCG@10": round(ndcg_at_k(ranks, nrels, 10), 4)}


def main():
    rows, byid, sp = common.load_all()
    ids = [r["id"] for r in rows]
    texts = [common.clean_body(r["body"], 800) for r in rows]
    pos = {i: k for k, i in enumerate(ids)}
    print(f"索引规模: {len(ids)} 份公告")

    test_ids = [i for i in sp["test"] if i in pos]

    # ---- R1 同案关联: 该案在库中的其他公告
    case2ids = {}
    for r in rows:
        if r["case_id"]:
            case2ids.setdefault(r["case_id"], []).append(r["id"])
    q1 = []
    for i in test_ids:
        cid = byid[i]["case_id"]
        if cid and len(case2ids.get(cid, [])) > 1:
            rel = set(case2ids[cid]) - {i}
            q1.append((pos[i], rel))
    print(f"R1 同案关联 查询数: {len(q1)}")

    # ---- R2 同类案件: 产品相同且至少一个国别相同
    def rel_r2(rec):
        p, cs = rec["product"], set(rec["countries"])
        if not p or not cs:
            return set()
        out = set()
        for r in rows:
            if r["id"] == rec["id"]:
                continue
            if r["product"] == p and cs & set(r["countries"]):
                out.add(r["id"])
        return out

    q2 = []
    for i in test_ids:
        rel = rel_r2(byid[i])
        if rel:
            q2.append((pos[i], rel))
    print(f"R2 同类案件 查询数: {len(q2)}")

    results = {}
    mats = {"TF-IDF": tfidf_matrix(texts), "BGE": bge_matrix(texts)}
    np.save(os.path.join(common.OUT, "bge_emb.npy"), mats["BGE"])
    for mname, mat in mats.items():
        for task, qs in [("R1同案关联", q1), ("R2同类案件", q2)]:
            r = evaluate(mat, qs, ids, None, f"{mname}/{task}")
            print(f"  {r}")
            results[f"{mname}/{task}"] = r

    common.save_json(results, os.path.join(common.OUT, "metrics_retrieval.json"))
    print("指标已保存 -> out/metrics_retrieval.json")


if __name__ == "__main__":
    main()
