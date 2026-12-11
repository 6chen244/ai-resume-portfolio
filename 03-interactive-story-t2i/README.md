# 案例 4：交互式冒险故事生成系统

> OpenAI 风格 API + Prompt Engineering + 文生图模型 + Gradio Web 界面

一个可运行的分支叙事冒险游戏：**选择 → 流式生成故事 → 提示词转换链 → 场景配图 → 结果展示**。
未配置 API Key 时自动进入**演示模式**，内置分支剧情与本地程序化插画，课堂演示无需联网、无需密钥。

---

## 一、目录结构

```
adventure-story/
├── output/                       # 生成的图片、故事存档（JSON + TXT）
├── z_tools_func.py               # 工具函数：环境配置、LLM 客户端、提示词、上下文、异步流式、离线故事引擎
├── wanx_t2i_tools.py             # 通义万相文生图：SDK / HTTP 双通道 + 降级插画
├── gui_story_wangx_stream.py     # 主程序：Gradio Blocks 界面、游戏逻辑、事件链
├── .env                          # API 密钥（当前为占位值 → 演示模式）
├── .env.example                  # 配置模板
├── requirements.txt
└── README.md
```

## 二、快速开始

```bash
conda create -n ai_dev python=3.11
conda activate ai_dev
pip install -r requirements.txt
cd adventure-story
python gui_story_wangx_stream.py
# 浏览器打开 http://127.0.0.1:7860
```

**切换到在线模式**：编辑 `.env`，填入真实密钥后重启程序（无需改动任何代码）。

```dotenv
DEEPSEEK_API_KEY=sk-真实密钥
DEEPSEEK_API_BASE=https://api.deepseek.com/v1
DASHSCOPE_API_KEY=sk-真实密钥
WANX_MODEL=wanx2.1-t2i-turbo
WANX_SIZE=1024*1024
WANX_CALL_MODE=sdk        # 改为 http 即切换为原生 HTTP 异步调用
```

> 程序对 `your_xxx` 占位值做识别，自动判定运行模式；界面顶部会显示当前模式。
> 在线调用失败时会自动回退（SDK → HTTP → 本地插画），不会中断故事流程。

## 三、系统架构与工作流

```
用户输入 / 点击按钮
      │
      ▼
[1] 故事生成  DeepSeek chat.completions.create(stream=True)
      │        async generator + asyncio.Queue 桥接 → 打字机式实时显示
      ▼
[2] 图像提示词转换链  故事段落 → LLM / 关键词抽取 → 单条绘图 Prompt
      ▼
[3] 配图生成  wanx2.1-t2i-turbo（SDK 或 HTTP 异步任务轮询）→ 下载保存到 output/
      ▼
[4] 结果展示  左栏故事 + 右栏配图与 Prompt + 底部选择区
```

Gradio 事件链（`click().then().then().then()`）：

```python
event.then(refresh_choice_buttons, inputs=[story_md], outputs=[choice_radio]) \
     .then(start_img_prompt_predict_stream, inputs=[story_md, session_state], outputs=[prompt_box]) \
     .then(img_gen_predict, inputs=[prompt_box, session_state],
           outputs=[story_img, session_state, status_box])
```

界面采用 **左右分栏 Blocks 布局**：`Row` 内两个 `Column(scale=5)`，左侧 `Markdown` 故事面板（可滚动），
右侧 `Image` + `Textbox` 展示配图与提示词；下方为动态 `Radio` 选项、四个快捷按钮、自由输入框、
开始 / 继续 / 保存 / 加载 / 重置按钮与存档路径显示；`gr.State` 保存会话上下文。

## 四、关键技术点

### 1. 两层提示工程
- **故事生成 System Prompt**（`STORY_SYSTEM_TEMPLATE`）：固定世界观、主角与同行角色，强制输出
  「场景描述 + 4 个互斥选项」结构，要求承接历史事实并给出可视觉化的光线 / 天气 / 色调要素。
- **图像提示词 System Prompt**（`IMAGE_PROMPT_SYSTEM`）：定义转换链
  `主体 → 环境 → 光线 → 构图 → 色调 → 画质词`，要求把抽象情绪翻译成可见视觉元素，
  单条输出、禁用游戏用语，并统一追加负向与画质词。
- 输出经 `normalize_image_prompt()` 清洗兜底，保证始终是一条可用绘图提示词。

### 2. 叙事连贯性
每轮把「玩家选择」作为 user message 追加，把完整故事作为 assistant message 追加；
超过 `MAX_HISTORY_TURNS` 时调用 LLM 生成「前情摘要」替换早期消息（在线），
离线用规则截断，避免超出上下文窗口。四个世界观各有独立角色设定与画面基调。

### 3. 异步与流式
OpenAI SDK 的 `stream=True` 返回**同步**迭代器。本实现用工作线程读取分片，
通过 `loop.call_soon_threadsafe` 投入 `asyncio.Queue`，主协程 `async generator` 逐片段 `yield` 给 Gradio；
图片生成用 `asyncio.to_thread` 放到线程池，避免阻塞事件循环。

### 4. 文生图两种调用方式
| | DashScope SDK | 原生 HTTP |
|---|---|---|
| 入口 | `ImageSynthesis.call()` | `POST /api/v1/services/aigc/text2image/image-synthesis` |
| 异步 | SDK 内部封装，或直接 `wait(task_id)` | 手动带 `X-DashScope-Async: enable`，再 `GET /api/v1/tasks/{id}` 轮询 |
| 优点 | 代码短、鉴权与重试统一 | 报文可见、可控超时与并发、便于 Postman/curl 复现 |
| 缺点 | 黑盒、依赖 SDK 版本 | 需自行处理状态机、鉴权、错误码 |

参数调优：`size=1024*1024`（清晰度 / 耗时平衡）、`n=1`、固定 `seed`（同一场景重绘稳定）、
`prompt_extend=True`（官方智能改写）、`negative_prompt`（去文字水印、畸形肢体）。

### 5. 多用户并发
所有用户数据存放在 `gr.State`（按浏览器会话隔离），模块级只保留只读配置与客户端；
图片与存档文件名带时间戳 + 随机数，避免写冲突；`app.queue(default_concurrency_limit=8)` 限流；
阻塞型 API 调用全部放进线程 / `asyncio.to_thread`。因此不同用户的剧情、存档、配图互不干扰。

## 五、界面操作

1. 选择世界观 → 点击 **开始游戏**：流式生成第一幕与配图。
2. 通过 **Radio / 四个快捷按钮 / 输入框（1~4 或自由输入）** 做出选择 → **继续游戏**。
3. 右侧同步显示新一幕的绘图 Prompt 与配图，状态栏显示本次调用的生成方式。
4. **保存故事** 输出 JSON + TXT 路径；**读取存档 → 加载进度** 可稍后继续冒险。

## 六、实验思考题

**1）SDK 与 HTTP 调用的区别；requests、Postman、curl 与模型 API 的关系**
SDK 是对 HTTP 接口的语言级封装，隐藏了 URL、Header、异步任务状态机与序列化；
HTTP 直调则把这些全部暴露出来，可精细控制超时、重试与并发。
`requests` 是 Python 中发送 HTTP 请求的工具库，它本身不是 API——它负责把 POST/GET 报文送到
DashScope 端点；`curl` 是命令行版的同一件事，`Postman` 是带图形界面、可保存用例与环境变量的
HTTP 调试器。三者都可用于在写业务代码前验证 `wanx2.1-t2i-turbo` 的鉴权、请求体与轮询返回值，
本项目 `WANX_CALL_MODE=http` 分支的报文即可直接粘贴进 Postman / curl 复现。

**2）多用户并发会出现什么问题？需满足什么条件？**
若把对话历史、当前场景写成模块级全局变量，A 用户的选择会串到 B 用户的剧情里（会话串线）；
文件用固定名保存会互相覆盖；同步阻塞的 LLM / 绘图调用会占满事件循环，导致其他人界面卡死；
共享 API Key 还会触发限流与配额争用。
必须做到：会话状态隔离（`gr.State` / session id）、无全局可变业务状态、文件名唯一、
阻塞调用异步化或线程池化、队列限流与超时、失败可降级、按会话做速率限制；
更高并发时还需把存档迁到数据库 / 对象存储，并做 API Key 池与结果缓存。

**3）多阶段提示词与模板库；人类创作性与 AI 辅助**
可拆为「世界设定 → 场景规划 → 文本润色 → 视觉要素抽取 → 绘图提示词 → 负向词」多阶段链，
每阶段单独可测、可替换；按故事类型（丛林 / 深海 / 星际）与场景类型（探索 / 危机 / 收束）
建立模板库，用槽位与规则动态选择，并依据用户反馈做 A/B 评估。
人类负责世界观、价值判断、关键转折与审美把关，AI 负责扩写、保持一致性与批量生成变体；
保留「自由输入行动」和人工改写提示词入口，就是本系统保留人类创作性的做法。

**4）多模态协同机制**
当前是「文本 → 图像」单向链。更紧密的做法是让故事生成时就输出结构化的视觉槽位
（主体 / 光线 / 色调 / 构图），直接喂给绘图模型，而不是二次自由转写；
也可把已生成图片经视觉模型反推出场景描述，回注到下一轮上下文形成「图像 → 文本」闭环，
使后续描写贴合画面。扩展上可加入基于场景标签的环境音 / 背景音乐合成与字幕朗读，
按幕切换音轨增强沉浸感。

**5）分支管理与记忆；上下文窗口；存读档**
复杂分支适合用有向图 / 树存储（节点 = 场景，边 = 选择），配向量检索召回相关往事；
窗口限制可用「滚动摘要 + 关键事实卡片（人物、物品、承诺）+ 最近 N 轮原文」三层记忆，
必要时用检索代替全量拼接。本项目已实现 JSON 存档（含完整历史、轮次、提示词、图片路径）
与加载续玩，并实现了超长历史的摘要压缩。

**6）用户体验**
可在每幕加「喜欢 / 无聊 / 不连贯」反馈按钮，把数据用于提示词与模板迭代；
角色自定义（姓名、性格、专长）作为 System Prompt 槽位；多人合作需要在服务端引入房间、
投票与同步广播（WebSocket / 轮询），并保证决策一致性。

**7）多语言与跨文化**
把界面文案抽成资源文件（i18n），故事 Prompt 增加 `language` 槽位并要求目标语言输出；
绘图提示词可保持英文（多数模型语义更稳）并单独维护映射表。
文化差异体现在禁忌符号、服饰、建筑样式与色彩隐喻上，需为不同区域准备本地化设定包与敏感词表，
同时统一日期 / 数字 / 货币格式，并对生成结果做文化适配校验。

## 七、常见问题

- **界面能开但提示"演示模式"**：`.env` 里仍是占位 Key，属正常；填真实 Key 后重启即可。
- **在线调用报鉴权 / 额度错误**：程序会自动回退到本地插画并在状态栏说明原因，故事流程不中断。
- **Gradio 6 与 4/5 差异**：主题与 CSS 在 6.x 需传给 `launch()`，代码已做版本自适应。
- **端口被占用**：修改 `gui_story_wangx_stream.py` 末尾的 `server_port`。
