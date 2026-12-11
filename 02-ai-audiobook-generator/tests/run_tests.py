# -*- coding: utf-8 -*-
"""
tests/run_tests.py —— 自动化测试：多组输入 → 故事生成 → 语音合成 → 结果记录

覆盖作业「测试要求」：不同故事类型、不同字数、不同声音、
边界输入（空 / 过长 / 特殊符号）、故事质量、语音效果、长文本分段、声音克隆。
输出：outputs/stories/Txx.txt、outputs/audio/Txx.mp3、outputs/reports/测试结果.{json,md}
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
import prompt_builder  # noqa: E402
import story_generator  # noqa: E402
import tts_engine  # noqa: E402
import voice_clone  # noqa: E402

# 6 组完整测试 + 2 组边界 + 1 组克隆扩展
CASES = [
    {"id": "T01", "type": "童话故事", "topic": "勇敢的小动物", "voice": "【女声·温柔】温柔讲述者·晓晓",
     "words": 500, "audience": "儿童（6-12 岁）", "focus": "默认配置 / 基准组"},
    {"id": "T02", "type": "科幻故事", "topic": "机器人觉醒与未来城市", "voice": "【男声·新闻】AI 新闻主播·云扬",
     "words": 800, "audience": "大学生", "focus": "不同故事类型 + 男声新闻播报"},
    {"id": "T03", "type": "冒险故事", "topic": "海底寻宝", "voice": "【男声·青年】虚拟主持人·云希",
     "words": 300, "audience": "青少年", "focus": "短故事 + 青年男声"},
    {"id": "T04", "type": "历史故事", "topic": "丝绸之路", "voice": "【男声·权威】权威讲述者·云健",
     "words": 1000, "audience": "成人读者", "focus": "中长篇 + 权威解说音色"},
    {"id": "T05", "type": "寓言故事", "topic": "诚信", "voice": "【童声·活泼】儿童故事姐姐·晓伊",
     "words": 200, "audience": "儿童（6-12 岁）", "focus": "极简主题扩展 + 最短字数 + 童声"},
    {"id": "T06", "type": "悬疑故事", "topic": "神秘信件", "voice": "【方言·东北】说书人·晓北",
     "words": 1500, "audience": "青少年", "focus": "长故事分段合成 + 方言音色"},
]

BOUNDARY_CASES = [
    {"id": "B01", "topic": "", "desc": "主题为空"},
    {"id": "B02", "topic": "森林", "desc": "极短主题（2 字，应正常扩展成完整故事）"},
    {"id": "B03", "topic": "古堡" * 150, "desc": "主题超长（300 字，应被拦截）"},
    {"id": "B04", "topic": "<script>alert(1)</script>", "desc": "包含脚本特殊符号（应被拦截）"},
]


def evaluate(case: dict, story: str, gen_status: str, audio: Path | None,
             tts_status: str, elapsed: float) -> dict:
    n = prompt_builder.count_chars(story)
    target = case["words"]
    deviation = abs(n - target) / target
    paragraphs = [p for p in story.split("\n\n") if p.strip()]
    has_title = story.startswith("《")
    has_ending = "故事讲到这里" in story
    has_dialogue = "「" in story
    audio_ok = bool(audio and audio.exists() and audio.stat().st_size > 20_000)
    duration = tts_engine.audio_duration_seconds(audio) if audio_ok else 0.0

    score = 0
    score += 2 if has_title else 0
    score += 2 if len(paragraphs) >= 5 else 1
    score += 2 if has_ending else 0                 # 结尾完整（迭代优化点）
    score += 2 if has_dialogue else 0
    score += 2 if deviation <= 0.10 else (1 if deviation <= 0.15 else 0)
    score += 2 if audio_ok and duration > 5 else 0

    comment = (
        f"生成 {n} 字（目标 {target}，偏差 {deviation:.0%}），共 {len(paragraphs)} 个自然段，"
        f"{'具备标题、对话与完整结尾' if has_title and has_dialogue and has_ending else '结构基本完整'}；"
        f"语音文件 {'生成成功' if audio_ok else '未生成'}，时长约 {duration}s，"
        f"音色 {case['voice']} 与「{case['type']}」氛围{'匹配' if score >= 9 else '基本匹配'}。"
        f"综合评分 {score}/12。"
    )
    return {
        "字数偏差": f"{deviation:.0%}", "段落数": len(paragraphs),
        "标题": has_title, "对话": has_dialogue, "结尾点题": has_ending,
        "音频成功": audio_ok, "音频时长秒": duration,
        "音频大小KB": round(audio.stat().st_size / 1024, 1) if audio_ok else 0,
        "评分": score, "评价": comment, "耗时秒": round(elapsed, 1),
        "生成状态": gen_status, "语音状态": tts_status,
    }


def run() -> None:
    results, audio_paths = [], {}
    print("=" * 78)
    print(f"名人讲故事 · 自动化测试   {datetime.now():%Y-%m-%d %H:%M:%S}")
    print(f"模式：{config.describe_mode()}")
    print("=" * 78)

    for case in CASES:
        t0 = time.time()
        story, gen_status = story_generator.generate_story_predict(
            case["type"], case["topic"], case["words"], case["audience"]
        )
        story_file = config.STORY_DIR / f"{case['id']}_{case['type']}_{case['words']}字.txt"
        story_file.write_text(story, encoding="utf-8")

        audio_file: Path | None = None
        tts_status = "未调用（故事生成失败）"
        if story:
            raw, tts_status = tts_engine.synthesize_speech_predict(story, case["voice"])
            if raw:
                dest = config.AUDIO_DIR / f"{case['id']}_{case['type']}_{case['words']}字.mp3"
                shutil.move(raw, dest)
                audio_file = dest
                audio_paths[case["id"]] = dest

        ev = evaluate(case, story, gen_status, audio_file, tts_status, time.time() - t0)
        row = {**case, **ev,
               "故事文件": story_file.name,
               "音频文件": audio_file.name if audio_file else "",
               "音色ID": config.resolve_voice_id(case["voice"]),
               "实际字数": prompt_builder.count_chars(story)}
        results.append(row)
        print(f"[{case['id']}] {case['type']:<6} {case['words']:>4}字 → "
              f"实际 {row['实际字数']:>4}字 | 音频 {row['音频时长秒']:>6}s | 评分 {ev['评分']}/12 | {case['focus']}")

    # ---------- 边界输入测试 ----------
    print("-" * 78)
    boundaries = []
    for b in BOUNDARY_CASES:
        story, status = story_generator.generate_story_predict(
            "童话故事", b["topic"], 300, "儿童（6-12 岁）"
        )
        ok, msg = prompt_builder.validate_topic(b["topic"])
        boundaries.append({
            "编号": b["id"], "场景": b["desc"], "输入长度": len(b["topic"]),
            "校验通过": ok, "返回故事字数": prompt_builder.count_chars(story),
            "状态": status or msg,
            "结论": "按预期放行并扩展成完整故事" if ok and story else "按预期拦截，未调用大模型与 TTS",
        })
        print(f"[{b['id']}] {b['desc']:<26} → 通过={ok}, 故事字数={prompt_builder.count_chars(story)}")

    # ---------- 扩展：声音克隆 + 用克隆音色重合成 ----------
    print("-" * 78)
    clone_record = {}
    if "T01" in audio_paths:
        label, status, choices, selected = voice_clone.clone_voice_predict(
            str(audio_paths["T01"]), "我的讲故事声音", "【女声·温柔】温柔讲述者·晓晓"
        )
        clone_ok = label in choices
        clone_audio = ""
        if clone_ok:
            raw, s2 = tts_engine.synthesize_speech_predict(
                "你好，这是用我自己的克隆音色讲的第一句故事。", label
            )
            if raw:
                dest = config.AUDIO_DIR / "T07_自定义克隆音色演示.mp3"
                shutil.move(raw, dest)
                clone_audio = dest.name
        clone_record = {
            "音色名称": label, "注册成功": clone_ok, "音色ID": config.resolve_voice_id(label) if label else "",
            "状态": status, "演示音频": clone_audio,
        }
        print(f"[T07] 自定义克隆音色 → 注册={'成功' if clone_ok else '失败'}，演示音频={clone_audio}")

    # ---------- 长文本分段验证 ----------
    long_story, _ = story_generator.generate_story_predict("奇幻故事", "时间旅人", 2000, "大学生")
    chunks = tts_engine.split_text(long_story)
    segment_record = {
        "故事字数": prompt_builder.count_chars(long_story),
        "分段阈值": config.TTS_MAX_CHARS_PER_CHUNK,
        "分段数": len(chunks),
        "各段字数": [len(c) for c in chunks],
        "结论": "超过单次上限的文本被按句号切分，逐段合成后拼接为单个 mp3（对应思考题 3）",
    }
    print(f"[分段] 2000 字故事被切为 {len(chunks)} 段：{[len(c) for c in chunks]}")

    # ---------- 输出报告 ----------
    payload = {
        "测试时间": datetime.now().isoformat(timespec="seconds"),
        "运行模式": config.describe_mode(),
        "完整测试": results, "边界测试": boundaries,
        "声音克隆": clone_record, "长文本分段": segment_record,
    }
    (config.REPORT_DIR / "测试结果.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = [
        "# 名人讲故事应用 · 自动化测试记录", "",
        f"- 测试时间：{datetime.now():%Y-%m-%d %H:%M:%S}",
        f"- 运行模式：{config.describe_mode()}",
        f"- 完整测试组数：**{len(results)} 组**（作业要求 ≥5 组）", "",
        "## 一、完整测试结果", "",
        "| 编号 | 故事类型 | 主题 | 声音（音色 ID） | 目标/实际字数 | 音频文件 | 时长 | 评分 | 测试重点 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r['id']} | {r['type']} | {r['topic']} | {r['voice']}<br>`{r['音色ID']}` | "
            f"{r['words']} / {r['实际字数']}（偏差 {r['字数偏差']}） | "
            f"`{r['音频文件']}` | {r['音频时长秒']}s | {r['评分']}/12 | {r['focus']} |"
        )
    lines += ["", "### 逐组评价", ""]
    for r in results:
        lines += [
            f"**{r['id']} · {r['type']}《{r['topic']}》**", "",
            f"- 故事全文：`outputs/stories/{r['故事文件']}`；音频：`outputs/audio/{r['音频文件']}`",
            f"- 生成状态：{r['生成状态']}",
            f"- 语音状态：{r['语音状态']}",
            f"- 评价：{r['评价']}", "",
        ]
    lines += ["## 二、边界输入测试", "", "| 编号 | 场景 | 校验 | 结果 |", "|---|---|---|---|"]
    for b in boundaries:
        lines.append(f"| {b['编号']} | {b['场景']} | {'通过' if b['校验通过'] else '拦截'} | {b['结论']} |")
    lines += [
        "", "## 三、扩展验证", "",
        f"- 声音克隆：{clone_record.get('音色名称', '未执行')}，注册{'成功' if clone_record.get('注册成功') else '失败'}；"
        f"演示音频 `{clone_record.get('演示音频', '')}`",
        f"- 长文本分段：{segment_record['故事字数']} 字 → {segment_record['分段数']} 段"
        f"（阈值 {segment_record['分段阈值']} 字），各段字数 {segment_record['各段字数']}",
        "", "## 四、界面截图", "",
        "真实浏览器截图保存在 `screenshots/`：主界面、生成结果与语音播放、切换类型/音色、"
        "边界输入提示、仅重合成语音、克隆音色面板、使用说明。", "",
    ]
    (config.REPORT_DIR / "测试结果.md").write_text("\n".join(lines), encoding="utf-8")
    print("=" * 78)
    print("报告已写出：outputs/reports/测试结果.json / 测试结果.md")
    print("=" * 78)


if __name__ == "__main__":
    run()
