# -*- coding: utf-8 -*-
"""
tests/capture_ui.py —— 在真实浏览器里操作应用，采集实验报告所需界面截图

运行前提：
  1) python app.py                       （Gradio 服务在 127.0.0.1:7860）
  2) Chrome --headless=new --remote-debugging-port=9222 http://127.0.0.1:7860
  3) python tests/capture_ui.py
输出：screenshots/*.png

下拉框使用真实鼠标事件（Gradio 6 / Svelte 不响应纯 DOM .click()），
每次生成都等待「故事文本发生变化 + 状态显示完成」后才截图，避免截到中间态。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cdp_client import CDP, js_str  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "screenshots"
SHOTS.mkdir(exist_ok=True)

LABEL_TYPE = "① 故事类型"
LABEL_WORDS = "number input for ④ 故事字数"
LABEL_VOICE = "⑤ 讲述声音（名人 / 虚拟音色）"
TOPIC_JS = "[...document.querySelectorAll('textarea')].find(e=>(e.placeholder||'').includes('例如：'))"
STORY_JS = "[...document.querySelectorAll('textarea')].pop()"
WORDS_JS = f"[...document.querySelectorAll('input')].find(e=>e.getAttribute('aria-label')==={js_str(LABEL_WORDS)})"


def js_input(label: str) -> str:
    return f"[...document.querySelectorAll('input')].find(e=>e.getAttribute('aria-label')==={js_str(label)})"


def escape(c: CDP) -> None:
    c.press_key("Escape", "Escape", 27)
    time.sleep(0.2)


def set_input(c: CDP, element_js: str, value, enter: bool = False) -> str:
    return c.type_into(element_js, str(value), enter=enter)


def set_dropdown(c: CDP, label: str, option: str) -> str:
    """真实点击展开 → 真实点击选项 → 回读 input.value 验证。"""
    escape(c)
    r = c.click_element(js_input(label))
    if r != "OK":
        return r
    time.sleep(0.55)
    opt_js = (
        f"[...document.querySelectorAll('[role=option]')]"
        f".find(x=>(x.textContent||'').includes({js_str(option)}))"
    )
    r = c.click_element(opt_js)
    if r != "OK":
        return r
    time.sleep(0.45)
    value = c.eval(f"({js_input(label)})?.value || ''")
    ok = option in str(value) or str(value) in option
    return ("OK:" if ok else "MISMATCH:") + str(value)


def click_button(c: CDP, text: str) -> str:
    return c.click_element(
        f"[...document.querySelectorAll('button')].find(b=>(b.textContent||'').includes({js_str(text)}))"
    )


def mark_story(c: CDP) -> None:
    c.eval(f"window.__prevStory = ({STORY_JS})?.value || ''")


def wait_new_story(c: CDP, timeout: float = 240) -> bool:
    return c.wait(f"""
    (function(){{
      const t = ({STORY_JS})?.value || '';
      return t.length > 50 && t !== window.__prevStory
        && document.body.innerText.includes('生成完成，可以点击播放')
        && document.querySelectorAll('audio').length > 0;
    }})()
    """, timeout=timeout, interval=1.0)


def shot(c: CDP, name: str, note: str) -> None:
    p = c.screenshot(SHOTS / name)
    print(f"  📸 {p.name}  ({p.stat().st_size/1024:.0f} KB)  {note}", flush=True)


def main() -> None:
    c = CDP()
    # 用 Gradio 支持的 URL 参数强制亮色主题，保证截图与浅色阅读环境一致
    c.send("Page.navigate", {"url": "http://127.0.0.1:7860/?__theme=light"})
    c.wait("document.querySelectorAll('button').length>8 && document.body.innerText.includes('创作设置')", timeout=60)
    time.sleep(1.5)
    print("页面标题：", c.eval("document.title"), flush=True)

    # ① 主界面（完整组件布局）
    shot(c, "01_主界面_组件布局.png", "初始状态：全部输入组件、输出组件与说明区")

    # ② 童话故事 / 500 字 / 温柔女声 —— 完整生成流程
    print("场景 2：童话故事 500 字 / 温柔讲述者…", flush=True)
    set_input(c, TOPIC_JS, "勇敢的小动物和魔法森林")
    print("  声音选择：", set_dropdown(c, LABEL_VOICE, "温柔讲述者"), flush=True)
    mark_story(c)
    print("  点击：", click_button(c, "生成故事并朗读"), flush=True)
    print("  等待生成：", wait_new_story(c, 240), flush=True)
    time.sleep(1)
    shot(c, "02_童话故事_生成结果与语音播放.png", "故事文本 + 音频播放器 + 状态提示 + 运行元数据")

    # ③ 科幻故事 / 800 字 / 新闻主播音色（不同类型和音色）
    print("场景 3：科幻故事 800 字 / AI 新闻主播…", flush=True)
    print("  类型选择：", set_dropdown(c, LABEL_TYPE, "科幻故事"), flush=True)
    print("  字数设置：", set_input(c, WORDS_JS, 800, enter=True),
          "→", c.eval(f"({WORDS_JS})?.value"), flush=True)
    set_input(c, TOPIC_JS, "机器人觉醒与未来城市")
    print("  声音选择：", set_dropdown(c, LABEL_VOICE, "AI 新闻主播"), flush=True)
    mark_story(c)
    print("  点击：", click_button(c, "生成故事并朗读"), flush=True)
    print("  等待生成：", wait_new_story(c, 240), flush=True)
    time.sleep(1)
    shot(c, "03_科幻故事_新闻主播音色.png", "切换故事类型、字数与音色后的结果")

    # ④ 边界输入：空主题应被拦下
    print("场景 4：边界输入（空主题）…", flush=True)
    set_input(c, TOPIC_JS, "")
    click_button(c, "生成故事并朗读")
    c.wait("document.body.innerText.includes('输入校验未通过')", timeout=30)
    time.sleep(1)
    shot(c, "04_边界输入_空主题提示.png", "输入校验提示，未调用大模型与 TTS")

    # ⑤ 思考题 7：同一故事只换音色重新合成
    print("场景 5：仅重新合成语音（不重写故事）…", flush=True)
    print("  类型选择：", set_dropdown(c, LABEL_TYPE, "童话故事"), flush=True)
    set_input(c, WORDS_JS, 500, enter=True)
    set_input(c, TOPIC_JS, "森林里的小狐狸")
    print("  声音选择：", set_dropdown(c, LABEL_VOICE, "儿童故事姐姐"), flush=True)
    mark_story(c)
    click_button(c, "生成故事并朗读")
    print("  等待生成：", wait_new_story(c, 240), flush=True)
    print("  换音色：", set_dropdown(c, LABEL_VOICE, "说书人"), flush=True)
    c.eval("window.__prevStatus = (document.querySelector('#status-box')?.innerText || '')")
    click_button(c, "仅重合成语音")
    print("  等待重合成：", c.wait("""
    (function(){
      const s = document.querySelector('#status-box')?.innerText || '';
      return s.includes('已用新音色重新朗读') && s !== window.__prevStatus;
    })()
    """, timeout=240, interval=1.0), flush=True)
    time.sleep(1)
    shot(c, "05_仅重合成语音_方言音色.png", "故事文本保持不变，仅语音换成东北方言音色")

    # ⑥ 自定义克隆音色面板
    print("场景 6：展开自定义克隆音色面板…", flush=True)
    click_button(c, "自定义克隆音色")
    time.sleep(0.8)
    shot(c, "06_自定义克隆音色面板.png", "声音样本上传与音色注册入口")

    # ⑦ 使用说明 / 故事类型表
    print("场景 7：展开使用说明…", flush=True)
    click_button(c, "故事类型与推荐主题")
    time.sleep(0.8)
    shot(c, "07_使用说明与执行流程.png", "故事类型表与完整执行流程说明")

    c.close()
    print("全部截图完成，共", len(list(SHOTS.glob("*.png"))), "张。", flush=True)


if __name__ == "__main__":
    main()
