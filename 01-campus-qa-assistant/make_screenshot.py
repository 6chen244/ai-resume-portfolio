#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动 Gradio 界面、自动提一个问题并截图，生成 gradio_ui.png（供实验报告使用）。

用法：python make_screenshot.py [--port 7861]
说明：优先使用本机已安装的 Chrome / Edge（playwright channel），无需额外下载浏览器。
"""

from __future__ import annotations

import argparse
import socket
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent
SHOT_FILE = BASE_DIR / "gradio_ui.png"
QUESTION = "本科生宿舍和研究生宿舍的费用、位置分别是什么？"


def wait_port(host: str, port: int, timeout: float = 90.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(1.0)
            if sock.connect_ex((host, port)) == 0:
                return True
        time.sleep(1.0)
    return False


def launch_browser(playwright):
    """依次尝试 Chromium、本机 Chrome、本机 Edge。"""
    errors = []
    for channel in (None, "chrome", "msedge"):
        try:
            return playwright.chromium.launch(channel=channel)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{channel or 'chromium'}: {exc.__class__.__name__}")
    raise RuntimeError("浏览器启动失败：" + "；".join(errors))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=7861)
    parser.add_argument("--question", default=QUESTION)
    args = parser.parse_args()

    server = subprocess.Popen(
        [sys.executable, "info_assistant.py", "--mode", "gui", "--server-port", str(args.port)],
        cwd=BASE_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
    )
    try:
        if not wait_port("127.0.0.1", args.port):
            print("Gradio 服务未能启动", file=sys.stderr)
            return 1
        print(f"Gradio 已启动：http://127.0.0.1:{args.port}")

        with sync_playwright() as playwright:
            browser = launch_browser(playwright)
            page = browser.new_page(viewport={"width": 1280, "height": 980})
            page.goto(f"http://127.0.0.1:{args.port}", wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(2500)

            textbox = page.locator("textarea").first
            textbox.click()
            textbox.fill(args.question)
            page.get_by_role("button", name="发送").click()

            # 等待回答开始出现并生成完毕
            try:
                page.wait_for_selector("text=2000", timeout=90000)
            except Exception:  # noqa: BLE001
                pass
            page.wait_for_timeout(3000)
            page.screenshot(path=str(SHOT_FILE), full_page=True)
            browser.close()

        print(f"截图已保存：{SHOT_FILE}（{SHOT_FILE.stat().st_size // 1024} KB）")
        return 0
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    raise SystemExit(main())