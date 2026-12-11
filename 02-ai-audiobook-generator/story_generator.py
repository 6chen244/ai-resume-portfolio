# -*- coding: utf-8 -*-
"""
story_generator.py —— 故事生成模块（作业要求 1.6 / 1.8）

双通道设计：
  A. 配置了 LLM_API_KEY → 走 OpenAI 风格 Chat Completions API
     （api_key / base_url / model / messages / temperature / max_tokens 全部可见，含异常处理）；
  B. 未配置密钥 → 走本地「课堂演示故事引擎」，它复用 prompt_builder 的同一套
     结构约束（角色、类型、读者、风格、字数、四段结构、安全边界），
     按主题确定性扩写出完整故事，保证课堂上无需密钥也能跑通完整实验流程。

对外主函数：generate_story_predict(...)
"""
from __future__ import annotations

import hashlib
import random
import re
import time
from typing import Any

import config
import prompt_builder

# ------------------------------------------------------------------ 素材库
# 每种故事类型给出差异化的场景 / 人物 / 目标 / 障碍 / 转折 / 收束，
# 保证「不同故事类型测试」在文本层面确实呈现不同气质。
GENRE: dict[str, dict[str, Any]] = {
    "童话故事": {
        "scene": ["薄雾像棉絮一样盖住魔法森林的边缘", "长着会发光蘑菇的小山坡上", "被晨露洗得发亮的老橡树下"],
        "hero": ["一只胆小却好奇心旺盛的小狐狸", "总把围巾系反了的小兔子", "会在夜里偷偷练飞行的小麻雀"],
        "companion": ["提着玻璃灯的萤火虫", "说话慢吞吞的老乌龟"],
        "quest": ["找到传说中只在月圆夜开放的星星花", "把走丢的晚风送回山顶", "替生病的祖母取回一罐清晨的泉水"],
        "obstacle": ["一条忽然忘记自己流向哪里的溪水", "会把人话倒着说回影子里的树洞"],
        "twist": ["原来那朵花一直长在自己每天路过的窗台", "迷路的晚风其实是在替谁保密"],
        "ending": ["把星星花的种子分给每一个路过的邻居", "在山顶挂起一盏给夜行人的小灯"],
        "moral": "真正的勇敢，是明明有点害怕，还是愿意往前走一步。",
        "imagery": "松针上的光、面包房的甜香、风铃似的一串笑声",
    },
    "冒险故事": {
        "scene": ["地图边缘那块被水汽晕开的空白处", "退潮后露出来的黑礁石群", "缆车终点之外没有路标的山谷"],
        "hero": ["背包里永远多带一根绳子的少年", "把罗盘当护身符的实习测绘员", "第一次独自出海的年轻水手"],
        "companion": ["会辨认星象的老向导", "总在关键时刻叼来钥匙的猎犬"],
        "quest": ["找回沉在海底的旧航钟", "穿过没有名字的岛屿去送一封信", "在暴风雪前把界碑重新立好"],
        "obstacle": ["一夜之间改了方向的洋流", "每走一步都会塌陷的浮冰"],
        "twist": ["航钟里藏着上一代人写给后来者的字条", "所谓终点，其实是另一个人的起点"],
        "ending": ["把路线画成一张留给后来者的地图", "把那封信原样带回来，交给等待的人"],
        "moral": "探险的意义不在抵达，而在你愿意为同行的伙伴多想一步。",
        "imagery": "潮湿的缆绳、远处闷雷、手心里被磨热的铜扣",
    },
    "科幻故事": {
        "scene": ["悬在云层之上、靠反光镜取光的城市", "静默了三十年的深空补给站", "被藤蔓重新占领的数据中心"],
        "hero": ["负责给旧机器写告别词的年轻工程师", "第一次被允许独自值夜的导航员", "在废墟里修好一台教育机器人的女孩"],
        "companion": ["一台记不住日期却记得所有人名字的家用机器人", "只会用灯光回答的舱内助手"],
        "quest": ["把最后一份人类口述记忆送回轨道档案馆", "判断一段不断重复的信号是不是求救", "让停摆的城市重新亮起第一盏灯"],
        "obstacle": ["每天零点自动清空自己的存储阵列", "一段无法验证来源的旧指令"],
        "twist": ["重复的信号其实是城市在跟自己说话", "所谓故障，是有人在很久以前留下的保护"],
        "ending": ["把记忆交给所有人共同保管，而不是锁进一台机器", "让第一盏灯先照亮幼儿园的窗"],
        "moral": "技术最动人的部分，从来不是它有多聪明，而是它替谁记得。",
        "imagery": "冷蓝色的指示灯、无风的走廊、扬声器里轻微的静电声",
    },
    "历史故事": {
        "scene": ["驿道旁一间挂着旧灯笼的客栈", "城墙下刚刚开市的早集", "抄书人窗前那盏总也添不满油的灯"],
        "hero": ["随商队第一次西行的年轻书记", "把每一笔账都抄两遍的老匠人", "负责修一段被雨水冲坏石桥的小吏"],
        "companion": ["认得四十种口音的驼夫", "随身带着半卷旧图的老先生"],
        "quest": ["把一批书简完好送到千里之外的官学", "为一场即将到来的春汛修好水闸", "记录下一次集市上各地说书人的版本"],
        "obstacle": ["连日大雨冲断了唯一的栈道", "两个版本的地方志彼此对不上"],
        "twist": ["最可靠的证据，是账本边角一行不起眼的小字", "修桥的法子来自一个孩子随口说的话"],
        "ending": ["把路途见闻整理成册，留给后来赶路的人", "在桥头立一块只写事实、不写功名的碑"],
        "moral": "能被时间留下来的，往往不是宏大的宣告，而是有人认真做完的一件小事。",
        "imagery": "墨未干的竹简、驼铃、被日头晒得发白的青石板",
    },
    "寓言故事": {
        "scene": ["村口那棵谁也说不清年纪的老槐树下", "雨后积成一面小镜子的打谷场", "两户人家共用的一段矮篱笆边"],
        "hero": ["爱把种子数三遍的田鼠", "总嫌自己影子太短的麻雀", "替大家看守水缸的老猫"],
        "companion": ["说话总爱打比方的蚯蚓", "走路很慢却从不绕路的蜗牛"],
        "quest": ["在霜降前把最后一篮谷子分匀", "弄清井里那轮月亮到底是谁的", "给一场没输赢的争执做个了断"],
        "obstacle": ["谁都觉得自己那一份少了半粒", "一阵把脚印全吹乱的夜风"],
        "twist": ["最沉的那篮，装的是别人悄悄多放的", "争了半天的月亮，一直好好挂在天上"],
        "ending": ["把秤借给下一个需要它的村子", "在篱笆上开一道谁都能走的小门"],
        "moral": "看得清别人容易，看得清自己难；肯让半步的人，反而走得更远。",
        "imagery": "晒透的谷香、井绳磨出的凹痕、傍晚第一声虫鸣",
    },
    "悬疑故事": {
        "scene": ["旧图书馆三楼靠窗、常年空着的座位", "雨夜里只有一盏灯亮着的教学楼", "阁楼上一只贴着别人名字的木箱"],
        "hero": ["负责整理旧报纸的实习馆员", "总把疑问记在小本子上的转学生", "替祖父清点遗物的年轻钟表匠"],
        "companion": ["记得每一本书归架位置的老管理员", "观察力惊人却不爱说话的同桌"],
        "quest": ["弄清一封没有收件人的信从哪来", "找回展览前不见了的铜钥匙", "读懂钟表盒底那串刻痕"],
        "obstacle": ["所有线索都指向一个不可能的时间", "监控里少了一分钟，却没有人进出"],
        "twist": ["那封信是三十年前写给今天的值班人的", "少的那一分钟，是有人去把灯打开了"],
        "ending": ["把谜底写成一张卡片，夹回原来的书里", "替那段被误会很久的往事补上一句说明"],
        "moral": "有些谜题的答案不是抓到谁，而是终于有人愿意把事情问清楚。",
        "imagery": "纸页翻动的轻响、窗玻璃上滑下的雨线、停摆的挂钟",
    },
    "励志故事": {
        "scene": ["清晨五点半还空着的操场跑道", "地下室里租来的一间小小排练房", "县城边上那间总差一点就关门的工作室"],
        "hero": ["每次都最后一个离开训练场的姑娘", "把失败方案订成第七本册子的年轻人", "第一次带队参赛的替补队长"],
        "companion": ["每天默默多留一盏灯的看门人", "总说『再来一次』的搭档"],
        "quest": ["把一支没人看好的队伍带进决赛", "让停工三次的项目第四次站起来", "在最后一次机会里完成那支曲子"],
        "obstacle": ["关键那天设备忽然罢了工", "连续两周没有任何一个好消息"],
        "twist": ["最管用的那句鼓励，来自曾经输得最惨的人", "所谓天赋，其实是每天多留的那半小时"],
        "ending": ["把第一份成绩单贴在当年那面空墙上", "转身去教下一个还在犹豫的人"],
        "moral": "坚持不是从不跌倒，而是每次跌倒后都还记得自己为什么要出发。",
        "imagery": "跑道上未干的白线、胶带缠住的旧鞋、窗外的第一缕天光",
    },
    "奇幻故事": {
        "scene": ["会随心情改画路线的旧地图摊开的桌上", "一年只出现一次的月下集市", "钟楼里那间比外面多一扇门的房间"],
        "hero": ["能把咒语念成童谣的学徒", "替人保管遗失名字的守门人", "不小心把影子落在昨天的小裁缝"],
        "companion": ["一只只肯在雨天现身的纸鹤", "说话总押韵的铜茶壶"],
        "quest": ["找回被时间借走的一个下午", "把散落在各处的名字送回本人手里", "在集市收摊前买到一样不标价的东西"],
        "obstacle": ["每用一次魔法，就会忘掉一件小事", "门只在有人说真话时才肯开"],
        "twist": ["最贵的那样东西，是一句没来得及说的谢谢", "被借走的下午，其实一直留在别人的记忆里"],
        "ending": ["把地图折成纸船，放进水里让它自己去旅行", "给那扇多出来的门留一盏不锁的灯"],
        "moral": "奇迹不推翻日常，它只是让人重新看见日常里一直亮着的那点光。",
        "imagery": "会换颜色的招牌、纸页间漏出的风、糖霜一样薄的光",
    },
    "校园故事": {
        "scene": ["放学后只剩值日生的教室", "操场边上被晒得温热的水泥看台", "旧书架最底层那排没人借过的书"],
        "hero": ["刚转来、还记不全名字的新同学", "总把运动会名单抄错的学习委员", "在广播站第一次开口的男生"],
        "companion": ["愿意分享半块橡皮的同桌", "记得每个人生日的班主任"],
        "quest": ["在运动会前凑齐一支接力队", "找到夹在书里、写给三年前某人的纸条", "让最后一期板报不留空白"],
        "obstacle": ["报名表在最后一刻被雨水泡糊了", "谁都不肯先说那句『我想试试』"],
        "twist": ["纸条其实是上一届留给新同学的欢迎词", "缺的那一棒，一直站在旁边替大家数拍子"],
        "ending": ["把新名字一起写进板报右下角", "给明年的转学生留一张同样的纸条"],
        "moral": "被接纳的感觉，常常从一件很小、很具体的事开始。",
        "imagery": "粉笔灰、走廊尽头的哨声、被翻卷了角的作业本",
    },
    "商业传奇": {
        "scene": ["步行街尽头一间只有四张桌子的小铺", "仓库里堆着卖不动的第一批货", "深夜还亮着灯的共享办公室"],
        "hero": ["把每一条顾客留言都抄下来的店主", "第一次带团队做复盘的产品经理", "不肯砍掉那个『没用』功能的工程师"],
        "companion": ["算账比谁都慢却从不出错的合伙人", "第一位愿意反复回来提意见的顾客"],
        "quest": ["让一款无人问津的产品活过第一个冬天", "把投诉最多的那一步流程重新做一遍", "在预算见底前找到真正的用户"],
        "obstacle": ["第一批货全线退货", "所有人都在劝他先抄一个现成的答案"],
        "twist": ["最值钱的反馈，来自那条被当成抱怨的留言", "所谓运气，是把别人懒得回访的人回访了三遍"],
        "ending": ["把第一张退货单裱起来挂在会议室", "把那套笨办法写成给新人的第一页手册"],
        "moral": "真正难复制的竞争优势，往往是最笨、最慢、最愿意较真的那件事。",
        "imagery": "计算器按键声、卷帘门拉下的哗啦声、杯底凉透的茶",
    },
}

COMMON_IMAGERY = [
    "远处传来一声长长的汽笛", "风把窗棂吹得轻轻作响", "光从叶缝里落下来，一枚一枚数得清",
    "空气里有刚烤好的面包香", "谁家的收音机在放一支很旧的曲子", "石板路上的水洼映着半边天",
    "有人在隔壁轻轻咳了一声", "纸页翻过去时带起一点点灰", "檐下的风铃迟迟才响",
]

TRANSITIONS = [
    "第二天", "又过了一阵", "就在那天傍晚", "谁也没料到的是", "走了没多远",
    "等回过神来", "后来有人提起", "天色一点点暗下去的时候", "再往前一点",
    "这件事过去几天之后", "恰在此时", "等风停下来",
]

DIALOGUES = [
    "「要不，我们再试一次？」他小声说。",
    "「别急，慢一点反而看得清。」同伴把灯往前挪了挪。",
    "「我原以为会很难。」她愣了一下，笑了。",
    "「那就先从能做的那一件开始吧。」",
    "「你听见没有？」两个人同时停住了脚步。",
    "「我记住了。」这句话说得比之前任何一句都轻，却也最稳。",
]


def _seed_of(*parts: object) -> int:
    raw = "|".join(str(p) for p in parts)
    return int(hashlib.md5(raw.encode("utf-8")).hexdigest()[:12], 16)


def _pick(rng: random.Random, pool: list[str]) -> str:
    return pool[rng.randrange(len(pool))]


def _title(outline: dict, ctx: dict) -> str:
    topic = outline["topic"]
    core = re.split(r"[，,、。；;！!？?\s]+", topic)[0][:10] or "一段旅程"
    tail = _pick(ctx["rng"], ["的那一天", "与一盏灯", "里的秘密", "来信", "之后", "的约定", "的第一课"])
    return f"《{core}{tail}》"


def _open_para(ctx: dict, rng: random.Random) -> str:
    return (
        f"{_pick(rng, ctx['scene'])}。{ctx['hero_name']}在这里停了下来，"
        f"手里攥着和「{ctx['topic']}」有关的一件小东西。{_pick(rng, COMMON_IMAGERY)}，"
        f"像有人先替这一天按下了开场的那一下。谁也没有大声说话，可空气里分明有个问题在等着被回答："
        f"{ctx['quest_name']}，究竟该从哪里开始？"
    )


def _daily_para(ctx: dict, rng: random.Random) -> str:
    return (
        f"往常的这个时候，{ctx['hero_name']}只会做些不打紧的事："
        f"把工具一件件摆齐，跟{ctx['companion_name']}交换一两句闲话，"
        f"再看一眼{_pick(rng, COMMON_IMAGERY)}。可今天不同，"
        f"「{ctx['topic']}」这几个字一直在心里打转。{_pick(rng, DIALOGUES)}"
        f"于是两个人把地图摊平，先圈出最近的一条路。"
    )


def _incident_para(ctx: dict, rng: random.Random) -> str:
    return (
        f"事情是从一个很小的意外开始的。{_pick(rng, TRANSITIONS)}，"
        f"{ctx['obstacle_name']}，把原本顺顺当当的计划全打乱了。"
        f"{_pick(rng, COMMON_IMAGERY)}。{ctx['hero_name']}蹲下来看了很久，"
        f"忽然明白：要{ctx['quest_name']}，绕开是不行的，得先弄懂它为什么这样。"
        f"「好，那就从这儿开始。」"
    )


def _development_para(ctx: dict, rng: random.Random, i: int) -> str:
    variants = [
        lambda: (
            f"{_pick(rng, TRANSITIONS)}，两人沿着{_pick(rng, ctx['scene'])}往前走。"
            f"{_pick(rng, COMMON_IMAGERY)}。{ctx['companion_name']}忽然提起，"
            f"关于「{ctx['topic']}」还有个说法，和眼下这场麻烦隐约对得上。"
            f"{_pick(rng, DIALOGUES)}他们把线索一条条写在纸背上，"
            f"写到第 {i + 3} 条时，笔尖停住了——原来最不起眼的那条，才是关键。"
        ),
        lambda: (
            f"第 {i + 2} 次尝试并不顺利。{ctx['obstacle_name']}又出现在眼前，"
            f"只是换了一副样子。{ctx['hero_name']}没有急着往前冲，"
            f"而是学着{ctx['companion_name']}的样子，先听、再看、最后才动手。"
            f"{_pick(rng, COMMON_IMAGERY)}。{_pick(rng, DIALOGUES)}"
            f"这一次，他们把「慢」当成了办法，而不是耽误。"
        ),
        lambda: (
            f"{_pick(rng, TRANSITIONS)}，路过的人也加入了进来。有人递来一段绳子，"
            f"有人只说了一句「我家以前也遇到过」。{_pick(rng, COMMON_IMAGERY)}。"
            f"关于「{ctx['topic']}」的讨论越说越具体，从该不该做，变成了先做哪一步。"
            f"{ctx['hero_name']}把{ctx['quest_name']}拆成三件小事，"
            f"一件一件划掉，心里那团乱麻慢慢有了头绪。"
        ),
        lambda: (
            f"中途也有想放弃的时候。{_pick(rng, ctx['scene'])}忽然安静得过分，"
            f"连{_pick(rng, COMMON_IMAGERY)}都听不见了。{_pick(rng, DIALOGUES)}"
            f"{ctx['companion_name']}没有讲大道理，只是把灯又举高了一点，"
            f"让光恰好落在下一步要踩的石板上。于是他们接着走，"
            f"谁也没再提「回去」两个字。"
        ),
        lambda: (
            f"越靠近{ctx['quest_name']}，细节越多："
            f"{_pick(rng, COMMON_IMAGERY)}，还有{_pick(rng, COMMON_IMAGERY)}。"
            f"{ctx['hero_name']}把这些都记下来，忽然发现它们指向同一个方向。"
            f"{_pick(rng, TRANSITIONS)}，一个之前被忽略的小记号终于对上了号，"
            f"两个人不约而同地抬头看了一眼彼此。"
        ),
        lambda: (
            f"{_pick(rng, TRANSITIONS)}，事情出现了新的岔路。"
            f"继续往前，可能要花上加倍的时间；折回去，则一切都白费。"
            f"{ctx['companion_name']}把选择权交给了{ctx['hero_name']}。"
            f"{_pick(rng, COMMON_IMAGERY)}。想起最初为什么出发，"
            f"答案其实早就写在「{ctx['topic']}」这几个字里了。"
        ),
    ]
    return variants[i % len(variants)]()


def _climax_para(ctx: dict, rng: random.Random) -> str:
    return (
        f"最难的一刻终于来了。{ctx['obstacle_name']}挡在正中间，"
        f"而留给他们的时间只剩一点点。{_pick(rng, COMMON_IMAGERY)}。"
        f"{ctx['hero_name']}深吸一口气，没有选最漂亮的做法，"
        f"选了最稳妥、也最费力的那一个：先把{ctx['companion_name']}送到安全的地方，"
        f"再回头，一步一步把剩下的路走完。{_pick(rng, DIALOGUES)}"
        f"手心是汗，可脚步一次也没有乱。"
    )


def _turn_para(ctx: dict, rng: random.Random) -> str:
    return (
        f"就在几乎要结束的时候，出现了谁也没想到的转折——{ctx['twist_name']}。"
        f"{_pick(rng, COMMON_IMAGERY)}。所有先前说不通的地方，一瞬间都对上了。"
        f"{ctx['hero_name']}先是愣住，随后笑出声来：原来绕了这么大一圈，"
        f"要找的答案一直离「{ctx['topic']}」这么近。"
    )


def _ending_para(ctx: dict, rng: random.Random) -> str:
    return (
        f"天光重新铺开的时候，{ctx['hero_name']}{ctx['ending_name']}。"
        f"{ctx['companion_name']}在一旁看着，没说什么，只是把灯熄了。"
        f"{_pick(rng, COMMON_IMAGERY)}。回去的路上，谁也没有再提那些惊险，"
        f"倒是把路上听来的那句闲话重复了好几遍，像在确认一件已经踏实的事。"
    )


def _coda_para(ctx: dict, rng: random.Random) -> str:
    return (
        f"后来，有人问起那天到底值不值得。{ctx['hero_name']}想了想，"
        f"指了指{_pick(rng, COMMON_IMAGERY)}，说："
        f"「你现在还能看见它，不就是答案吗。」{ctx['moral']}"
        f"故事讲到这里，关于「{ctx['topic']}」的那盏灯，还亮着。"
    )


def _compress_keep_structure(
    paragraphs: list[str], target: int, n_head: int, n_tail: int
) -> list[str]:
    """
    字数控制的柔性裁剪：只按完整句子删减，且保证
      ① 开头 / 发展 / 高潮 / 结尾四类段落一个不少；
      ② 结尾段（含点题句）永远保留最后一句；
      ③ 优先压缩中段「发展」文字，其次开头，最后才动结尾。
    这样 200 字的短故事仍然是一篇有头有尾的完整故事。
    """
    sent_lists = [
        [s for s in re.split(r"(?<=[。！？])", p) if s.strip()]
        for p in paragraphs
    ]
    total = sum(prompt_builder.count_chars("".join(s)) for s in sent_lists)
    if total <= target * 1.15:
        return paragraphs

    n = len(sent_lists)
    dev_idx = list(range(n_head, n - n_tail))
    head_idx = list(range(n_head))
    tail_idx = list(range(n - n_tail, n))
    # 发展段从中间往两头压，读起来最自然
    order = dev_idx[::-1] + head_idx + tail_idx

    changed = True
    while total > target * 1.12 and changed:
        changed = False
        for i in order:
            if total <= target * 1.12:
                break
            sents = sent_lists[i]
            if len(sents) <= 1:
                continue
            # 结尾段删首句、保留末句（点题与余味）；其它段删末句
            j = 0 if i in tail_idx else len(sents) - 1
            removed = sents.pop(j)
            total -= prompt_builder.count_chars(removed)
            changed = True
    return ["".join(s).strip() for s in sent_lists if s]


def offline_generate_story(outline: dict) -> str:
    """本地课堂演示故事引擎：按大纲确定性扩写，主题不同则内容不同。"""
    genre = GENRE.get(outline["story_type"], GENRE["童话故事"])
    rng = random.Random(_seed_of(
        outline["story_type"], outline["topic"], outline["word_count"], outline["audience"]
    ))
    # 主要人物、目标、障碍、转折与结局在全篇固定，避免叙事前后矛盾
    ctx = {
        "topic": outline["topic"],
        "rng": rng,
        "scene": genre["scene"],
        "hero_name": _pick(rng, genre["hero"]),
        "companion_name": _pick(rng, genre["companion"]),
        "quest_name": _pick(rng, genre["quest"]),
        "obstacle_name": _pick(rng, genre["obstacle"]),
        "twist_name": _pick(rng, genre["twist"]),
        "ending_name": _pick(rng, genre["ending"]),
        "moral": genre["moral"],
    }
    target = max(200, min(2000, int(outline["word_count"])))

    if target < 400:
        # 短篇：精简为「开头—起因—发展—高潮—转折—点题」六段，
        # 既守住四段式结构，又能真的写到 200—300 字
        head = [_open_para(ctx, rng), _incident_para(ctx, rng)]
        tail = [_climax_para(ctx, rng), _turn_para(ctx, rng), _coda_para(ctx, rng)]
    else:
        head = [_open_para(ctx, rng), _daily_para(ctx, rng), _incident_para(ctx, rng)]
        tail = [_climax_para(ctx, rng), _turn_para(ctx, rng),
                _ending_para(ctx, rng), _coda_para(ctx, rng)]
    head_len = sum(prompt_builder.count_chars(p) for p in head)
    tail_len = sum(prompt_builder.count_chars(p) for p in tail)

    dev: list[str] = []
    total = head_len + tail_len
    i = 0
    # 中长篇幅：追加差异化「发展」段落，直到接近目标字数
    while total < target * 0.95 and i < 24:
        p = _development_para(ctx, rng, i)
        dev.append(p)
        total += prompt_builder.count_chars(p)
        i += 1
    # 短篇幅（200—400 字）：至少保留一段发展，保证四段式结构
    if not dev:
        p = _development_para(ctx, rng, 0)
        dev.append(p)
        total += prompt_builder.count_chars(p)

    paragraphs = head + dev + tail
    paragraphs = _compress_keep_structure(paragraphs, target, len(head), len(tail))
    return _title(outline, ctx) + "\n\n" + "\n\n".join(paragraphs)


# ------------------------------------------------------------------ LLM 通道
def llm_generate_story(messages: list[dict], word_count: int) -> str:
    """OpenAI 风格 Chat Completions 调用（作业要求 1.6）。"""
    from openai import OpenAI  # 延迟导入，未配置密钥时不影响演示模式

    client = OpenAI(
        api_key=config.LLM_API_KEY,
        base_url=config.LLM_BASE_URL,
        timeout=config.LLM_TIMEOUT,
    )
    # 中文约 1 token ≈ 1.5 字，留出余量；同时不超过账号允许的上限
    max_tokens = min(config.LLM_MAX_TOKENS, int(word_count / 1.2) + 512)
    response = client.chat.completions.create(
        model=config.LLM_MODEL,
        messages=messages,
        temperature=config.LLM_TEMPERATURE,
        max_tokens=max_tokens,
    )
    text = (response.choices[0].message.content or "").strip()
    # 清理部分模型会附加的代码块 / 前后缀说明
    text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text).strip()
    if not text:
        raise RuntimeError("模型返回了空内容，请检查模型名称与账号额度。")
    return text


# ------------------------------------------------------------------ 对外入口
def generate_story_predict(
    story_type: str,
    topic: str,
    word_count: int = 500,
    audience: str = "儿童（6-12 岁）",
) -> tuple[str, str]:
    """
    作业提示 8.1：故事生成逻辑统一封装为 generate_story_predict(...)。

    返回 (story_text, status_message)；失败时返回空文本与可读的错误说明。
    """
    ok, topic_or_msg = prompt_builder.validate_topic(topic)
    if not ok:
        return "", f"❌ 输入校验未通过：{topic_or_msg}"
    clean_topic = topic_or_msg
    word_count = max(200, min(2000, int(word_count)))

    messages = prompt_builder.build_messages(story_type, clean_topic, word_count, audience)
    t0 = time.time()

    if not config.OFFLINE_MODE:
        try:
            story = llm_generate_story(messages, word_count)
            n = prompt_builder.count_chars(story)
            status = (
                f"✅ 故事生成完成｜通道：{config.LLM_MODEL}（{config.LLM_BASE_URL}）"
                f"｜目标 {word_count} 字，实际 {n} 字｜耗时 {time.time() - t0:.1f}s"
            )
            return story, status
        except Exception as exc:  # 网络 / 鉴权 / 额度 / 超时等统一降级
            fallback_note = f"⚠️ LLM 调用失败（{type(exc).__name__}: {str(exc)[:120]}），已自动切换到本地课堂演示故事引擎。"
        else:
            fallback_note = ""
    else:
        fallback_note = "ℹ️ 未检测到 LLM API Key，使用本地课堂演示故事引擎（配置 .env 后自动切换为大模型）。"

    outline = prompt_builder.build_offline_outline(story_type, clean_topic, word_count, audience)
    story = offline_generate_story(outline)
    n = prompt_builder.count_chars(story)
    status = (
        f"✅ 故事生成完成｜{fallback_note}"
        f"｜目标 {word_count} 字，实际 {n} 字｜耗时 {time.time() - t0:.2f}s"
    )
    return story, status
