# -*- coding: utf-8 -*-
"""
tests/cdp_client.py —— 用 Chrome DevTools Protocol 做界面自动化与真实截图

不依赖 playwright / selenium：直接连接本机已启动的无头 Chrome（--remote-debugging-port=9222），
通过 Runtime.evaluate 操作 DOM、Page.captureScreenshot 截取整页真实界面。
仅用于为本实验报告采集界面截图。
"""
from __future__ import annotations

import base64
import json
import time
from pathlib import Path

import requests
import websocket

CDP_HTTP = "http://127.0.0.1:9222/json"


class CDP:
    def __init__(self, url_contains: str = "7860", timeout: int = 90):
        tabs = requests.get(CDP_HTTP, timeout=5).json()
        tab = next(
            (t for t in tabs if t.get("type") == "page" and url_contains in t.get("url", "")),
            None,
        )
        if not tab:
            raise RuntimeError("未找到已打开应用页面的 Chrome 标签页")
        self.ws = websocket.create_connection(tab["webSocketDebuggerUrl"], timeout=timeout)
        self._id = 0
        self.send("Page.enable")
        self.send("Runtime.enable")

    def send(self, method: str, params: dict | None = None):
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def eval(self, expression: str, await_promise: bool = True):
        r = self.send("Runtime.evaluate", {
            "expression": expression,
            "returnByValue": True,
            "awaitPromise": await_promise,
        })
        if "exceptionDetails" in r:
            raise RuntimeError(str(r["exceptionDetails"])[:400])
        return r.get("result", {}).get("value")

    def wait(self, expression: str, timeout: float = 90.0, interval: float = 0.8) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.eval(expression):
                    return True
            except Exception:
                pass
            time.sleep(interval)
        return False

    def click_point(self, x: float, y: float) -> None:
        """真实鼠标事件（Svelte 下拉框只响应 pointer 事件，DOM .click() 无效）。"""
        self.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        self.send("Input.dispatchMouseEvent", {
            "type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1,
        })
        self.send("Input.dispatchMouseEvent", {
            "type": "mouseReleased", "x": x, "y": y, "button": "left", "clickCount": 1,
        })

    def click_element(self, element_js: str) -> str:
        """element_js 是一个返回 DOM 元素的 JS 表达式。"""
        rect = self.eval(f"""
        (function(){{
          const e = ({element_js});
          if(!e) return null;
          e.scrollIntoView({{block:'center', inline:'center'}});
          const r = e.getBoundingClientRect();
          return {{x:r.x + r.width/2, y:r.y + r.height/2}};
        }})()
        """)
        if not rect:
            return "NOT_FOUND"
        self.click_point(rect["x"], rect["y"])
        return "OK"

    def press_key(self, key: str, code: str, vk: int, modifiers: int = 0) -> None:
        for t in ("keyDown", "keyUp"):
            self.send("Input.dispatchKeyEvent", {
                "type": t, "key": key, "code": code,
                "windowsVirtualKeyCode": vk, "modifiers": modifiers,
            })

    def type_into(self, element_js: str, text: str, enter: bool = False) -> str:
        """真实键盘输入：点击 → Ctrl+A → insertText →（可选）Enter。"""
        r = self.click_element(element_js)
        if r != "OK":
            return r
        self.press_key("a", "KeyA", 65, modifiers=2)  # Ctrl+A
        self.send("Input.insertText", {"text": str(text)})
        if enter:
            self.press_key("Enter", "Enter", 13)
        return "OK"

    def screenshot(self, path: str | Path, full_page: bool = True) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        params: dict = {"format": "png", "captureBeyondViewport": True}
        if full_page:
            m = self.send("Page.getLayoutMetrics")["cssContentSize"]
            params["clip"] = {
                "x": 0, "y": 0,
                "width": max(1, int(m["width"])),
                "height": max(1, int(m["height"])) + 40,
                "scale": 1,
            }
        data = self.send("Page.captureScreenshot", params)["data"]
        p.write_bytes(base64.b64decode(data))
        return p

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


# React 受控组件必须用原生 setter + input 事件才能更新 Gradio 状态
JS_SET_VALUE = """
(function(label, value){{
  const els = [...document.querySelectorAll('textarea, input')];
  const el = els.find(e => (e.getAttribute('aria-label')||'')===label)
          || els.find(e => (e.placeholder||'').includes(label))
          || els.find(e => (e.getAttribute('data-label')||'')===label);
  if(!el) return 'NOT_FOUND:'+label;
  const proto = el.tagName==='TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto,'value').set;
  setter.call(el, value);
  el.dispatchEvent(new Event('input', {{bubbles:true}}));
  el.dispatchEvent(new Event('change', {{bubbles:true}}));
  return 'OK:'+el.tagName;
}})({label}, {value})
"""

JS_CLICK_TEXT = """
(function(text){{
  const bs=[...document.querySelectorAll('button')];
  const b=bs.find(x=>(x.textContent||'').includes(text));
  if(!b) return 'NOT_FOUND:'+text;
  b.click(); return 'CLICKED:'+text;
}})({text})
"""


def js_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


if __name__ == "__main__":
    c = CDP()
    print("title:", c.eval("document.title"))
    print("inputs:", json.dumps(c.eval("""
    [...document.querySelectorAll('textarea,input')].map(e=>({
      tag:e.tagName, aria:e.getAttribute('aria-label'), ph:(e.placeholder||'').slice(0,40), id:e.id
    }))"""), ensure_ascii=False, indent=1)[:2500])
    print("buttons:", json.dumps(c.eval("""
    [...document.querySelectorAll('button')].map(b=>(b.textContent||'').trim()).filter(Boolean)"""),
        ensure_ascii=False)[:1500])
    print("height:", c.eval("document.body.scrollHeight"))
    c.close()
