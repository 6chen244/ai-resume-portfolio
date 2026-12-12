# -*- coding: utf-8 -*-
"""
主模型: 中文 RoBERTa (hfl/chinese-roberta-wwm-ext) 微调, 支持:
  --multitask   双头多任务(程序阶段 + 措施类型)
  --use-title   把标题拼进输入(用于泄漏对照, 默认关闭)
  --max-len     截断长度
  --train-scope all|antidumping   迁移实验: 只用反倾销训练
  --frac        低资源实验: 只用一部分训练集

输入为公告正文(默认不含标题), 与标签来源(标题)严格分离, 避免标签泄漏。
"""
import argparse
import json
import math
import os
import random
import sys
import time

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

MODEL = "hfl/chinese-roberta-wwm-ext"
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


def set_seed(s):
    random.seed(s); np.random.seed(s); torch.manual_seed(s); torch.cuda.manual_seed_all(s)


class DS(Dataset):
    def __init__(self, texts, y1, y2, tok, max_len):
        self.enc = tok(texts, truncation=True, max_length=max_len, padding=False)
        self.y1, self.y2 = y1, y2

    def __len__(self):
        return len(self.y1)

    def __getitem__(self, i):
        return {"input_ids": self.enc["input_ids"][i],
                "attention_mask": self.enc["attention_mask"][i],
                "token_type_ids": self.enc["token_type_ids"][i],
                "y1": self.y1[i], "y2": self.y2[i]}


def collate(batch, pad_id):
    n = max(len(b["input_ids"]) for b in batch)
    out = {"input_ids": torch.full((len(batch), n), pad_id, dtype=torch.long),
           "attention_mask": torch.zeros((len(batch), n), dtype=torch.long),
           "token_type_ids": torch.zeros((len(batch), n), dtype=torch.long)}
    for i, b in enumerate(batch):
        L = len(b["input_ids"])
        out["input_ids"][i, :L] = torch.tensor(b["input_ids"])
        out["attention_mask"][i, :L] = torch.tensor(b["attention_mask"])
        out["token_type_ids"][i, :L] = torch.tensor(b["token_type_ids"])
    out["y1"] = torch.tensor([b["y1"] for b in batch])
    out["y2"] = torch.tensor([b["y2"] for b in batch])
    return out


class MultiTask(nn.Module):
    def __init__(self, base, n1, n2, pretrained=True):
        super().__init__()
        from transformers import AutoConfig, AutoModel
        if pretrained:
            self.encoder = AutoModel.from_pretrained(base)
        else:
            # 只读 config.json 构建骨架, 再灌入已保存的 state_dict
            self.encoder = AutoModel.from_config(AutoConfig.from_pretrained(base))
        h = self.encoder.config.hidden_size
        self.drop = nn.Dropout(0.1)
        self.head1 = nn.Linear(h, n1)
        self.head2 = nn.Linear(h, n2)

    def forward(self, input_ids, attention_mask, token_type_ids):
        o = self.encoder(input_ids=input_ids, attention_mask=attention_mask,
                         token_type_ids=token_type_ids)
        cls = self.drop(o.last_hidden_state[:, 0])
        return self.head1(cls), self.head2(cls)


def run_epoch(model, loader, dev, opt=None, alpha=0.5):
    train = opt is not None
    model.train(train)
    ce = nn.CrossEntropyLoss()
    scaler = torch.amp.GradScaler("cuda", enabled=(dev == "cuda"))
    tot, n, p1, p2 = 0.0, 0, [], []
    for b in loader:
        ids = b["input_ids"].to(dev, non_blocking=True)
        am = b["attention_mask"].to(dev, non_blocking=True)
        tt = b["token_type_ids"].to(dev, non_blocking=True)
        y1 = b["y1"].to(dev); y2 = b["y2"].to(dev)
        with torch.set_grad_enabled(train):
            with torch.autocast("cuda", dtype=torch.float16, enabled=(dev == "cuda" and train)):
                l1, l2 = model(ids, am, tt)
                loss = ce(l1, y1) + alpha * ce(l2, y2)
            if train:
                opt.zero_grad(set_to_none=True)
                scaler.scale(loss).backward()
                scaler.unscale_(opt)
                nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(opt)
                scaler.update()
        tot += loss.item() * len(y1); n += len(y1)
        p1 += l1.argmax(-1).tolist(); p2 += l2.argmax(-1).tolist()
    return tot / max(n, 1), p1, p2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="bert")
    ap.add_argument("--multitask", action="store_true")
    ap.add_argument("--use-title", action="store_true")
    ap.add_argument("--max-len", type=int, default=512)
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--bs", type=int, default=16)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--seed", type=int, default=20261109)
    ap.add_argument("--train-scope", default="all", choices=["all", "antidumping"])
    ap.add_argument("--frac", type=float, default=1.0)
    ap.add_argument("--patience", type=int, default=3)
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--save-preds", action="store_true")
    ap.add_argument("--save-probs", action="store_true")
    args = ap.parse_args()

    set_seed(args.seed)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    if dev == "cuda":
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
        torch.backends.cudnn.benchmark = True
    rows, byid, sp = common.load_all()

    tr_ids = list(sp["train"])
    if args.train_scope == "antidumping":
        tr_ids = [i for i in tr_ids if byid[i]["measure"] == "反倾销"]
    if args.frac < 1.0:
        rng = random.Random(args.seed)
        tr_ids = rng.sample(tr_ids, max(30, int(len(tr_ids) * args.frac)))

    Xtr, ytr, mtr = common.select(byid, tr_ids, args.use_title)
    Xva, yva, mva = common.select(byid, sp["val"], args.use_title)
    Xte, yte, mte = common.select(byid, sp["test"], args.use_title)

    # 迁移实验: 测试集只保留非反倾销或指定子集
    if args.train_scope == "antidumping":
        keep = [k for k, i in enumerate(sp["test"]) if byid[i]["measure"] != "反倾销"]
        Xte = [Xte[k] for k in keep]; yte = yte[keep]; mte = mte[keep]
        keepv = [k for k, i in enumerate(sp["val"]) if byid[i]["measure"] != "反倾销"]
        Xva = [Xva[k] for k in keepv]; yva = yva[keepv]; mva = mva[keepv]

    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(MODEL)
    S2I = {s: i for i, s in enumerate(common.STAGES)}
    M2I = {s: i for i, s in enumerate(common.MEASURES)}
    ds = lambda X, Y, M: DS(X, [S2I[y] for y in Y], [M2I[m] for m in M], tok, args.max_len)
    dl = lambda d, sh: DataLoader(d, batch_size=args.bs, shuffle=sh,
                                  collate_fn=lambda b: collate(b, tok.pad_token_id))

    dl_tr, dl_va, dl_te = dl(ds(Xtr, ytr, mtr), True), dl(ds(Xva, yva, mva), False), dl(ds(Xte, yte, mte), False)

    model = MultiTask(MODEL, len(common.STAGES), len(common.MEASURES)).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    steps = len(dl_tr) * args.epochs
    sch = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / max(1, int(0.1 * steps))) *
        max(0.0, 1 - s / max(1, steps)))

    alpha = 0.5 if args.multitask else 0.0     # 单任务时关闭辅助损失
    best, best_state, bad = -1, None, 0
    t0 = time.time()
    for ep in range(1, args.epochs + 1):
        ltr, _, _ = run_epoch(model, dl_tr, dev, opt, alpha=alpha)
        _, pv, _ = run_epoch(model, dl_va, dev)
        from sklearn.metrics import f1_score
        mf1 = f1_score(yva, [common.STAGES[p] for p in pv], average="macro", zero_division=0)
        print(f"  ep{ep} loss={ltr:.4f} val_macroF1={mf1:.4f} ({time.time()-t0:.0f}s)", flush=True)
        if mf1 > best:
            best, bad = mf1, 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= args.patience:
                break
        sch.step()

    if best_state:
        model.load_state_dict(best_state)

    def probs_of(loader):
        model.eval()
        out = []
        with torch.no_grad():
            for b in loader:
                l1, _ = model(b["input_ids"].to(dev), b["attention_mask"].to(dev),
                              b["token_type_ids"].to(dev))
                out.append(torch.softmax(l1.float(), -1).cpu().numpy())
        return np.vstack(out)

    if args.save_probs:
        np.savez(os.path.join(common.OUT, f"probs_{args.tag}.npz"),
                 val=probs_of(dl_va), test=probs_of(dl_te),
                 val_y=np.array([S2I[y] for y in yva]), test_y=np.array([S2I[y] for y in yte]),
                 val_ids=np.array(sp["val"] if args.train_scope == "all" else []),
                 test_ids=np.array([byid[i]["id"] for i in sp["test"]][:len(yte)]))
        print(f"概率已保存 -> out/probs_{args.tag}.npz")

    _, pt, _ = run_epoch(model, dl_te, dev)
    pred = [common.STAGES[p] for p in pt]
    res, txt = common.report(yte, pred, labels=common.STAGES, name=args.tag)
    print(txt)
    res.update({"tag": args.tag, "seed": args.seed, "multitask": args.multitask,
                "use_title": args.use_title, "max_len": args.max_len,
                "train_scope": args.train_scope, "frac": args.frac,
                "n_train": len(tr_ids), "n_test": len(yte), "val_macro_f1": round(best, 4),
                "train_sec": round(time.time() - t0, 1)})
    common.save_json(res, os.path.join(common.OUT, f"m_{args.tag}.json"))

    if args.save_preds:
        common.save_json([{"id": i, "gold": g, "pred": p, "text": t, "title": byid[i]["title"],
                           "body": byid[i]["body"]}
                          for i, g, p, t in zip(sp["test"], yte, pred, Xte)],
                         os.path.join(common.OUT, f"preds_{args.tag}.json"))
    if args.save:
        os.makedirs(os.path.join(common.OUT, "model"), exist_ok=True)
        torch.save({"state": model.state_dict(), "stages": common.STAGES,
                    "measures": common.MEASURES, "max_len": args.max_len,
                    "multitask": args.multitask, "use_title": args.use_title},
                   os.path.join(common.OUT, "model", "model.pt"))
        model.encoder.config.save_pretrained(os.path.join(common.OUT, "model"))
        tok.save_pretrained(os.path.join(common.OUT, "model"))
        print("模型已保存 -> out/model")


if __name__ == "__main__":
    main()
