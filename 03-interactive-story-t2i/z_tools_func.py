"""
z_tools_func.py —— 工具函数模块
================================
职责：
    1. 读取 .env，完成环境配置与客户端初始化（DeepSeek / DashScope）
    2. 提示工程：故事生成 System Prompt、图像提示词转换链 prompt
    3. 会话上下文（历史记忆）管理：追加、压缩、世界设定
    4. 异步流式桥接：把 OpenAI SDK 的同步流式迭代器转换为 async generator
    5. 离线演示故事引擎：无 API Key 时提供可完整体验的分支叙事

设计要点：
    * 所有第三方依赖均做可选导入，因此在未安装 SDK / 无网络的机器上，
      仍可 import 本模块并运行"演示模式"，便于课堂演示与代码评阅。
    * 会话状态全部放在调用方传入的 dict（Gradio gr.State）里，
      不使用模块级全局变量保存用户数据 —— 这是支持多用户并发的前提。
"""

from __future__ import annotations

import asyncio
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator

# --------------------------------------------------------------------------
# 可选依赖：缺库时降级为演示模式，而不是直接崩溃
# --------------------------------------------------------------------------
try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    def load_dotenv(*_args, **_kwargs):
        return False

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover
    OpenAI = None


PROJECT_ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_ROOT / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
load_dotenv(PROJECT_ROOT / ".env")


# --------------------------------------------------------------------------
# 1. 环境配置
# --------------------------------------------------------------------------
def _key_is_real(value: str | None) -> bool:
    """判断密钥是否为用户真正填写的（排除模板占位符）。"""
    if not value or not value.strip():
        return False
    low = value.strip().lower()
    return not low.startswith(("your_", "sk-xxx", "replace", "请填写", "<"))


@dataclass(frozen=True)
class Settings:
    """运行时配置快照。"""
    deepseek_api_key: str
    deepseek_api_base: str
    text_model: str
    dashscope_api_key: str
    image_model: str
    image_size: str
    call_mode: str          # sdk | http，通义万相的两种调用方式
    demo_text: bool         # 文本生成是否走离线演示
    demo_image: bool        # 图像生成是否走离线演示

    @property
    def mode_label(self) -> str:
        if self.demo_text and self.demo_image:
            return "演示模式（离线，无需 API Key）"
        if self.demo_text or self.demo_image:
            return "混合模式（部分能力使用在线 API）"
        return "在线模式（DeepSeek + 通义万相）"


def get_settings() -> Settings:
    deepseek_key = os.getenv("DEEPSEEK_API_KEY", "")
    dashscope_key = os.getenv("DASHSCOPE_API_KEY", "")
    return Settings(
        deepseek_api_key=deepseek_key,
        deepseek_api_base=os.getenv("DEEPSEEK_API_BASE", "https://api.deepseek.com/v1"),
        text_model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        dashscope_api_key=dashscope_key,
        image_model=os.getenv("WANX_MODEL", "wanx2.1-t2i-turbo"),
        image_size=os.getenv("WANX_SIZE", "1024*1024"),
        call_mode=os.getenv("WANX_CALL_MODE", "sdk").lower(),
        demo_text=not (_key_is_real(deepseek_key) and OpenAI is not None),
        demo_image=not _key_is_real(dashscope_key),
    )


def get_llm_client(settings: Settings | None = None):
    """初始化 OpenAI 兼容客户端（DeepSeek 使用 OpenAI 风格 API）。"""
    settings = settings or get_settings()
    if settings.demo_text or OpenAI is None:
        return None
    return OpenAI(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_api_base,
        timeout=90.0,
    )


# --------------------------------------------------------------------------
# 2. 世界设定与提示工程
# --------------------------------------------------------------------------
WORLDS: dict[str, dict] = {
    "失落丛林·古遗迹": {
        "world": "南美雨林深处一座被藤蔓吞没的『绿影王城』，雨季初临",
        "hero": "探险家（由玩家扮演），冷静果断，随身带着一本写满批注的旧笔记",
        "team": "向导卡洛琳、科学家艾琳、摄影师杰克、生存专家萨姆",
        "visual": "茂密雨林、晨雾、缠绕的藤蔓、覆满苔藓的石雕、金绿色漫射光",
        "palette": (34, 74, 52),
    },
    "深海沉城·亚特兰": {
        "world": "大西洋海沟底部沉睡的古城亚特兰，只有潜水钟能抵达",
        "hero": "深潜考古学家（由玩家扮演），擅长破译古代铭文",
        "team": "声呐员卡洛琳、海洋生物学家艾琳、水下摄影师杰克、潜航工程师萨姆",
        "visual": "幽蓝海水、悬浮微粒、珊瑚覆盖的石柱、探照灯光柱、斑驳的青铜门",
        "palette": (20, 62, 104),
    },
    "火星遗迹·红色荒原": {
        "world": "火星奥林帕斯山背面的地下遗迹，沙尘暴每 26 小时掠过一次",
        "hero": "行星地质学家（由玩家扮演），负责遗迹测绘与样本采集",
        "team": "导航员卡洛琳、天体物理学家艾琳、记录员杰克、生命保障工程师萨姆",
        "visual": "赭红沙丘、低重力尘暴、半埋的几何巨构、冷白色探照灯、地球微光",
        "palette": (128, 58, 38),
    },
    "雪山秘境·星之门": {
        "world": "喜马拉雅无人区冰裂缝之下发现的史前观星台",
        "hero": "高山向导（由玩家扮演），也是队伍里唯一读懂星图的人",
        "team": "绳索专家卡洛琳、冰川学家艾琳、摄影师杰克、队医萨姆",
        "visual": "蓝白冰壁、风雪、冰晶折射的极光、凿入岩体的环形星图、火把暖光",
        "palette": (66, 96, 132),
    },
}


STORY_SYSTEM_TEMPLATE = """你是「冒险故事引擎」，一位擅长互动式叙事的小说家，正在主持一场文字冒险游戏。

【世界观】{world}
【主角设定】{hero}
【同行角色】{team}
【画面基调】{visual}

【硬性规则】
1. 每轮只推进一个场景，绝不替玩家做出选择，也绝不提前写出结局。
2. 严格按下面的结构输出（Markdown，不要输出 JSON / 代码 / 任何解释）：
   **场景描述**
   （150~250 字的场景描写：环境、光线、声音、气味；让角色说 1~2 句台词；必须出现具体的视觉要素，供后续配图使用）
   **你现在需要做出选择**
   1. **选项一**，一句话说明后果倾向。
   2. **选项二**，一句话说明后果倾向。
   3. **选项三**，一句话说明后果倾向。
   4. **选项四**，一句话说明后果倾向。
   请输入 1、2、3、4 来做出你的选择。
3. 叙事连贯性：必须承接对话历史里已经发生的事实、出场过的人物、获得的物品和此前的选择；不要自相矛盾，不要重复上一幕的原句。
4. 四个选项必须互斥且分别指向不同风险 / 收益 / 信息 / 资源方向，其中至少一个带有明显代价。
5. 保持悬念与节奏，随轮次推进逐步升高危险等级；第 6 轮之后可以走向收束。
6. 只使用中文，不要输出「作为 AI」之类的元说明。
"""


IMAGE_PROMPT_SYSTEM = """你是「文生图提示词工程师」，负责把文学化的中文故事段落，转写成一条适合通义万相 wanx2.1-t2i-turbo 的高质量绘图提示词。

【转换链】
   故事段落 → 抽取主体/环境/光线/天气/动作/色调 → 补足构图与画质词 → 一条绘图提示词

【输出要求】
1. 只输出一条提示词本身，中文，60~120 字，单行，无引号、无编号、无换行、无解释。
2. 顺序固定：主体与动作 → 环境细节 → 光线与天气 → 镜头与构图 → 色调氛围 → 画质词。
3. 必须把抽象情绪（不安、神秘、紧张）翻译成可见的视觉元素（低垂雾气、逆光剪影、倾斜构图等）。
4. 结尾统一追加风格与画质词：电影级布光，写实风格，细节丰富，8K，无文字，无水印，无畸形肢体。
5. 不要复述剧情因果，不要出现人物姓名，不要出现「请选择」「玩家」等游戏用语。
"""


def format_system_prompt(world_key: str) -> str:
    cfg = WORLDS.get(world_key, WORLDS["失落丛林·古遗迹"])
    return STORY_SYSTEM_TEMPLATE.format(**cfg)


def build_image_prompt_messages(story_text: str) -> list[dict]:
    """图像提示词转换链的输入：把刚生成的故事段落交给 LLM 做二次转写。"""
    return [
        {"role": "system", "content": IMAGE_PROMPT_SYSTEM},
        {"role": "user", "content": f"请把以下故事段落转换为绘图提示词：\n\n{story_text[:1600]}"},
    ]


# --------------------------------------------------------------------------
# 3. 会话状态与上下文记忆
# --------------------------------------------------------------------------
def init_session(world_key: str) -> dict:
    """每个用户会话独立持有一份状态，随 gr.State 隔离，互不干扰。"""
    return {
        "world": world_key,
        "history": [{"role": "system", "content": format_system_prompt(world_key)}],
        "scene_id": 0,
        "round": 0,
        "last_choice": "",
        "story_text": "",
        "image_prompt": "",
        "image_path": "",
        "turns": [],
    }


CHOICE_MARK = "**你现在需要做出选择**"
_CHOICE_RE = re.compile(r"^\s*(?:[-*]\s*)?([1-4])[\.、\)．]\s*(.+?)\s*$", re.M)


def parse_choices(story_text: str) -> list[str]:
    """从故事文本中解析出 4 个选项；只解析决策点之后的内容。"""
    tail = story_text.split(CHOICE_MARK)[-1] if CHOICE_MARK in story_text else story_text
    found: dict[int, str] = {}
    for num, body in _CHOICE_RE.findall(tail):
        text = body.replace("**", "").strip().strip("\"'「」『』")
        found[int(num)] = text
    return [found.get(i, "") for i in range(1, 5)]


MAX_HISTORY_TURNS = 12  # 超过则压缩，避免超出上下文窗口


def compact_history_sync(history: list[dict], client, settings: Settings) -> list[dict]:
    """上下文压缩：把早期对话压成一段「既定事实」摘要，保留最近若干轮。"""
    if len(history) <= MAX_HISTORY_TURNS:
        return history
    system = history[0]
    recent = history[-6:]
    old_text = "\n".join(m["content"][:260] for m in history[1:-6])
    if client is not None:
        try:
            resp = client.chat.completions.create(
                model=settings.text_model,
                messages=[
                    {"role": "system", "content": "用不超过 180 字概括已有剧情，只保留客观事实、人物、物品与已做出的选择。"},
                    {"role": "user", "content": old_text},
                ],
                temperature=0.3,
                max_tokens=240,
                stream=False,
            )
            summary = resp.choices[0].message.content.strip()
        except Exception:
            summary = old_text[:180]
    else:
        summary = old_text[:180]
    return [system, {"role": "system", "content": "【前情摘要】" + summary}] + recent


async def prepare_messages(session: dict, settings: Settings, client) -> list[dict]:
    """异步包装压缩操作，避免阻塞 Gradio 的事件循环。"""
    return await asyncio.to_thread(compact_history_sync, session["history"], client, settings)


def append_turn(session: dict, user_text: str, assistant_text: str) -> dict:
    """把一轮交互写入历史（返回新 dict，避免原地修改共享对象）。"""
    session = dict(session)
    session["history"] = list(session["history"])
    if user_text:
        session["history"].append({"role": "user", "content": user_text})
    session["history"].append({"role": "assistant", "content": assistant_text})
    session["turns"] = list(session["turns"]) + [{
        "round": session["round"],
        "choice": user_text,
        "story": assistant_text,
    }]
    return session


# --------------------------------------------------------------------------
# 4. 异步流式处理
# --------------------------------------------------------------------------
async def async_stream_chat(client, messages: list[dict], settings: Settings) -> AsyncIterator[str]:
    """把 OpenAI SDK 的同步 stream 迭代器桥接为 async generator。

    工作线程负责读取 SDK 的流式响应，通过 loop.call_soon_threadsafe
    把增量文本投送到 asyncio.Queue，主线程 await 后逐片段 yield 给 Gradio。
    这样既不阻塞事件循环，又能实现界面上的实时打字机效果。
    """
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()

    def worker() -> None:
        try:
            response = client.chat.completions.create(
                model=settings.text_model,
                messages=messages,
                stream=True,
                temperature=0.9,
                top_p=0.95,
                max_tokens=800,
            )
            for chunk in response:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta.content
                if delta:
                    loop.call_soon_threadsafe(q.put_nowait, delta)
        except Exception as exc:  # 把异常回传给主协程
            loop.call_soon_threadsafe(q.put_nowait, RuntimeError(str(exc)))
        finally:
            loop.call_soon_threadsafe(q.put_nowait, None)

    threading.Thread(target=worker, daemon=True, name="llm-stream").start()
    while True:
        item = await q.get()
        if item is None:
            break
        if isinstance(item, RuntimeError):
            raise item
        yield item


async def demo_stream(text: str, chunk_size: int = 6, delay: float = 0.012) -> AsyncIterator[str]:
    """离线模式下的模拟流式输出，逐片段 yield，体验与真实 API 一致。"""
    for i in range(0, len(text), chunk_size):
        await asyncio.sleep(delay)
        yield text[i:i + chunk_size]


# --------------------------------------------------------------------------
# 5. 离线演示故事引擎（无 API Key 时可用）
# --------------------------------------------------------------------------
def _scene(scene_text: str, choices: list[str]) -> dict:
    body = (
        f"**场景描述**\n\n{scene_text}\n\n"
        f"{CHOICE_MARK}\n\n"
        + "\n".join(f"{i}. **{c}**" for i, c in enumerate(choices, 1))
        + "\n\n请输入 1、2、3、4 来做出你的选择。"
    )
    return {"body": body, "choices": choices}


DEMO_SCENES: list[dict] = [
    _scene(
        "你和队伍站在丛林边缘，眼前是密不透风的树墙与乳白色晨雾，湿土与腐叶的气味扑面而来。\n"
        "同行的有：当地向导卡洛琳、科学家艾琳、摄影师杰克、生存专家萨姆。\n"
        "卡洛琳用砍刀拨开藤蔓，低声说：『这片林子深处有个古老的遗迹，但路上充满了危险，我们需要小心。』\n"
        "杰克的镜头已经起雾，艾琳却盯着一株叶片泛着金属蓝光的蕨类出了神。",
        ["直接深入丛林，快速前进，节省时间",
         "先在丛林边缘探索，熟悉环境，收集资源",
         "向卡洛琳询问更多关于遗迹的信息",
         "让萨姆检查队伍的资源状况"],
    ),
    _scene(
        "你选择不再等待。{prev}砍刀落下，队伍一头扎进绿色深处。\n"
        "光线被层层树冠切成碎片，脚下腐叶没过脚踝，远处传来断续的石质敲击声，像有人在数拍子。\n"
        "两小时后，一道被藤蔓遮住的石阶突然出现在斜坡尽头，阶面刻着规则的螺旋纹。\n"
        "萨姆压低声音：『这不是自然形成的。而且……我们好像被跟着。』",
        ["沿石阶继续向上，追查敲击声",
         "让杰克先拍下石阶纹样，再做比对",
         "请艾琳检查螺旋纹是否是某种文字",
         "原地设警戒，等待跟踪者现身"],
    ),
    _scene(
        "你决定先稳住阵脚。{prev}队伍沿林缘铺开，半小时内就有了收获。\n"
        "艾琳在溪边发现了被磨成圆片的陶器残片，萨姆则从倒木下起出一枚锈迹斑斑的铜扣——上面同样是螺旋纹。\n"
        "溪水在雾中拐了个不合常理的直角，露出一段人工砌筑的石岸。\n"
        "卡洛琳脸色发白：『我父亲说过，水拐直角的地方，别往下看。』",
        ["沿石岸逆流而上寻找源头",
         "把陶片和铜扣的螺旋纹拓印下来",
         "潜水查看溪水拐角下方的结构",
         "立刻拔营，朝遗迹方向前进"],
    ),
    _scene(
        "你转向卡洛琳。{prev}她沉默了很久，才把挂在颈间的骨坠摘下来给你看——那上面刻着半枚螺旋。\n"
        "『我父亲是上一支进林的队伍的向导，』她说，『他们十二个人，回来的只有三个，都不肯讲看见了什么。』\n"
        "雾忽然向一个方向流动，像被什么吸走。艾琳的指南针开始缓慢地逆向旋转。\n"
        "杰克举起相机，取景框里石壁上多出一道不该存在的门缝。",
        ["追问她父亲留下的路线记录",
         "先安抚卡洛琳，改由自己带队",
         "跟着雾流动的方向走",
         "让大家关掉光源，静听十分钟"],
    ),
    _scene(
        "你让萨姆清点装备。{prev}结果并不乐观：净水只够四天，绳索有一处磨损，而备用电池少了两节。\n"
        "就在清点的时候，背包底翻出一张前一支队伍留下的塑封纸条，字迹被水泡得发涨：\n"
        "『不要在偶数次敲门时回应。』\n"
        "远处，密林里恰传来两下清晰的、石敲石的声响。所有人都停住了动作。",
        ["按纸条所说保持沉默，绕开声源",
         "主动回应三下，测试规则",
         "派杰克用长焦镜头确认声源",
         "修补绳索后立刻撤离这片林子"],
    ),
    _scene(
        "线索终于汇到一处。{prev}螺旋纹、铜扣、骨坠和纸条指向同一座半埋在树根里的石门。\n"
        "门高约四米，表面爬满发光的地衣，中央有一个正好可容手掌的凹坑，形状与骨坠吻合。\n"
        "门缝里渗出凉风，带着干燥的石灰味——与潮湿的雨林格格不入。\n"
        "艾琳轻声说：『里面的空气，是另一个季节的。』",
        ["用骨坠嵌入凹坑，开启石门",
         "先测量门后气流，判断是否安全",
         "绕石门一周寻找其他入口",
         "把这一幕完整记录后再决定"],
    ),
    _scene(
        "石门向内退开。{prev}门后不是墓室，而是一圈向地下盘旋的阶梯，墙上每隔七级就嵌一枚螺旋灯，\n"
        "灯里没有火，只有缓慢转动的细沙。你们下到第三层，整座遗迹忽然安静得能听见血液流动。\n"
        "中央石台上摆着一本摊开的册子，最新一页的墨迹还没干，写的是你们今天清晨做出的那个决定。\n"
        "卡洛琳的手按在你肩上：『现在，该我们决定它下一页写什么了。』",
        ["翻到册子最后一页，看清结局",
         "合上册子，带所有人原路返回",
         "在册子上写下自己的选择",
         "让艾琳取一支螺旋灯作样本"],
    ),
]

# 结局分支：第 6 幕的四个选择分别通向四个不同收束，之后可再开一轮冒险
ENDING_CHOICES = [
    "从遗迹返回，把笔记整理成一份公开报告",
    "沿另一条螺旋阶梯继续向下",
    "把册子合上，假装从未见过它",
    "留在门内，等下一次敲门声",
]
_ENDINGS = [
    ("结局·记录者", "你翻到册子的最后一页。{prev}上面没有预言，只有一行行工整的字迹：每一支进林队伍的选择，"
     "以及他们离开时带走了什么。最后一行的墨迹未干，写的是你们刚刚写下的那句话。\n"
     "艾琳轻声说：『原来它一直在记录，不是预言。』阳光从身后的石阶涌下来，第一次照进了这里。"),
    ("结局·归途", "你合上册子。{prev}队伍沿来路返回，螺旋灯在身后一盏盏熄灭，像有人礼貌地送客。\n"
     "重新钻出树冠时，雨林的雾已经散了，杰克的相机里只剩下过曝的白。没人提起地下那三层阶梯，"
     "但四个人的背包里，都多了一撮细沙。"),
    ("结局·改写者", "你拿起笔。{prev}笔尖落纸的瞬间，墙上的螺旋灯同时转向，细沙开始倒流。\n"
     "你写下的不是结局，而是一个新的开头：『第二天清晨，队伍在林缘醒来，谁也不记得昨夜下过地下。』"
     "卡洛琳看着你，第一次笑了：『那就再走一次吧。』"),
    ("结局·样本", "艾琳取下一枚螺旋灯。{prev}灯里的细沙在她掌心停住，随即凝成一颗透明的、带着年轮的珠子。\n"
     "石台上的册子自动翻过一页，空白。远处传来两下敲击，间隔分毫不差——这次，你们都没有回应，"
     "只是并肩坐着，等天亮。"),
]
for _title, _body in _ENDINGS:
    DEMO_SCENES.append(_scene(_body, ENDING_CHOICES))

# 分支路由表：(当前场景, 玩家选项 1~4) -> 下一场景
DEMO_ROUTES: dict[tuple[int, int], int] = {}
for _sid in range(1, 5):
    for _c in range(1, 5):
        DEMO_ROUTES[(_sid, _c)] = 5 if _c in (1, 3) else 6
for _c in range(1, 5):
    DEMO_ROUTES[(5, _c)] = 6
    DEMO_ROUTES[(6, _c)] = 6 + _c          # 6 -> 7/8/9/10 四种结局
for _sid in range(7, 11):
    for _c in range(1, 5):
        DEMO_ROUTES[(_sid, _c)] = 5 if _c in (2, 4) else 6
DEMO_ROUTES[(0, 1)] = 1
DEMO_ROUTES[(0, 2)] = 2
DEMO_ROUTES[(0, 3)] = 3
DEMO_ROUTES[(0, 4)] = 4


def demo_next_scene(session: dict, choice_idx: int) -> tuple[str, dict]:
    """根据当前场景与玩家选择，返回下一幕文本与更新后的会话状态。"""
    sid = session.get("scene_id", 0)
    nxt = DEMO_ROUTES.get((sid, choice_idx), min(sid + 1, len(DEMO_SCENES) - 1))
    scene = DEMO_SCENES[nxt]
    prev = session.get("last_choice", "")
    hint = f"你上一轮选择了『{prev}』。" if prev else ""
    text = scene["body"].replace("{prev}", hint)
    new_session = dict(session)
    new_session["scene_id"] = nxt
    new_session["round"] = session.get("round", 0) + 1
    # 记住「玩家本轮真正选了什么」，下一幕用 {prev} 回指，保证叙事连贯
    new_session["last_choice"] = DEMO_SCENES[sid]["choices"][min(choice_idx - 1, 3)]
    return text, new_session


# --------------------------------------------------------------------------
# 6. 离线图像提示词转换链（规则化实现，体现同一条转换链的思想）
# --------------------------------------------------------------------------
VISUAL_KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    (("雾", "薄雾", "晨雾"), "低垂的乳白色雾气"),
    (("雨", "湿", "溪", "水"), "湿润反光的地表与飘落的水珠"),
    (("石门", "遗迹", "石阶", "石台", "石壁"), "覆满苔藓的古老石构与螺旋浮雕"),
    (("藤蔓", "树", "林", "蕨", "腐叶"), "层层叠叠的热带树冠与垂落藤蔓"),
    (("灯", "火把", "光柱", "逆光", "发光"), "穿透薄雾的金色光柱"),
    (("地下", "阶梯", "门后", "暗", "凉风"), "幽深向下的石阶与冷色边缘光"),
    (("海", "深潜", "珊瑚"), "幽蓝海水与悬浮微粒"),
    (("沙", "尘", "火星"), "赭红色沙丘与低角度扬尘"),
    (("冰", "雪", "极光"), "蓝白冰壁与折射的极光"),
]


def offline_image_prompt(story_text: str, world_key: str) -> str:
    """不调用 LLM 时，用关键词抽取完成「故事 → 视觉元素 → 提示词」的转换。"""
    cfg = WORLDS.get(world_key, WORLDS["失落丛林·古遗迹"])
    hits = [phrase for keys, phrase in VISUAL_KEYWORDS if any(k in story_text for k in keys)][:4]
    if not hits:
        hits = [cfg["visual"]]
    prompt = (
        "写实风格的冒险场景，探险小队位于画面中景，"
        + "，".join(hits)
        + "，广角低机位构图，前景剪影增强纵深，"
        + f"{cfg['visual']}，电影级布光，层次分明的空气透视，细节丰富，8K，"
        + "无文字，无水印，无畸形肢体"
    )
    return prompt


async def stream_image_prompt(story_text: str, settings: Settings, client,
                              world_key: str = "失落丛林·古遗迹") -> AsyncIterator[str]:
    """第二层提示工程：把故事段落流式转写为绘图提示词。"""
    if settings.demo_text or client is None:
        prompt = offline_image_prompt(story_text, world_key)
        async for piece in demo_stream(prompt, chunk_size=8, delay=0.008):
            yield piece
        return
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()

    def worker() -> None:
        try:
            response = client.chat.completions.create(
                model=settings.text_model,
                messages=build_image_prompt_messages(story_text),
                stream=True,
                temperature=0.4,
                max_tokens=220,
            )
            for chunk in response:
                if chunk.choices:
                    delta = chunk.choices[0].delta.content
                    if delta:
                        loop.call_soon_threadsafe(q.put_nowait, delta)
        except Exception as exc:
            loop.call_soon_threadsafe(q.put_nowait, RuntimeError(str(exc)))
        finally:
            loop.call_soon_threadsafe(q.put_nowait, None)

    threading.Thread(target=worker, daemon=True, name="prompt-stream").start()
    while True:
        item = await q.get()
        if item is None:
            break
        if isinstance(item, RuntimeError):
            # 提示词生成失败不中断游戏，退回规则化转换链
            async for piece in demo_stream(offline_image_prompt(story_text, world_key)):
                yield piece
            return
        yield item


def normalize_image_prompt(raw: str, world_key: str) -> str:
    """对 LLM 产出的提示词做清洗与兜底，保证始终是一条可用的绘图提示词。"""
    text = re.sub(r"[\r\n]+", " ", raw or "").strip().strip("\"'")
    text = re.sub(r"^(提示词|Prompt|输出)[:：]\s*", "", text, flags=re.I)
    if len(text) < 12:
        return offline_image_prompt(raw, world_key)
    if "写实" not in text:
        text += "，写实风格，电影级布光，细节丰富，8K，无文字，无水印"
    return text
