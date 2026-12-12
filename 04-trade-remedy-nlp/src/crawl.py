# -*- coding: utf-8 -*-
"""
抓取"中国贸易救济信息网"(cacs.mofcom.gov.cn) 进口调查公告。

列表接口: POST /cacscms/view/notice/jkdc  (pageNumber=页码) -> JSON
详情页  : GET  /cacscms/article/jkdc?articleId=ID -> 服务端渲染 HTML

说明: 该站点的 TLS 参数较旧, 部分 Python/OpenSSL 组合会握手失败
      (SSLV3_ALERT_HANDSHAKE_FAILURE), 因此这里提供 curl 回退后端。

输出: data/notices.jsonl
字段: id, title, date, url, case_id, body, nodes(案件节点时间线)
"""
import html
import json
import os
import random
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE = "https://cacs.mofcom.gov.cn"
LIST_URL = f"{BASE}/cacscms/view/notice/jkdc"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "notices.jsonl")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

TAG = re.compile(r"<[^>]+>")
_USE_CURL = None          # None=未探测, True/False=已确定后端


# --------------------------------------------------------------------------- #
# HTTP 层: requests 优先, 失败则整体切换到 curl
# --------------------------------------------------------------------------- #
def _curl(url, data=None, timeout=40):
    cmd = ["curl", "-sL", "--compressed", "--max-time", str(timeout),
           "-A", UA, "-H", "Referer: " + LIST_URL]
    if data:
        cmd += ["-X", "POST"]
        for k, v in data.items():
            cmd += ["--data-urlencode", f"{k}={v}"]
    cmd.append(url)
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"curl exit {r.returncode}")
    return r.stdout.decode("utf-8", "ignore")


def _requests(url, data=None, timeout=40):
    import requests
    r = requests.post(url, data=data, timeout=timeout,
                      headers={"User-Agent": UA, "Referer": LIST_URL})
    r.raise_for_status()
    r.encoding = "utf-8"
    return r.text


def http(url, data=None, timeout=40):
    global _USE_CURL
    if _USE_CURL is False:
        return _requests(url, data, timeout)
    if _USE_CURL is True:
        return _curl(url, data, timeout)
    try:
        txt = _requests(url, data, timeout)
        _USE_CURL = False
        return txt
    except Exception:
        _USE_CURL = True
        return _curl(url, data, timeout)


def get_json(url, data, page, retry=4):
    for k in range(retry):
        try:
            return json.loads(http(url, data))
        except Exception as e:
            if k == retry - 1:
                print(f"  [warn] list page {page} failed: {e}", flush=True)
                return None
            time.sleep(1.2 * (k + 1))


# --------------------------------------------------------------------------- #
# 解析层
# --------------------------------------------------------------------------- #
def clean_text(s: str) -> str:
    """保留段落边界(</p>, <br>), 其余标签直接去除 —— 避免"2025/年/9/月"被拆行。"""
    s = re.sub(r"(?i)</p\s*>|<br\s*/?>", "\n", s)
    s = TAG.sub("", s)
    s = html.unescape(s)
    s = s.replace("\u3000", " ").replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def parse_nodes(page_html: str):
    """案件节点时间线 -> [{"date": "...", "node": "原审立案"}, ...]"""
    m = re.search(r"案件节点公告(.*?)调查通知文件", page_html, re.S)
    if not m:
        return []
    toks = [t for t in clean_text(m.group(1)).split("\n") if t]
    out, i = [], 0
    while i + 1 < len(toks):
        d, n = toks[i], toks[i + 1]
        if re.match(r"^\d{4}[-.]\d{1,2}[-.]\d{1,2}$", d):
            out.append({"date": d.replace(".", "-"), "node": n})
            i += 2
        else:
            i += 1
    return out


def parse_detail(h: str, row: dict):
    mt = re.search(r'class="title01">(.*?)</h3>', h, re.S)
    title = clean_text(mt.group(1)) if mt else (row.get("TITLE") or "")

    i = h.find('class="title03"')
    j = h.find("免责声明")
    body = ""
    if i != -1:
        body = clean_text(h[i: j if j != -1 else i + 80000])
        body = body.split("\n", 1)[-1] if "\n" in body else body   # 去掉标题/日期行
        body = re.sub(r"^\s*【发布单位】.*?\n", "", body, count=1)

    mc = re.search(r"caseId=([0-9a-z]+)", h)
    return {
        "id": row["ID"],
        "title": title,
        "date": row.get("GGTIME") or "",
        "url": f"{BASE}/cacscms/article/jkdc?articleId={row['ID']}&type=",
        "case_id": mc.group(1) if mc else "",
        "body": body,
        "nodes": parse_nodes(h),
    }


def fetch_detail(row, retry=3):
    for k in range(retry):
        try:
            return parse_detail(http(row.get("_url") or
                                     f"{BASE}/cacscms/article/jkdc?articleId={row['ID']}&type="), row)
        except Exception as e:
            if k == retry - 1:
                print(f"  [warn] detail {row['ID']} failed: {e}", flush=True)
                return {"id": row["ID"], "title": row.get("TITLE") or "", "date": row.get("GGTIME") or "",
                        "url": "", "case_id": "", "body": "", "nodes": []}
            time.sleep(1.2 * (k + 1))


# --------------------------------------------------------------------------- #
def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    first = get_json(LIST_URL, {"pageNumber": 1}, 1)
    if not first:
        raise SystemExit("列表接口不可用, 请检查网络")
    total_page, total = first["total_page"], first["total"]
    print(f"共 {total} 条公告, {total_page} 页 (后端: {'curl' if _USE_CURL else 'requests'})", flush=True)

    rows, seen = [], set()
    for p in range(1, total_page + 1):
        d = first if p == 1 else get_json(LIST_URL, {"pageNumber": p}, p)
        if not d:
            continue
        for r in d.get("rows", []):
            if r["ID"] in seen:
                continue
            seen.add(r["ID"])
            rows.append(r)
        if p % 25 == 0:
            print(f"  列表 {p}/{total_page} 页, 累计 {len(rows)} 条", flush=True)

    print(f"列表收集完成: {len(rows)} 条", flush=True)
    random.seed(20260909)
    random.shuffle(rows)

    done = 0
    with open(OUT, "w", encoding="utf-8") as f, ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(fetch_detail, r) for r in rows]
        for fu in as_completed(futs):
            f.write(json.dumps(fu.result(), ensure_ascii=False) + "\n")
            done += 1
            if done % 200 == 0:
                f.flush()
                print(f"  详情 {done}/{len(rows)}", flush=True)

    print(f"完成 -> {OUT}", flush=True)


if __name__ == "__main__":
    main()
