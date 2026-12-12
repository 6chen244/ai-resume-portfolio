# -*- coding: utf-8 -*-
"""
弱标注(远程监督)标签构建。

依据: 商务部贸易救济调查局公告的**官方命名规范**。公告标题必须写明
措施类型与所处程序节点, 因此标题本身就是高精度的标签来源。

三级标签:
  measure  措施类型: 反倾销 / 反补贴 / 保障措施 / 贸易壁垒调查 / 其他
  stage    程序阶段: 立案 / 初裁 / 终裁 / 复审 / 程序性通知 / 终止到期 / 行政事务 / 其他
  product / country  涉案产品 / 涉案国别(用于类案检索的相关性判定)

输出: data/labeled.jsonl, out/label_stats.txt, out/verify_sample.csv
"""
import json
import os
import re
import collections
import random

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
OUT = os.path.join(HERE, "..", "out")

# ---------------------------------------------------------------- 措施类型
MEASURE_PATTERNS = [
    ("反倾销", r"反倾销|倾销"),
    ("反补贴", r"反补贴|补贴"),
    ("保障措施", r"保障措施|保障措施条例"),
    ("贸易壁垒调查", r"壁垒调查|贸易投资壁垒|贸易壁垒"),
]

# ---------------------------------------------------------------- 程序阶段
# 判定按公告"功能"而非仅关键词: 发问卷/开听证会属于事务性通知, 即使它发生在复审阶段
STAGE_RULES = [
    ("程序性通知", r"问卷|听证|实地核查|核查|信息披露|披露|征求意见|登记|延期|延长|期限.{0,4}延"
                  r"|意见陈述会|座谈会|抽样|澄清|进一步明确|调查组|提示信息|通知"),
    ("终止到期", r"终止|撤销|到期|无措施|结案|不再征收|停止征收|中止征收|暂停征收"),
    ("行政事务", r"更名|名称变更|继承|变更.{0,6}(名称|税率)|主体|转让|合并"),
    ("复审", r"复审|复核|日落|期终|期中|新出口商"),
    ("终裁", r"最终裁定|终裁|终局裁定|最终结论"),
    ("初裁", r"初步裁定|初裁|临时反倾销|临时反补贴|临时保障措施|临时措施"),
    ("立案", r"立案|发起调查|发起.{0,6}调查|进行.{0,8}调查|决定对.{0,40}调查"),
]

# ---------------------------------------------------------------- 涉案国别
COUNTRY_RE = [
    re.compile(r"原产于([^，。；]{1,40}?)的(?:进口|相关)"),
    re.compile(r"对(?:原产于)?([^，。；]{1,40}?)的进口"),
    re.compile(r"来自([^，。；]{1,40}?)的(?:进口|相关)"),
    re.compile(r"自([^，。；]{1,20}?)进口"),
    re.compile(r"涉及([^，。；]{1,30}?)(?:的进口|进口)"),
]
COUNTRY_SPLIT = re.compile(r"[、,，和及与]")
COUNTRY_STOP = {"进口", "相关", "涉华", "中国", ""}

# ---------------------------------------------------------------- 涉案产品
PRODUCT_RES = [
    re.compile(r"进口([^，。；]{2,40}?)(?:反倾销|反补贴|保障措施|进行|发起|实施|措施|案|的)"),
    re.compile(r"对([^，。；]{2,30}?)(?:反倾销|反补贴|保障措施)案"),
    re.compile(r"关于([^，。；]{2,30}?)(?:反倾销|反补贴|保障措施)"),
]
PRODUCT_CLEAN = re.compile(r"^(相关|上述|该|涉案)")


def _first(patterns, text, fn):
    for p in patterns:
        m = p.search(text)
        if m:
            v = fn(m)
            if v:
                return v
    return ""


def get_measure(title: str) -> str:
    for name, pat in MEASURE_PATTERNS:
        if re.search(pat, title):
            return name
    return "其他"


def get_stage(title: str) -> str:
    for name, pat in STAGE_RULES:
        if re.search(pat, title):
            return name
    return "其他"


def get_countries(title: str) -> list:
    seg = _first(COUNTRY_RE, title, lambda m: m.group(1))
    if not seg:
        return []
    out = []
    for c in COUNTRY_SPLIT.split(seg):
        c = re.sub(r"(等|地区|成员国|成员)$", "", c.strip())
        if c and c not in COUNTRY_STOP and len(c) <= 12:
            out.append(c)
    return out


def get_product(title: str) -> str:
    p = _first(PRODUCT_RES, title, lambda m: m.group(1))
    p = PRODUCT_CLEAN.sub("", p).strip("的 ")
    p = re.sub(r"(等|相关)$", "", p)
    return p if 2 <= len(p) <= 40 else ""


def label_one(rec: dict) -> dict:
    t = rec["title"]
    rec = dict(rec)
    rec["measure"] = get_measure(t)
    rec["stage"] = get_stage(t)
    rec["countries"] = get_countries(t)
    rec["product"] = get_product(t)
    # 正文清洗: 去掉重复的公告文号/标题行
    body = rec.get("body") or ""
    body = re.sub(r"^\s*(商务部公告|中华人民共和国商务部公告|中华人民共和国对外贸易经济合作部公告).{0,30}\n", "", body)
    rec["body"] = body
    # 标题未写国别时(多为问卷/通知类), 回落到正文首段
    rec["country_src"] = "title"
    if not rec["countries"] and body:
        head = re.sub(r"\s+", " ", body[:500])
        rec["countries"] = get_countries(head)
        rec["country_src"] = "body" if rec["countries"] else "none"
    return rec


def main():
    os.makedirs(OUT, exist_ok=True)
    src = os.path.join(DATA, "notices.jsonl")
    rows = [json.loads(l) for l in open(src, encoding="utf-8")]
    labeled = [label_one(r) for r in rows]

    # 过滤: 正文过短无法支撑正文级建模的样本单独留档, 不删(用于错误分析)
    keep = [r for r in labeled if len(r["body"]) >= 80]

    with open(os.path.join(DATA, "labeled.jsonl"), "w", encoding="utf-8") as f:
        for r in labeled:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    lines = []
    lines.append(f"公告总数: {len(labeled)}   正文>=80字: {len(keep)}")
    lines.append(f"年份范围: {min(r['date'][:4] for r in labeled)} - {max(r['date'][:4] for r in labeled)}")
    lines.append(f"正文长度(字): 中位 {sorted(len(r['body']) for r in keep)[len(keep)//2]}")
    lines.append("")
    for k in ["measure", "stage"]:
        c = collections.Counter(r[k] for r in labeled)
        lines.append(f"--- {k} ---")
        for name, n in c.most_common():
            lines.append(f"  {name:<12}{n:>6}  {100*n/len(labeled):5.1f}%")
        lines.append("")
    lines.append("--- 要素覆盖 ---")
    lines.append(f"  产品抽取成功: {sum(1 for r in labeled if r['product'])}/{len(labeled)}")
    lines.append(f"  国别抽取成功: {sum(1 for r in labeled if r['countries'])}/{len(labeled)}")
    lines.append(f"  有案件ID    : {sum(1 for r in labeled if r['case_id'])}/{len(labeled)}")

    txt = "\n".join(lines)
    open(os.path.join(OUT, "label_stats.txt"), "w", encoding="utf-8").write(txt)
    print(txt)

    # 分层抽样的人工校验样本(供组内复核)
    random.seed(20261109)
    by = collections.defaultdict(list)
    for r in keep:
        by[r["stage"]].append(r)
    sample = []
    for s, lst in by.items():
        sample += random.sample(lst, min(len(lst), max(6, round(200 * len(lst) / len(keep)))))
    sample = sample[:220]
    with open(os.path.join(OUT, "verify_sample.csv"), "w", encoding="utf-8-sig") as f:
        f.write("id,title,measure,stage,product,country,人工_measure,人工_stage,备注\n")
        for r in sample:
            f.write(",".join([
                str(r["id"]),
                '"' + r["title"].replace('"', '""') + '"',
                r["measure"], r["stage"], r["product"], "/".join(r["countries"]),
                "", "", ""
            ]) + "\n")
    print(f"\n人工校验样本 {len(sample)} 条 -> out/verify_sample.csv")


if __name__ == "__main__":
    main()
