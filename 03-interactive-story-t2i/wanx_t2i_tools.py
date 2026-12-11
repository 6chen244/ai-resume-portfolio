"""
wanx_t2i_tools.py —— 通义万相文生图模块
=======================================
职责：
    1. 封装 wanx2.1-t2i-turbo 的两种调用方式：DashScope SDK / 原生 HTTP 异步接口
    2. 处理「提交任务 → 轮询 task_id → 取回图片 URL → 下载落盘」的完整流程
    3. 参数调优：size / n / seed / prompt_extend / negative_prompt
    4. 无 API Key 或调用失败时，降级为本地程序化插画，保证系统始终可用

两种调用方式的差异（实验思考题）：
    * SDK：dashscope.ImageSynthesis.call() 内部封装了鉴权、异步提交与轮询，
      同步阻塞直到拿到 results；代码短、错误处理统一，但黑盒、不易观察请求报文。
    * HTTP：手动 POST /image-synthesis（带 X-DashScope-Async: enable）拿到 task_id，
      再 GET /api/v1/tasks/{task_id} 轮询。过程完全可见，可精细控制超时/重试/并发，
      也便于用 Postman / curl 复现与调试，但要自己处理鉴权与状态机。
"""

from __future__ import annotations

import hashlib
import io
import math
import random
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from z_tools_func import OUTPUT_DIR, WORLDS, Settings, get_settings

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

try:
    from dashscope import ImageSynthesis
except ImportError:  # pragma: no cover
    ImageSynthesis = None

from PIL import Image, ImageDraw, ImageFilter

# --------------------------------------------------------------------------
# 参数配置
# --------------------------------------------------------------------------
NEGATIVE_PROMPT = "文字，水印，logo，低分辨率，模糊，畸形手，多余肢体，人脸扭曲，过曝，卡通，拼贴"

DASHSCOPE_HTTP_SUBMIT = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text2image/image-synthesis"
DASHSCOPE_HTTP_TASK = "https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}"

# size：输出分辨率，1024*1024 兼顾质量与速度；n：一次出图张数；
# seed：固定种子使同一场景重绘结果稳定；prompt_extend：开启官方智能改写。
IMAGE_PARAMS = {"size": "1024*1024", "n": 1, "prompt_extend": True}


def _new_path(prefix: str = "scene") -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return OUTPUT_DIR / f"{prefix}_{stamp}_{random.randint(1000, 9999)}.png"


def _headers(api_key: str, async_mode: bool = False) -> dict:
    h = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if async_mode:
        h["X-DashScope-Async"] = "enable"   # 关键：开启异步任务模式
    return h


def _http_json(method: str, url: str, api_key: str, payload: dict | None = None,
               async_mode: bool = False, timeout: int = 40) -> dict:
    """轻量 HTTP JSON 调用（requests 不可用时用标准库兜底）。"""
    headers = _headers(api_key, async_mode)
    if requests is not None:
        resp = requests.request(method, url, headers=headers, json=payload, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    data = None if payload is None else __import__("json").dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return __import__("json").loads(r.read().decode("utf-8"))


def _download(url: str, dest: Path) -> Path:
    """把生成结果保存到 output/，便于存档与复盘。"""
    if requests is not None:
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        dest.write_bytes(r.content)
    else:
        with urllib.request.urlopen(url, timeout=60) as r:
            dest.write_bytes(r.read())
    return dest


# --------------------------------------------------------------------------
# 方式一：DashScope SDK
# --------------------------------------------------------------------------
def generate_via_sdk(prompt: str, settings: Settings) -> Path:
    if ImageSynthesis is None:
        raise RuntimeError("未安装 dashscope SDK，请执行 pip install dashscope")

    seed = int(hashlib.md5(prompt.encode("utf-8")).hexdigest()[:7], 16) % 2_000_000
    rsp = ImageSynthesis.call(
        api_key=settings.dashscope_api_key,
        model=settings.image_model,
        prompt=prompt,
        negative_prompt=NEGATIVE_PROMPT,
        size=IMAGE_PARAMS["size"],
        n=IMAGE_PARAMS["n"],
        seed=seed,
        prompt_extend=IMAGE_PARAMS["prompt_extend"],
    )
    # 同步版 SDK 直接返回 results；异步版返回 task_id，需要再 wait 一次
    task_id = getattr(getattr(rsp, "output", None), "task_id", None)
    if task_id:
        rsp = ImageSynthesis.wait(task=task_id, api_key=settings.dashscope_api_key)
    if getattr(rsp, "status_code", None) not in (200, None):
        raise RuntimeError(f"文生图任务失败：{getattr(rsp, 'message', rsp)}")
    results = getattr(getattr(rsp, "output", None), "results", None) or []
    if not results or not getattr(results[0], "url", None):
        raise RuntimeError("文生图任务未返回图片 URL")
    return _download(results[0].url, _new_path("wanx_sdk"))


# --------------------------------------------------------------------------
# 方式二：原生 HTTP 异步接口
# --------------------------------------------------------------------------
def generate_via_http(prompt: str, settings: Settings,
                      max_poll: int = 60, interval: float = 2.0) -> Path:
    seed = int(hashlib.md5(prompt.encode("utf-8")).hexdigest()[:7], 16) % 2_000_000
    payload = {
        "model": settings.image_model,
        "input": {"prompt": prompt, "negative_prompt": NEGATIVE_PROMPT},
        "parameters": {
            "size": IMAGE_PARAMS["size"],
            "n": IMAGE_PARAMS["n"],
            "seed": seed,
            "prompt_extend": IMAGE_PARAMS["prompt_extend"],
        },
    }
    submitted = _http_json("POST", DASHSCOPE_HTTP_SUBMIT, settings.dashscope_api_key,
                           payload, async_mode=True)
    task_id = (submitted.get("output") or {}).get("task_id")
    if not task_id:
        raise RuntimeError(f"提交任务未获得 task_id：{submitted}")

    # 轮询任务状态机：PENDING -> RUNNING -> SUCCEEDED / FAILED
    for _ in range(max_poll):
        time.sleep(interval)
        state = _http_json("GET", DASHSCOPE_HTTP_TASK.format(task_id=task_id),
                           settings.dashscope_api_key)
        status = (state.get("output") or {}).get("task_status", "")
        if status == "SUCCEEDED":
            results = (state.get("output") or {}).get("results") or []
            if not results:
                raise RuntimeError("任务成功但未返回图片")
            return _download(results[0]["url"], _new_path("wanx_http"))
        if status == "FAILED":
            raise RuntimeError(f"文生图任务失败：{(state.get('output') or {}).get('message')}")
    raise TimeoutError(f"文生图任务超时，task_id={task_id}")


# --------------------------------------------------------------------------
# 降级方案：本地程序化插画（无 Key / 调用失败时）
# --------------------------------------------------------------------------
def _mix(c1: tuple, c2: tuple, t: float) -> tuple:
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def generate_fallback_illustration(prompt: str, world_key: str) -> Path:
    """用 PIL 绘制与场景色调/关键词匹配的风格化插画。

    这不是"随机占位图"：配色取自世界设定，画面元素（雾/光柱/雨林/
    深海/沙丘/冰壁）由提示词关键词决定，同一提示词用固定种子可复现。
    """
    W, H = 896, 640
    base = WORLDS.get(world_key, WORLDS["失落丛林·古遗迹"])["palette"]
    rnd = random.Random(int(hashlib.md5(prompt.encode("utf-8")).hexdigest()[:8], 16))

    # 关键词决定画面基调：冷 / 暖 / 幽 / 荒
    if any(k in prompt for k in ("海", "幽蓝", "深潜")):
        base = (18, 58, 96)
    elif any(k in prompt for k in ("沙", "尘", "火星")):
        base = (122, 58, 40)
    elif any(k in prompt for k in ("冰", "雪", "极光")):
        base = (54, 88, 128)
    elif any(k in prompt for k in ("地下", "石阶", "幽深", "冷色")):
        base = (36, 48, 62)

    dark = tuple(max(0, int(c * 0.28)) for c in base)
    light = _mix(base, (245, 224, 170), 0.55)

    img = Image.new("RGB", (W, H))
    px = img.load()
    # 天空 / 背景垂直渐变
    for y in range(H):
        t = y / H
        col = _mix(_mix(light, base, min(1.0, t * 1.4)), dark, max(0.0, (t - 0.62) * 1.8))
        for x in range(W):
            px[x, y] = col

    # 体积光：从上方斜射的柔和光柱
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for i in range(rnd.randint(3, 5)):
        x0 = rnd.randint(int(W * 0.15), int(W * 0.85))
        wd = rnd.randint(60, 150)
        gd.polygon([(x0, -20), (x0 + wd, -20),
                    (x0 + wd + rnd.randint(80, 220), H),
                    (x0 + rnd.randint(-60, 60), H)],
                   fill=(255, 232, 178, rnd.randint(12, 26)))
    glow = glow.filter(ImageFilter.GaussianBlur(26))
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")

    d = ImageDraw.Draw(img, "RGBA")
    # 远景：竖向树/柱剪影 + 树冠
    for _ in range(46):
        x = rnd.randint(-20, W + 20)
        w = rnd.randint(6, 26)
        h = rnd.randint(int(H * 0.35), int(H * 0.82))
        col = (*tuple(int(c * rnd.uniform(0.35, 0.62)) for c in base), 200)
        d.rectangle([x, H - h, x + w, H], fill=col)
        if rnd.random() < 0.65:
            r = rnd.randint(30, 85)
            d.ellipse([x - r, H - h - r // 2, x + w + r, H - h + r // 2], fill=col)

    # 中景：遗迹石门 / 阶梯
    cx, cy = W // 2, int(H * 0.52)
    dw, dh = int(W * 0.30), int(H * 0.46)
    stone = (*_mix(base, (190, 186, 160), 0.42), 235)
    d.polygon([(cx - dw, cy + dh), (cx - dw + 22, cy - dh // 2),
               (cx + dw - 22, cy - dh // 2), (cx + dw, cy + dh)], fill=stone)
    d.rectangle([cx - dw // 2 + 14, cy - dh // 2 + 26,
                 cx + dw // 2 - 14, cy + dh], fill=(*dark, 225))
    for i in range(5):
        yy = cy + 10 + i * 26
        d.line([(cx - dw // 2 + 20 + i * 8, yy), (cx + dw // 2 - 20 - i * 8, yy)],
               fill=(*light, 90), width=2)
    # 门上的螺旋浮雕
    for k in range(24):
        ang = k * 0.42
        rr = 4 + k * 2.1
        d.ellipse([cx + rr * math.cos(ang) - 2, cy - 40 + rr * math.sin(ang) - 2,
                   cx + rr * math.cos(ang) + 2, cy - 40 + rr * math.sin(ang) + 2],
                  fill=(*light, 150))

    # 前景：三名探险者剪影
    for j, (fx, scale) in enumerate([(int(W * 0.30), 1.0), (int(W * 0.48), 0.86), (int(W * 0.66), 0.94)]):
        sh = int(150 * scale)
        top = H - sh - 40
        d.ellipse([fx - 13 * scale, top, fx + 13 * scale, top + 26 * scale], fill=(10, 14, 16, 240))
        d.polygon([(fx - 18 * scale, top + 26 * scale), (fx + 18 * scale, top + 26 * scale),
                   (fx + 25 * scale, H), (fx - 25 * scale, H)], fill=(10, 14, 16, 235))
        d.line([(fx + 16 * scale, top + 32 * scale), (fx + 34 * scale, H - 100)], fill=(10, 14, 16, 235), width=5)

    # 雾层与漂浮光斑
    fog = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fog)
    for _ in range(14):
        y = rnd.randint(int(H * 0.25), H)
        fd.ellipse([-80, y - 40, W + 80, y + 40], fill=(225, 235, 225, rnd.randint(6, 16)))
    for _ in range(90):
        x, y = rnd.randint(0, W), rnd.randint(0, int(H * 0.8))
        r = rnd.randint(1, 3)
        fd.ellipse([x - r, y - r, x + r, y + r], fill=(255, 236, 180, rnd.randint(40, 130)))
    fog = fog.filter(ImageFilter.GaussianBlur(10))
    img = Image.alpha_composite(img.convert("RGBA"), fog).convert("RGB")

    # 暗角
    vig = Image.new("L", (W, H), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([-W * 0.25, -H * 0.25, W * 1.25, H * 1.25], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(150))
    img = Image.composite(img, Image.new("RGB", (W, H), dark), vig.point(lambda v: max(90, v)))

    path = _new_path("demo_scene")
    img.save(path, "PNG")
    return path


# --------------------------------------------------------------------------
# 统一入口
# --------------------------------------------------------------------------
def generate_scene_image(prompt: str, world_key: str = "失落丛林·古遗迹",
                         settings: Settings | None = None) -> tuple[str, str]:
    """返回 (本地图片路径, 实际使用的调用方式说明)。任何分支失败都不抛异常。"""
    settings = settings or get_settings()
    if settings.demo_image:
        return str(generate_fallback_illustration(prompt, world_key)), "本地程序化插画（演示模式）"

    try:
        if settings.call_mode == "http":
            return str(generate_via_http(prompt, settings)), "HTTP 异步接口"
        return str(generate_via_sdk(prompt, settings)), "DashScope SDK"
    except Exception as exc:
        # SDK 失败时自动尝试 HTTP；两者都失败再降级，保证界面不中断
        try:
            if settings.call_mode != "http":
                return str(generate_via_http(prompt, settings)), "HTTP 异步接口（SDK 回退）"
        except Exception:
            pass
        fallback = generate_fallback_illustration(prompt, world_key)
        return str(fallback), f"本地程序化插画（在线调用失败：{type(exc).__name__}）"
