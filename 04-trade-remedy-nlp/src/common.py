# -*- coding: utf-8 -*-
"""公共工具: 数据加载、文本构造、指标计算。"""
import json
import os
import re

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
OUT = os.path.join(HERE, "..", "out")

STAGES = ["立案", "初裁", "终裁", "复审", "程序性通知", "终止到期", "行政事务", "其他"]
MEASURES = ["反倾销", "反补贴", "保障措施", "贸易壁垒调查", "其他"]


def load_all():
    rows = [json.loads(l) for l in open(os.path.join(DATA, "labeled.jsonl"), encoding="utf-8")]
    rows = [r for r in rows if len(r["body"]) >= 80]
    sp = json.load(open(os.path.join(DATA, "splits.json")))
    byid = {r["id"]: r for r in rows}
    return rows, byid, sp


def clean_body(text: str, max_chars=1200) -> str:
    t = re.sub(r"\s+", " ", text or "")
    t = re.sub(r"【(发布单位|发布文号|发文日期)】", " ", t)
    return t.strip()[:max_chars]


def build_text(r, use_title=False, max_chars=1200):
    body = clean_body(r["body"], max_chars)
    if use_title:
        return r["title"] + " " + body
    return body


def select(byid, ids, use_title=False, max_chars=1200):
    X = [build_text(byid[i], use_title, max_chars) for i in ids]
    y = [byid[i]["stage"] for i in ids]
    m = [byid[i]["measure"] for i in ids]
    return X, np.array(y), np.array(m)


def report(y_true, y_pred, labels=None, name="model"):
    """返回指标字典 + 可读文本"""
    from sklearn.metrics import (accuracy_score, f1_score, precision_recall_fscore_support,
                                 confusion_matrix, classification_report)
    labels = labels or sorted(set(y_true) | set(y_pred))
    acc = accuracy_score(y_true, y_pred)
    mf1 = f1_score(y_true, y_pred, average="macro", zero_division=0)
    wf1 = f1_score(y_true, y_pred, average="weighted", zero_division=0)
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels, zero_division=0)
    per = {l: {"p": round(float(pp), 4), "r": round(float(rr), 4), "f1": round(float(ff), 4), "n": int(nn)}
           for l, pp, rr, ff, nn in zip(labels, p, r, f, s)}
    cm = confusion_matrix(y_true, y_pred, labels=labels).tolist()
    txt = (f"[{name}] acc={acc:.4f}  macro-F1={mf1:.4f}  weighted-F1={wf1:.4f}\n"
           + classification_report(y_true, y_pred, labels=labels, digits=4, zero_division=0))
    return {"name": name, "acc": round(float(acc), 4), "macro_f1": round(float(mf1), 4),
            "weighted_f1": round(float(wf1), 4), "per_class": per,
            "labels": labels, "confusion": cm}, txt


def save_json(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
