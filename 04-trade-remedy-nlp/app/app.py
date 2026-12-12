# -*- coding: utf-8 -*-
"""
贸易救济公告智能解析与类案检索 —— 交互演示

启动: streamlit run app/app.py
依赖 out/model/ (微调后的分类模型)、out/bge_emb.npy (语料向量)、data/labeled.jsonl
"""
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
OUT, DATA = ROOT / "out", ROOT / "data"
sys.path.insert(0, str(ROOT / "src"))

st.set_page_config(page_title="贸易救济公告智能解析", page_icon="⚖️", layout="wide")

DISCLAIMER = ("本系统输出由机器学习模型生成，**仅供参考，不构成法律意见**。"
              "公告程序节点、税率与适用范围请以商务部贸易救济调查局原文为准，"
              "正式用途须经专业人员进行人工复核。")


# ------------------------------------------------------------------ 资源加载
@st.cache_data(show_spinner=False)
def load_corpus():
    rows = [json.loads(l) for l in open(DATA / "labeled.jsonl", encoding="utf-8")]
    rows = [r for r in rows if len(r["body"]) >= 80]
    return rows


@st.cache_resource(show_spinner="正在加载模型…")
def load_model():
    import torch
    from transformers import AutoTokenizer
    from train_bert import MultiTask     # 复用训练时的网络结构

    ckpt = torch.load(OUT / "model" / "model.pt", map_location="cpu", weights_only=False)
    net = MultiTask(str(OUT / "model"), len(ckpt["stages"]), len(ckpt["measures"]), pretrained=False)
    net.load_state_dict(ckpt["state"])
    net.eval()
    tok = AutoTokenizer.from_pretrained(str(OUT / "model"))
    return net, tok, ckpt


@st.cache_resource(show_spinner="正在加载语料向量…")
def load_vectors():
    from transformers import AutoModel, AutoTokenizer
    import torch
    emb = np.load(OUT / "bge_emb.npy")
    tok = AutoTokenizer.from_pretrained("BAAI/bge-small-zh-v1.5")
    mdl = AutoModel.from_pretrained("BAAI/bge-small-zh-v1.5").eval()
    return emb, tok, mdl


# ------------------------------------------------------------------ 推理
def predict(text: str):
    import torch
    net, tok, ckpt = load_model()
    enc = tok([text], truncation=True, max_length=ckpt["max_len"],
              return_tensors="pt")
    with torch.no_grad():
        l1, l2 = net(**enc)
        p1 = torch.softmax(l1, -1)[0].numpy()
        p2 = torch.softmax(l2, -1)[0].numpy()
    s = sorted(zip(ckpt["stages"], p1), key=lambda x: -x[1])
    m = sorted(zip(ckpt["measures"], p2), key=lambda x: -x[1])
    return s, m


def embed(text: str):
    import torch
    emb, tok, mdl = load_vectors()
    enc = tok(["为这个句子生成表示以用于检索相关文章：" + text],
              truncation=True, max_length=512, return_tensors="pt")
    with torch.no_grad():
        v = mdl(**enc).last_hidden_state[:, 0]
    v = torch.nn.functional.normalize(v, dim=-1)[0].numpy()
    return v


def search(text: str, topk=5):
    rows = load_corpus()
    emb = np.load(OUT / "bge_emb.npy")
    q = embed(text)
    sims = emb @ q
    order = np.argsort(-sims)[:topk]
    return [(rows[i], float(sims[i])) for i in order]


# ------------------------------------------------------------------ 界面
st.title("⚖️ 贸易救济公告智能解析与类案检索")
st.caption("中国贸易救济信息网 · 进口调查公告 1531 份（1997–2026）｜ 模型：chinese-roberta-wwm-ext 多任务微调 + BGE 语义检索")

rows = load_corpus()
tab1, tab2, tab3 = st.tabs(["📄 公告解析", "🔍 类案检索", "📊 语料概览"])

# ---------------- Tab1 解析
with tab1:
    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown("**输入公告正文**（可直接粘贴，或从右侧选一条真实公告）")
        default = rows[0]["body"][:600]
        text = st.text_area("公告正文", value=default, height=260, label_visibility="collapsed")
        go = st.button("开始解析", type="primary")
    with c2:
        st.markdown("**示例公告**")
        picks = st.multiselect("选择样例会覆盖左侧输入框", options=range(len(rows)),
                               format_func=lambda i: f'{rows[i]["date"]} {rows[i]["title"][:34]}',
                               max_selections=1)
        if picks:
            text = rows[picks[0]]["body"]
            st.info(f'已选：{rows[picks[0]]["title"][:60]}')

    if go and text.strip():
        stages, measures = predict(text)
        k1, k2 = st.columns(2)
        with k1:
            st.metric("程序阶段", stages[0][0], f"{stages[0][1]*100:.1f}% 置信度")
            st.bar_chart(pd.DataFrame(stages[:5], columns=["阶段", "概率"]).set_index("阶段"), height=190)
        with k2:
            st.metric("措施类型", measures[0][0], f"{measures[0][1]*100:.1f}% 置信度")
            st.bar_chart(pd.DataFrame(measures[:4], columns=["措施", "概率"]).set_index("措施"), height=190)

        if stages[0][1] < 0.6:
            st.warning("模型置信度低于 0.6，建议人工复核后再采信。")
        else:
            st.success("模型置信度较高，仍建议核对原文程序节点。")

        with st.expander("查看模型给出的完整概率分布"):
            st.dataframe(pd.DataFrame({
                "程序阶段": [s for s, _ in stages],
                "概率": [round(p, 4) for _, p in stages],
            }), use_container_width=True, hide_index=True)
        st.caption(DISCLAIMER)

# ---------------- Tab2 检索
with tab2:
    st.markdown("**以案找案**：输入案情描述或公告片段，检索语义相近的历史案件公告")
    q = st.text_area("查询文本", value="原产于美国的进口聚氯乙烯反倾销调查初步裁定，"
                                        "认定存在倾销并对国内产业造成实质损害", height=110)
    topk = st.slider("返回条数", 3, 10, 5)
    if st.button("检索", type="primary"):
        with st.spinner("检索中…"):
            hits = search(q, topk)
        for r, s in hits:
            with st.container(border=True):
                a, b = st.columns([4, 1])
                with a:
                    st.markdown(f"**{r['title'][:80]}**")
                    st.caption(f"{r['date']}｜{r['measure']}｜{r['stage']}｜"
                               f"产品：{r['product'] or '—'}｜国别：{'/'.join(r['countries']) or '—'}")
                with b:
                    st.metric("相似度", f"{s:.3f}")
        st.caption(DISCLAIMER)

# ---------------- Tab3 概览
with tab3:
    df = pd.DataFrame([{"年份": r["date"][:4], "阶段": r["stage"], "措施": r["measure"]} for r in rows])
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**按年份的公告数量**")
        st.bar_chart(df.groupby("年份").size())
    with c2:
        st.markdown("**程序阶段分布**")
        st.bar_chart(df.groupby("阶段").size().sort_values(ascending=False))
    st.markdown("**措施类型分布**")
    st.dataframe(df.groupby("措施").size().sort_values(ascending=False).rename("公告数"),
                 use_container_width=True)

st.divider()
st.caption("⚠️ " + DISCLAIMER.replace("**", ""))
