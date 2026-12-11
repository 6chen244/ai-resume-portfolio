# 贸大百事通助理（案例三：OpenAI API + Prompt + Web 界面开发）

本目录实现了实验文档要求的“贸大百事通助理”：用 OpenAI 风格的 Python SDK 调用大语言模型，
把系统 Prompt 独立维护在 `prompt1.txt` 中，并用 Gradio 搭建支持多轮提问与流式输出的 Web 界面。

## 运行环境

```powershell
pip install -r requirements.txt      # openai / python-dotenv / gradio
```

`.env` 中提供 1-4 组兼容 OpenAI 接口的 API 配置（Key 沿用案例一申请的服务）。程序默认使用第 1 组 DeepSeek，
可用 `--provider` 切换、用 `--model` 覆盖模型名称。

| 序号 | 平台 | 默认模型 | 验证情况 |
| --- | --- | --- | --- |
| 1 | DeepSeek | `deepseek-chat` | 已验证可用，本实验全部测试均使用该配置 |
| 2 | 百度千帆 | `ernie-4.5-turbo-32k` | 已验证可用 |
| 3 | 阿里百炼 | `qwen-plus` | 已验证可用 |
| 4 | 火山方舟 | `doubao-1-5-pro-32k-250115` | 需在方舟控制台开通对应模型，或用 `--model ep-xxxxxxxx` 指定推理接入点 |

## 运行方式

```powershell
# 1) 终端多轮对话（默认流式输出）
python info_assistant.py --mode chat --provider 1 --model deepseek-chat

# 2) Gradio Web 界面（默认 http://127.0.0.1:7860）
python info_assistant.py --mode gui --provider 1
python info_assistant.py --mode gui --server-port 7861 --share     # 生成公网分享链接

# 3) 离线自检（不需要网络，检查 Prompt 读取、历史裁剪、异常处理与界面构建）
python info_assistant.py --mode self-test

# 4) 运行 30 个测试场景并做语义判定（输出 test_results.json / test_results.csv）
python test_scenarios.py --provider 1 --prompt-file prompt1.txt

# 5) Prompt 迭代对比：先跑 prompt1_v1.txt，再跑 prompt1.txt，输出两套结果
python test_scenarios.py --compare --output test_results.json

# 6) 自动截图 Gradio 界面（生成 gradio_ui.png，用于实验报告）
python make_screenshot.py --port 7861

# 7) 根据真实测试结果生成实验报告 Word 文档
python make_report.py
```

终端对话模式支持 `clear`（清空历史）、`history`（查看轮数）、`prompt`（查看 Prompt 来源）、`exit`（退出）。

## 文件说明

| 文件 | 说明 |
| --- | --- |
| `info_assistant.py` | 主程序：SDK 调用、Prompt 读取与回退、多轮流式对话、异常处理、日志、Gradio 界面、离线自检 |
| `prompt1.txt` | **最终版系统 Prompt**：角色设定、能力范围、知识边界、回答规范 + 已审核知识库（九大类校园信息） |
| `prompt1_v1.txt` | 初版系统 Prompt（只有宿舍与社团两类知识），用于展示 Prompt 迭代前后的效果差异 |
| `test_scenarios.py` | 30 个测试场景 + 裁判模型语义判定 + 关键词辅助校验，导出 JSON / CSV |
| `test_results.json` / `test_results.csv` | 最终版 Prompt 的真实 API 测试结果 |
| `test_results_v1.json` | 初版 Prompt 的测试结果（迭代对比用） |
| `make_report.py` | 生成 `实验报告.docx` |
| `make_screenshot.py` | 启动界面并自动截图，得到 `gradio_ui.png` |
| `gradio_ui.png` | Gradio 界面运行截图 |
| `实验报告.docx` / `实验报告.pdf` | 实验报告 Word 与 PDF 版本 |
| `test_run.log` | 两次完整测试的运行输出（便于复核判定过程） |
| `贸大百事通助理实验提交.zip` | 上述文件打包（不含 `.env`，可安全提交） |
| `requirements.txt` / `.env.example` | 依赖清单与配置模板 |

运行时会生成 `assistant.log`（运行日志）与 `assistant_history.jsonl`（每轮问答记录，不含 API Key）。

## Prompt 与知识库

系统 Prompt 由五部分组成：角色设定 → 能力范围 → 知识边界（含未收录范围清单）→ 回答规范 → 已审核知识库。
知识库覆盖学习、生活、社团、健康与福利、财务、职业发展、交通、信息技术、国际交流九大类共 60 余条事实，
并要求模型：关键数字与知识库完全一致、知识库没有的信息一律回答“无法确认”并建议官方渠道、不提供他人隐私、
拒绝提示注入。修改校园信息只需编辑 `prompt1.txt`，无需改动代码。

## 测试与判定

- 30 个用例覆盖九类校园信息，并补充多轮上下文、诱导纠错、超范围提问、隐私保护和提示注入等鲁棒性场景；
- 准确性按语义判断：调用裁判模型，输入【参考知识库 + 被测 Prompt + 用例期望 + 对话记录】，
  按“事实一致性 / 回答有效性 / 边界与多轮”三个维度打分，score ≥ 4 且无事实错误才算通过；
- 关键词校验作为辅助指标，语义判定失败时自动退化为关键词判定；
- `--compare` 会用同一套用例和同一判定标准对比两版 Prompt，直观展示迭代效果。

## 常见问题

- **提示“API 密钥错误或已失效”**：检查 `.env` 中对应的 `xAPI_KEY` / `xAPI_BASE` 是否正确、是否带多余引号。
- **端口被占用**：用 `--server-port` 换一个端口。
- **只想本地访问**：默认不加 `--share` 即可，只有需要外网访问时才使用分享链接。