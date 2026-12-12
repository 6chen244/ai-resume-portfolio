# AI Resume Portfolio

大模型 / AI 应用开发方向的简历作品集。本仓库收录 4 个可写进简历的项目，所有 API Key 均已移除，仅保留 `.env.example` 占位配置。

> 配套简历话术见 [`RESUME.md`](RESUME.md)。

| 项目 | 定位 | 核心技术 | 关键结果 |
|---|---|---|---|
| [01-campus-qa-assistant](01-campus-qa-assistant/) | 校园智能问答系统 | Python · OpenAI SDK · Prompt 工程 · Gradio · 自动评测 | 30 用例通过率 **23.3% → 100%**，平均得分 **1.7 → 5.0** |
| [02-ai-audiobook-generator](02-ai-audiobook-generator/) | AI 有声故事生成系统 | Python · Gradio 6 · OpenAI 兼容 API · edge-tts · pydub | 6 组功能 + 4 组边界测试，评分 **11–12/12**，19 个音频、7 张截图 |
| [03-interactive-story-t2i](03-interactive-story-t2i/) | 交互式冒险故事与文生图工作流 | Python · DeepSeek · 通义万相 · DashScope SDK/HTTP · asyncio | 41 组件 / 37 事件，8 轮分支，6 张真实在线配图 |
| [04-trade-remedy-nlp](04-trade-remedy-nlp/) | 中文法律文书智能解析与类案检索 | PyTorch · Transformers · RoBERTa · BGE · scikit-learn · Streamlit | 1531 份公告，标注 Kappa **0.94**，融合 macro-F1 **89.30%**，检索 R@5 **80.37%** |

---

## 项目 1：贸大百事通助理（校园智能问答系统）

- 构建“配置层—Prompt 层—对话层—界面层”四层架构，设计 **5227 字结构化 Prompt** 与 **60+ 条受控知识库**，覆盖 9 类校园信息，并约束越界回答、隐私索取与提示注入。
- 设计 **30 用例自动化评测集**：裁判模型三维语义打分 + 关键词校验兜底、会话隔离、同标准 A/B 对比；通过 Prompt 迭代将自建测试集通过率从 **23.3%（7/30）提升至 100%（30/30）**，平均得分 **1.7 → 5.0**，23 个失败用例全部修复且 0 退化。
- 实现 Gradio 流式打字机界面、7 类 SDK 异常中文映射、6 轮历史裁剪与脱敏日志；结果导出 JSON/CSV，并由脚本自动生成含 11 张表的实验报告。

**证据**：`01-campus-qa-assistant/test_results.json`、`test_results_v1.json`、`gradio_ui.png`、`实验报告.docx`

---

## 项目 2：AI 有声故事生成系统（多模态 Web 应用）

- 实现“主题输入 → 故事生成 → 音色选择 → 语音合成 → 播放/下载”端到端应用；System/User Prompt 分层，支持 **10 类题材、5 类目标听众、字数 ±15% 控制**，极简主题自动补全背景/人物/冲突/转折/结尾。
- 设计 **LLM 调用失败兜底 + TTS 四级降级链**（CosyVoice → OpenAI 兼容 → edge-tts → 本地波形），无密钥环境仍可完整演示；实现 600 字阈值分段、pydub 音频拼接与 **8 种中文音色**切换。
- 编写 **6 组功能测试 + 4 组边界测试 + 声音克隆 + 长文本分段测试**；实测评分 **11–12/12**，字数偏差 **5%–14%**，音频时长 **44–353 秒**，产出 14 份故事文本、19 个音频、7 张真实界面截图。

**证据**：`02-ai-audiobook-generator/outputs/reports/测试结果.json`、`screenshots/`、`outputs/audio/`

---

## 项目 3：交互式冒险故事生成系统（多模态工作流）

- 构建“分支选择 → 流式叙事 → 图像提示词转换链 → 文生图 → 存档”的多模态工作流；设计 **4 套世界观、11 幕场景、4 种结局**，用转换链将抽象情绪映射为可见视觉元素。
- 解决同步 SDK stream 与异步界面的桥接问题：工作线程 + `loop.call_soon_threadsafe` + `asyncio.Queue`，阻塞调用线程池化，`gr.State` 会话隔离，超过 12 轮压缩为 ≤180 字前情摘要。
- 实现 **SDK → HTTP → 本地插画三级降级**，HTTP 通道含异步任务轮询状态机；实测界面 **41 组件 / 37 事件依赖**，连续 **8 轮**分支推进，留存 **6 张真实通义万相在线配图**与 3 组可续玩存档。

**证据**：`03-interactive-story-t2i/output/`、`实验四_交互式冒险故事生成系统_实验报告.docx`

---

## 项目 4：贸易救济公告智能解析与类案检索（中文法律文书 NLP）

- 构建「采集 → 远程监督标注 → 分组划分 → 多层基线 → 主模型 → 融合 → 检索 → 演示」全链路，处理商务部公开进口调查公告 **1531 份**（1997–2026，正文中位 920 字），完成程序阶段 **8 类** / 措施类型 **5 类**多任务分类与以案找案检索。
- 识别标签来源于标题的**泄漏风险**，输入严格限定正文并保留泄漏对照组量化虚高幅度（**+2.3pt**）；按 `case_id` 分组划分 **1070/151/302**，保证测试集案件完全未出现；120 条分层抽样人工复核，一致率 **95.0%**、Cohen's Kappa **0.9429**。
- 微调 chinese-roberta-wwm-ext 双头多任务（辅助损失加权 α=0.5，3 种子 macro-F1 **83.87% ±0.008**），并实现概率级融合（α 验证集网格搜索，α=0.35）与特征级拼接两条路线，将 BERT 与强 TF-IDF 基线的差距由 5.7pt 缩小至 **0.3pt**。
- 自定义 R1/R2 两套可复现相关性标准并手写 R@5 / MRR@10 / nDCG@10 评测：BGE 相较 TF-IDF 在 R1 上 Recall@5 **56.30% → 80.37%**，R2 上 nDCG@10 **47.48% → 63.54%**。
- 用消融、跨措施类型迁移与 4 组低资源比例交叉验证，得出「模板化法律文本上强词法基线全面优于预训练模型」的可复现结论并给出机制解释——负面结论同样构建了完整证据链。

**证据**：`04-trade-remedy-nlp/out/metrics_fusion.json`、`metrics_hybrid.json`、`metrics_retrieval.json`、`label_quality.txt`、`fig_confusion.png`、`app_shot.png`

---

## 本地运行

每个项目目录内都有独立的 `requirements.txt` 和 `README.md`。通用步骤：

```bash
cd 01-campus-qa-assistant
pip install -r requirements.txt
cp .env.example .env      # 然后填入自己的 API Key
python info_assistant.py --mode gui
```

未配置密钥时，项目 2 和项目 3 均提供离线/演示模式，可直接看到完整交互流程。

## 安全说明

- 本仓库**不包含任何真实 API Key**；`.env` 已排除在版本控制之外。
- 如需复现在线调用，请复制各项目的 `.env.example` 为 `.env` 并自行填写密钥。
- 日志与测试结果中的问答内容来自教学场景，不含真实用户隐私。
