# 案例 4：名人讲故事应用（OpenAI API + Prompt + 语音合成 + Web 界面）

一个完整的「输入主题 → 生成故事 → 选择声音 → 合成语音 → 在线播放」Web 应用。
综合使用大语言模型文本生成、Prompt 设计、TTS 语音合成与 Gradio Blocks 界面开发。

---

## 1. 快速开始（无需任何 API Key）

```bash
pip install -r requirements.txt
python app.py
# 浏览器打开 http://127.0.0.1:7860
```

未配置密钥时应用自动进入**课堂演示模式**：

- 故事生成：本地课堂演示故事引擎（复用同一套 Prompt 约束：角色 / 类型 / 读者 / 风格 / 字数 / 四段结构 / 安全边界），按主题确定性扩写成完整故事；
- 语音合成：`edge-tts` 在线中文神经网络语音（8 个真实音色，无需密钥），产出可播放的真实 MP3。

也就是说，**即使没有课程 API 账号，也能完整跑通「生成故事并播放语音」全流程**。

## 2. 接入真实大模型 / 课程 API

复制 `.env.example` 为 `.env`，按需填写（**密钥只放在 .env 或系统环境变量，绝不写进代码**）：

```dotenv
OPENAI_API_KEY=sk-xxxxxxxx
OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL=qwen-plus
```

| 场景 | 需要设置 |
|---|---|
| OpenAI 官方 | `OPENAI_API_KEY`、`OPENAI_BASE_URL=https://api.openai.com/v1` |
| 阿里云百炼兼容模式 | `OPENAI_API_KEY=DASHSCOPE_API_KEY`、`OPENAI_BASE_URL=.../compatible-mode/v1` |
| 课程自建兼容 LLM | `OPENAI_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` |
| 课程自建兼容 TTS | `TTS_PROVIDER=openai_compatible`、`TTS_BASE_URL`、`TTS_MODEL` |
| 百炼 CosyVoice TTS | `USE_DASHSCOPE_TTS=1`、`DASHSCOPE_API_KEY`、`DASHSCOPE_TTS_MODEL` |
| 声音克隆 | 上面 TTS + `OSS_ACCESS_KEY_ID/SECRET/BUCKET_NAME`（或 `OSS_UPLOAD_URL`）+ `VOICE_CLONE_URL` |

只要检测到 LLM 密钥，故事生成立即切换为 OpenAI 风格 Chat Completions 调用；
调用失败会自动降级到演示引擎并在状态栏写明原因，**不会出现白屏或空结果**。

## 3. 文件清单

| 文件 | 作用 |
|---|---|
| `app.py` | Gradio Blocks 主界面 + `create_story_audio_predict()` 事件函数 |
| `config.py` | 环境变量、故事类型、目标听众、**音色表（选项 → 具体音色 ID）** |
| `prompt_builder.py` | System/User Prompt 设计、输入校验、字数统计 |
| `story_generator.py` | `generate_story_predict()`：LLM 通道 + 本地演示故事引擎 |
| `tts_engine.py` | `synthesize_speech_predict()`：4 条 TTS 通道、长文本分段与音频拼接 |
| `voice_clone.py` | 自定义克隆音色：上传 → 复刻 → 注册到下拉框 |
| `upload_function.py` | 声音样本保存 / OSS 上传 / 课程上传接口 |
| `tests/run_tests.py` | 6 组完整测试 + 4 组边界测试 + 克隆与分段验证 |
| `tests/capture_ui.py` + `tests/cdp_client.py` | 真实浏览器交互与界面截图采集 |
| `tests/make_report.py` | 由实测结果生成实验报告（DOCX + Markdown） |
| `.env.example` / `requirements.txt` | 配置模板与依赖 |
| `outputs/` | 故事文本、音频、测试报告、运行日志 |
| `screenshots/` | 7 张真实界面截图 |
| `实验报告.docx` / `实验报告.md` | 实验报告 |

## 4. 界面组件 ↔ Python 函数对应关系

| 界面组件（Gradio） | 绑定的 Python 逻辑 |
|---|---|
| `Dropdown` 故事类型 / `Textbox` 主题 / `Dropdown` 目标听众 / `Slider` 字数 | `prompt_builder.build_messages()` 动态构造 Prompt |
| `Dropdown` 声音选项 | `config.resolve_voice_id()` → 具体 TTS 音色 ID |
| `Button` 生成故事并朗读 | `create_story_audio_predict()` → 串联下列两个函数 |
| 故事生成 | `story_generator.generate_story_predict()`（Chat Completions） |
| 语音合成 | `tts_engine.synthesize_speech_predict()`（分段合成 + 拼接 mp3） |
| `Textbox` 故事文本 / `Audio` 在线播放 / `File` 下载 / `Markdown` 状态 | 上述函数的返回值 |
| `Button` 仅重合成语音 | `resynthesize_predict()`（故事文本不变，只换音色，省 token） |
| `Accordion` 自定义克隆音色 | `upload_function.save_local_sample()` → `voice_clone.clone_voice_predict()` |

点击按钮后的完整执行流程：

```
浏览器点击 → Gradio 后端 create_story_audio_predict()
  ├─ 输入校验（空 / 过短 / 过长 / 特殊符号）
  ├─ prompt_builder.build_messages() 组织 system + user
  ├─ OpenAI(...).chat.completions.create(model, messages, temperature, max_tokens)
  │    └─ 失败 → 本地演示故事引擎降级
  ├─ tts_engine.split_text() 按句号分段
  ├─ 逐段调用 TTS（音色 ID + 语速）→ pydub 拼接 → outputs/audio/*.mp3
  └─ 返回 (状态, 故事文本, 音频路径, 下载路径, 元数据) → 前端渲染播放
```

## 5. 复现测试与截图

```bash
# 6 组完整测试 + 边界测试 → outputs/reports/测试结果.{json,md}
python tests/run_tests.py

# 界面截图（需先启动 app.py 与无头 Chrome）
python app.py
# 另开终端：
"C:\Program Files\Google\Chrome\Application\chrome.exe" --headless=new --remote-debugging-port=9222 \
  --user-data-dir=./.chrome_profile "http://127.0.0.1:7860"
python tests/capture_ui.py

# 生成实验报告（读取上面的实测结果）
python tests/make_report.py
```

## 6. 设计要点

- **长文本**（思考题 3）：按句号切分为 ≤600 字片段，逐段合成后用 pydub 拼接；ffmpeg 不可用时退化为 MP3 帧拼接。
- **目标听众**（思考题 2）：5 档听众对应 5 套风格约束，会写进 User Prompt。
- **极简主题**（思考题 1）：主题 ≤6 字时显式要求模型补全背景、人物、冲突、转折与结尾；演示引擎同样有对应分支。
- **只换音色**（思考题 7）：独立按钮，跳过 LLM 调用，直接复用故事文本重新合成。
- **音色分组**（思考题 5）：女声 / 男声 / 童声 / 新闻播报 / 方言风格 / 自定义克隆，共 8 个预置音色。
- **安全**（思考题 10）：所有密钥经 `.env` / 环境变量读取；Prompt 内置课堂展示安全边界；输入做脚本与模板标记过滤。
