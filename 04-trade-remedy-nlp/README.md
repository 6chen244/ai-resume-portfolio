# 04 · 贸易救济公告智能解析与类案检索

面向国际贸易救济场景的中文法律文书 NLP 系统：把商务部贸易救济调查局发布的**进口调查公告**自动解析为「程序阶段 + 措施类型 + 案件要素」，并支持以案找案的**类案检索**。

- **语料**：中国贸易救济信息网（cacs.mofcom.gov.cn）进口调查公告 **1531 份**（1997–2026，正文中位 920 字）
- **任务**：多任务文本分类（程序阶段 8 类 / 措施类型 5 类）+ 语义检索
- **模型**：`hfl/chinese-roberta-wwm-ext` 多任务微调；检索对比 TF-IDF 与 `BAAI/bge-small-zh-v1.5`
- **演示**：Streamlit 三页签交互界面

> 本系统输出由模型生成，仅供参考，**不构成法律意见**；正式用途须经人工复核。

---

## 一句话价值

不是「用了 BERT」，而是**把评估做严谨**：识别并量化了标签泄漏、按案件分组防止跨集合污染、并用消融 / 迁移 / 低资源三组实验交叉验证，得出一个反直觉但可复现的结论——**在该任务上，强 TF-IDF 基线（96.36% / macro-F1 89.60）全面优于中文 RoBERTa 微调（93.71% / 83.87）及其融合方案（96.03% / 89.30）**，原因在于法律公告高度模板化，收益主要来自法定用语特征而非上下文语义。负面结论同样是有价值的结论。

## 技术栈

`Python 3.12` · `PyTorch 2.7` · `Transformers` · `scikit-learn` · `Streamlit` · `pandas/numpy/scipy`

| 环节 | 选型 |
|---|---|
| 采集 | requests + ThreadPoolExecutor；TLS 不兼容时自动回退 curl 子进程 |
| 标注 | 远程监督规则引擎（正则 + 官方命名规范），人工抽检校验 |
| 分类 | chinese-roberta-wwm-ext 双头多任务；TF-IDF+SVM/LR 基线 |
| 融合 | 概率级融合（α 网格搜索）+ 特征级拼接（稀疏 ⊕ [CLS]） |
| 检索 | TF-IDF 字符 n-gram vs BGE 句向量；自实现 R@5 / MRR@10 / nDCG@10 |

## 目录结构

```
04-trade-remedy-nlp/
├── src/
│   ├── crawl.py            # 采集列表接口 + 详情页正文（requests/curl 双后端）
│   ├── labels.py           # 远程监督弱标注：措施类型 / 程序阶段 / 产品 / 国别
│   ├── verify_labels.py    # 人工校验并计算一致率与 Cohen's Kappa
│   ├── prepare.py          # 按 case_id 分组划分训练/验证/测试
│   ├── common.py           # 数据加载、文本构造、指标计算
│   ├── baselines.py        # B0 关键词规则 / B1 TF-IDF+SVM
│   ├── baselines_extra.py  # 基线迁移与低资源对照
│   ├── train_bert.py       # BERT 单/多任务微调（消融开关齐全）
│   ├── fusion.py           # 概率级融合
│   ├── hybrid.py           # 特征级拼接
│   ├── retrieval.py        # 类案检索评测（R1/R2 双标准）
│   ├── run_experiments.py  # 一键跑全部实验
│   ├── analyze.py          # 汇总对比表、混淆矩阵、曲线、错误样例
│   ├── make_report.py      # 生成 HTML 实验报告
│   └── make_ppt.py         # 生成答辩用 PPT
├── app/app.py              # Streamlit 演示（解析 / 检索 / 语料概览）
├── data/                   # splits.json、manual_check.csv（人工校验记录）
└── out/                    # 全部指标 json、图表 png、日志 txt
```

## 界面预览

Streamlit 三页签：公告解析（双任务概率分布 + 低置信度人工复核提示）、类案检索（相似度排序）、语料概览。

![界面截图](out/app_shot.png)

主模型混淆矩阵与低资源曲线：

<p align="center">
  <img src="out/fig_confusion.png" width="46%" />
  <img src="out/fig_lowresource.png" width="50%" />
</p>

## 主要结果

### 分类（测试集 302 条，按案件分组，案件完全未见过）

| 方法 | 准确率 | macro-F1 | macro-F1（不含"其他"） | 说明 |
|---|---|---|---|---|
| B0 正文关键词规则 | 60.26% | 51.03% | 53.93% | 精度高、召回低 |
| B1 TF-IDF + LinearSVC | **96.36%** | **89.60%** | 97.64% | 最强基线 |
| B2 TF-IDF + 逻辑回归 | 95.03% | 88.02% | 95.83% | — |
| M1 BERT 多任务微调 | 93.71% | 83.87% | 93.15% | 3 种子 ±0.0081 |
| M2 概率融合（BERT+LR） | 96.03% | 89.30% | 97.29% | α=0.35 |
| M3 词法+语义拼接（本文） | 95.70% | 88.74% | 96.65% | C=2.0 |

### 消融 / 迁移 / 低资源

| 配置 | 准确率 | macro-F1 | 结论 |
|---|---|---|---|
| 输入含标题（泄漏对照） | 96.03% | 85.26% | 指标虚高 +2.3pt，故正式评估仅用正文 |
| 截断长度 512 → 256 | 90.40% | 76.70% | 关键句被截断，macro-F1 掉 11pt |
| 仅用反倾销训练（迁移） | 78.85% | 69.53% | 同设置基线 90.38%，跨类型迁移困难 |
| 10% 训练数据 | — | 79.99%（B1）/ 69.97%（BERT） | 小样本下 BERT 反而不如 TF-IDF |

**核心发现**：在全部 4 个数据比例（10% / 25% / 50% / 100%）与迁移设置下，TF-IDF 基线均优于 BERT；融合与拼接虽把差距从 5.7pt 缩小到 0.3pt，但未实现反超。据此判定：该任务的上限由「法定程序用语」的显式词法信号主导，语义模型的价值需在措辞变体更自由、标注更长尾的场景才可能体现。

### 类案检索（R1 同案关联 270 条查询 / R2 同类案件 202 条查询）

| 方法 | 任务 | Recall@5 | MRR@10 | nDCG@10 |
|---|---|---|---|---|
| TF-IDF | R1 | 56.30% | 44.33% | 22.99% |
| **BGE** | R1 | **80.37%** | **62.84%** | **46.87%** |
| TF-IDF | R2 | 72.77% | 58.18% | 47.48% |
| **BGE** | R2 | **83.17%** | **68.21%** | **63.54%** |

## 关键设计

1. **标签泄漏的识别与量化**：标签来自公告标题（标题必写程序节点），若把标题拼入输入会造成虚高。代码中 `--use-title` 显式保留该对照组，正式实验只用正文。
2. **防泄漏数据划分**：按 `case_id` 分组切分 1070/151/302，保证同一案件的多份公告不跨集合；并保留随机划分（1218/305）作对照。
3. **标注质量可审计**：120 条分层抽样人工复核，一致率 **95.0%**、Cohen's Kappa **0.9429**，不一致样例全部留档（`out/label_quality.txt`）。
4. **两套可复现的检索相关性标准**：R1 客观（同一 case_id），R2 业务（产品相同且至少一国别相同），避免「凭感觉说检索变好了」。
5. **负面结论的完整证据链**：不回避「预训练模型未超越强基线」，而是用消融、迁移、低资源三类实验交叉验证同一结论，并给出机制解释（法律文本高度模板化），使结论可辩护而非选择性汇报。

## 证据文件

| 结论 | 文件 |
|---|---|
| 全量指标对比 | `out/metrics_baseline.json`、`metrics_fusion.json`、`metrics_hybrid.json` |
| 标注质量 | `out/label_quality.txt`、`data/manual_check.csv` |
| 数据分布与划分 | `out/label_stats.txt`、`data/splits.json` |
| 检索指标 | `out/metrics_retrieval.json` |
| 消融/迁移/低资源 | `out/m_bert_mt_*.json`（10 组配置） |
| 图表 | `out/fig_confusion.png`、`fig_lowresource.png`、`fig_transfer.png`、`fig_stage_dist.png`、`fig_year_dist.png` |
| 界面截图 | `out/app_shot.png` |
| 错误分析 | `out/errors.json` |

## 复现

```bash
pip install -r requirements.txt
export HF_ENDPOINT=https://hf-mirror.com   # 如需镜像

python src/crawl.py            # 1) 采集语料（约 2–3 分钟）
python src/labels.py           # 2) 弱标注
python src/verify_labels.py    # 3) 标注质量校验
python src/prepare.py          # 4) 分组划分
python src/baselines.py        # 5) 基线
python src/run_experiments.py  # 6) 主模型 + 消融（10 组）
python src/retrieval.py        # 7) 检索评测
streamlit run app/app.py       # 8) 启动演示
```

## 数据与合规

- 公告语料版权归**商务部**所有，仅供学习研究，**不随本仓库分发**（`data/*.jsonl` 已排除）。运行 `src/crawl.py` 可从公开渠道完整复现。
- 仓库保留 `data/splits.json` 与 `data/manual_check.csv`，用于证明划分协议与标注校验的真实性。
- 本系统不提供法律意见，任何正式用途须经专业人员复核。
