# -*- coding: utf-8 -*-
"""
实验总驱动: 依次跑主实验与全部对照/消融实验, 结果写入 out/m_<tag>.json。

用法: python src/run_experiments.py [--only main|ablation|all]
"""
import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

CTX = ["--multitask"]           # 主模型: 多任务(阶段 + 措施类型)

EXPS = [
    # tag,            参数,                                                    说明
    ("bert_mt",       CTX + ["--epochs", "8", "--save", "--save-preds", "--save-probs"],       "主实验: 多任务 BERT, 仅正文"),
    ("bert_mt_s1",    CTX + ["--epochs", "8", "--seed", "1"],                   "主实验 随机种子1"),
    ("bert_mt_s2",    CTX + ["--epochs", "8", "--seed", "2"],                   "主实验 随机种子2"),
    ("bert_st",       ["--epochs", "8"],                                        "消融: 单任务(仅阶段)"),
    ("bert_mt_title", CTX + ["--epochs", "8", "--use-title"],                   "消融: 输入含标题(泄漏检验)"),
    ("bert_mt_256",   CTX + ["--epochs", "8", "--max-len", "256"],              "消融: 截断 256"),
    ("bert_mt_ad",    CTX + ["--epochs", "8", "--train-scope", "antidumping"],  "迁移: 仅反倾销训练, 测其他措施"),
    ("bert_mt_f10",   CTX + ["--epochs", "8", "--frac", "0.1"],                 "低资源: 10% 训练数据"),
    ("bert_mt_f25",   CTX + ["--epochs", "8", "--frac", "0.25"],                "低资源: 25% 训练数据"),
    ("bert_mt_f50",   CTX + ["--epochs", "8", "--frac", "0.5"],                 "低资源: 50% 训练数据"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="all")
    args = ap.parse_args()

    for tag, extra, desc in EXPS:
        out = os.path.join(HERE, "..", "out", f"m_{tag}.json")
        if args.only == "main" and tag not in ("bert_mt", "bert_mt_s1", "bert_mt_s2"):
            continue
        if os.path.exists(out):
            print(f"[skip] {tag} 已存在", flush=True)
            continue
        print(f"\n=== {tag}: {desc} ===", flush=True)
        t = time.time()
        r = subprocess.run([PY, os.path.join(HERE, "train_bert.py"), "--tag", tag] + extra,
                           capture_output=True, text=True, encoding="utf-8", errors="ignore")
        for line in (r.stdout or "").splitlines():
            if any(k in line for k in ("ep", "acc=", "保存")):
                print("   " + line, flush=True)
        if r.returncode != 0:
            print("   [FAILED]", (r.stderr or "")[-600:], flush=True)
        print(f"   用时 {time.time()-t:.0f}s", flush=True)


if __name__ == "__main__":
    main()
