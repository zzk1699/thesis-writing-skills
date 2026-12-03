#!/usr/bin/env python3
"""体裁与 AI 味体检：对任意 .tex / .md / .txt 文稿输出可判断的数字。

用法:
  python3 audit.py <文件或目录> [--json] [--max 20]

退出码: 0 全部达标 / 1 有超阈值项 / 2 用法错误
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

EXTS = {".tex", ".md", ".txt", ".markdown"}

# ---------- 阈值（改这里就是改标准） ----------
LIMITS = {
    "para_max_han": 450,          # 单段汉字上限
    "single_para_pct": 15.0,      # 单句成段比例上限 %
    "footnote_density": 6.0,      # 免责/自我限定 每万字上限
    "meta_density": 1.5,          # 方法元讨论 每万字上限
    "coef_density": 3.0,          # 系数散文 每万字上限
    "colon_per_10k": 20.0,         # 冒号密度上限
    "dash_per_10k": 2.0,          # 破折号密度上限
    "avg_sentence_han": 65.0,     # 平均句长上限
    "max_sentence_han": 180,      # 单句汉字上限
    # —— v2：顶刊语料实测（9 中 6 英）得出的节奏与结构项 ——
    # 用 5 篇中文期刊论文重测（含均句长与长句占比），修正了「顶刊短句多」的误判：
    # 顶刊均句长 46—65 字、CV 0.49—0.84、≤15 字短句仅 1.9—7.3%、>90 字长句 6.6—23.4%。
    # 即顶刊不是句子短，而是长短并存；只砍长句会把文本做成「均匀短句」，反而不像中文经济学论文。
    "burst_cv_min": 0.48,         # 句长变异系数下限（刊际差异大，实测区间 0.49—0.84）
    "burst_cv_target": 0.62,      # 目标值（中位）
    "short_sentence_pct_min": 3.0,  # ≤15 字短句占比下限
    "short_sentence_pct_max": 9.0,  # 上限：超过即「碎片化」，碎句是改写腔的另一副面孔
    "long_sentence_pct_min": 5.0,   # >90 字长句占比下限（顶刊 6.6—23.4），枚举处需要长句
    "selfref_max": 1.0,          # 自述式承启（本章/本节）每万字上限（顶刊 0—0.95，中位 0）
    "precise_pct_max": 8.0,     # 正文精确百分比 每万字上限（顶刊中位 7.1、p90 20.9）
    "this_word_max": 11.0,        # 「这一 X」指示代词粘连 每万字上限（顶刊 0—11，中位 4.9）
    "sent_mean_min": 42.0,        # 均句长下限（顶刊 46—65；低于此说明被切成短句流）
    "sent_mean_max": 60.0,        # 均句长上限
    "connector_run_max": 0,       # 连续两句以上以连接词起头
    "fourchar_run_max": 0,        # 连续三个四字格并列
    "nominalization_max": 20.0,   # 虚化动词/名词化 每万字（顶刊中位 14.7，区间 0.97—46.23，2026-11-25 按 50 篇语料更正，原 2.0 会误判正常学术动词）
    "degree_wo_num_max": 3.0,     # 无数字的程度词 每万字
    "boiler_max": 0,              # 模板化开头/收尾句
    "fig_lead_max": 0,            # 「从图中可以看出」式
    "self_subject_run_max": 0,    # 连续三句以「本文/我们」起头
    "overclaim_max": 1.0,         # 动词强度超过证据 每万字
    # —— v3：中文学术专属（来自 humanizer-zh-academic 的硬约束） ——
    "vague_attrib_max": 0,        # 「研究表明/专家认为」无出处
    "generic_outlook_max": 0,     # 前景广阔/具有重要意义
    "theory_open_max": 0,         # 段首「基于…理论」起笔（句数计）
    "aiword_max": 2.0,            # 深刻揭示/不可或缺 等中文 AI 高频词 每万字
    # —— v4：防御性写作／自我削弱（2026-11-26 用 50 篇中文顶刊实测校准） ——
    # 50 篇语料：失败自陈 中位 0、p90 0.90、最大 1.57（12/50 篇出现）；
    # 局限清单仅 2/50 篇出现（p90 0）；元定级 0/50 篇。故后两项按 0 要求。
    "fail_confess_max": 1.0,      # 失败自陈（第一阶段不成立/均不显著/点估计与零无异/无法拒绝原假设/功效不足/覆盖面收窄/机械效应确实存在/分两层看）每万字
    "limit_list_max": 0.3,        # 局限清单（局限在于/不足之处/有待完善）每万字
    "meta_grade_max": 0,          # 元定级（本文把这一估计计为…／识别判断以…为主）每万字
}

# ---------- 词表 ----------
PATTERNS = {
    "路标词": r"更关键的是|更要命的是|换句话说|换言之|事实上|值得注意的是|需要注意的是|总之|与此同时|综上所述|不难发现|显而易见",
    "讲义动作": r"拆一拆|盘一盘|捋一捋|聊一聊|划重点|敲黑板|说白了|本质上说|归根结底|简单来说|我们先来看|不妨设想",
    "伪学术腔": r"舆论场|宏大叙事|底层逻辑|赛道|闭环|抓手|赋能|组合拳|天花板|护城河|第二曲线",
    "二分对照": r"不是[^。；，]{1,20}而是|不在于[^。；，]{1,20}而在于|并非[^。；，]{1,20}而是|与其说[^。；，]{1,20}不如说",
    "条件句堆叠": r"一旦[^。；]{1,30}就|只有[^。；]{1,30}才|无论[^。；]{1,30}都|随着[^。；]{1,20}(?:发展|推进|深入)|正是因为|通过[^。；]{1,12}来(?:实现|达到|提升|改善)",
    "免责与自我限定": r"需要指出|需要说明|值得说明|必须承认|应当承认|不宜(?:读作|解释为|据此)|尚不足以|仅供参考|不作.{0,4}判据|边界(?:在|如)|局限|有待进一步|未来研究",
    "方法元讨论": r"Sobel|Baron|逐步回归法?|中介效应(?:检验)?|自助法|bootstrap|多重检验|Bonferroni|Oster|Fama-?MacBeth|工具变量的点估计",
    "二人称": r"你会发现|你可能|你可以|你会|想想看",
    "原因说明": r"之所以|其原因在于|这是因为|主要是考虑到|是为了(?:避免|保证|控制|缓解|便于)|目的在于",
    # —— 免责元话语：先报结果、再声明「所以我不主张」（顶刊几乎不用）——
    "免责元话语": r"本文因此不|不据此主张|不作进一步主张|不进一步主张|并未回避|没有回避|如实报告|如实写|不再赘述|不再重复|不影响(?:本文)?(?:结论|判断|推断|主要)|为避免误解|为免误解|本文已(?:照实|如实)|这一区分(?:并不|不)影响|本文因此只主张",
    # —— 以下三类来自 distilled-language.md / distilled-detector.md
    "段尾抽象总结": r"^(?:这|该|上述|以上)[^。]{0,10}(?:表明|说明|意味着|体现)|^(?:总之|可见|由此|综上)",
    "英文AI高频词": r"\b(?:delve|underscore|pivotal|testament|landscape|realm|meticulous|crucial|intricate|seamless|leverage|robustly|notably)\b",
    # —— v2：来自 academic-deai / anti-ai-detector 的补充类 ——
    "虚化动词": r"进行(?:了)?[^，。；]{0,6}(?:分析|优化|验证|训练|测试|研究|处理|探讨|对比|评估|检验|测度)|实现了[^，。；]{0,10}(?:提升|改善|优化|突破)|起到(?:了)?[^，。；]{0,6}作用|发挥(?:着)?[^，。；]{0,6}作用|对[^，。；]{1,8}加以",
    "模板化开头": r"随着[^。]{0,20}(?:快速发展|迅猛发展|不断深入|不断推进)|在当今[^。]{0,10}(?:时代|背景下)|近年来[^。]{0,12}(?:受到|引起)[^。]{0,10}(?:关注|重视)",
    "模板化收尾": r"综上所述|总而言之|由此可见|这充分(?:说明|证明|验证)|这进一步(?:说明|证明|验证)",
    "图表引出": r"从(?:图|表)[^。]{0,6}(?:可以看出|可知|可见|可以发现|不难看出)|由(?:图|表)[^。]{0,6}(?:可知|可见)",
    "动词超证据": r"证明了|充分证明|验证了[^。]{0,10}(?:有效性|正确性|优越性)|确认了[^。]{0,8}作用",
    "理论起笔": r"(?:依据|基于|根据|按照|遵循)[^。，；]{0,12}?(?:理论|框架|观点|原则)",
    "模糊归因": r"研究表明|研究显示|学者认为|专家认为|业内普遍认为|有观点认为|一般认为",
    "泛化展望": r"前景广阔|未来可期|具有重要意义|意义深远|开辟了新方向|提供了新思路|具有重要的理论意义",
    "中文AI高频词": r"深刻揭示|不可或缺|综合运用|深入探讨|充分体现|高度契合",
}

COEF = re.compile(r"(?<![\d.])-?\d\.\d{3,}(?![\d])|[ptPF]\s*[=＝]\s*0?\.\d+")
# 回归结果散文化：只认「系数/估计 + 为/是/=」「p=…」「t=…」，不认描述统计
COEF_REG = re.compile(r"(?:系数|估计值|\bbeta)\s*(?:为|是|=)\s*[-−]?\d*\.\d|[pPtTF]\s*[=＝]\s*0?\.\d+")

# 防御性写作／自我削弱：把「手上的失败、边界、自贬」写进正文的四类句式
DEFENSIVE = {
    "失败自陈": re.compile(
        r"(第一阶段[^。]{0,8}不成立|均不显著|点估计与零无异|无法拒绝[^。]{0,10}原假设|"
        r"检验功效(不足|有限)|覆盖面[^。]{0,6}(收窄|下降)|机械效应[^。]{0,8}存在|分两层看)"),
    "局限清单": re.compile(r"(局限(性)?(在于|是)|不足之处|有待(进一步)?(改进|完善)|尚需)"),
    "元定级": re.compile(
        r"(本文(把(这个|该|这一))[^。]{0,16}(计为|视为|定为)|识别判断以|只作(为)?补充性(证据|参照))"),
    "自我降级": re.compile(
        r"(只作|仅作|不作判据|不计为|不足以(证明|说明|支撑|排除|识别)|不能据此|不用于|"
        r"不应据此|不主张|不声称)"),
}


def defensive_stats(prose: str) -> dict:
    """四类防御性句式计数（每万字）。自我降级只报告不定罪：它常与口径定义重叠。"""
    han = max(1, len(re.findall(r"[\u4e00-\u9fa5]", prose)))
    out = {}
    for k, p in DEFENSIVE.items():
        ms = list(p.finditer(prose))
        out[k] = {
            "count": len(ms),
            "per10k": round(len(ms) / han * 10000, 2),
            "samples": [prose[max(0, m.start() - 18): m.start() + 24].replace("\n", " ")
                        for m in ms[:3]],
        }
    return out
# 描述统计散文化：均值/中位数/标准差 出现在正文
DESC_STAT = re.compile(r"(?:均值|中位数|标准差|分位数?|最大值|最小值|极差)[^。；，]{0,4}(?:为|是)\s*[-−]?[\d.]")

# ===== 文笔层（craft）：区间参考，只对「自述式承启」与「精确百分比」设硬阈值 =====
CRAFT = {
    "被动": re.compile(r"被(?!解释|反映|视为|称为|界定|测量|估计|检验|忽略|遗漏|压缩|吸收|识别|替换|控制|剔除|纳入|标准化|试|抽取|捕捉)"),
    "完成体了": re.compile(r"[\u4e00-\u9fa5]了(?![解除])"),
    "精确百分比": re.compile(r"(?<![\d.])\d{1,3}\.\d+\s*\\?%"),
    "具名实体": re.compile(r"《[^》]{2,30}》|“[^”]{2,10}(?:公司|集团|银行|时代|股份|控股)”|(?:19|20)\d{2}\s*年[^，。；]{0,16}(?:政策|办法|规定|通知|意见|规划|改革)"),
    "评价词": re.compile(r"巨大|深刻|彻底|充分|极大|十分|极为"),
    "举例": re.compile(r"例如|比如|譬如|以[^，。；]{2,12}为例"),
}
SELFREF = re.compile(r"本章|本节")
CONNECTIVES = ["上述", "综上", "此外", "然而", "进一步", "因此", "前文"]
# 顶刊 50 篇基线（每万字，中位 / 区间），见 references/baselines.md
CRAFT_BASE = {
    "被动": ("3.97", "1.33—10.28"),
    "完成体了": ("48.80", "25.56—75.71"),
    "精确百分比": ("1.72", "0—7.15"),
    "具名实体": ("7.58", "3.11—25.17"),
    "评价词": ("2.98", "0.95—6.01"),
    "举例": ("1.64", "0—6.74"),
    "自述式承启": ("0.0", "0—0.95"),
    "逗号分号/句": ("2.78", "2.38—3.75"),
}
HAN = re.compile(r"[\u4e00-\u9fa5]")
SENT_END = re.compile(r"[。！？!?]")


ENV_DROP = ("table", "table*", "figure", "figure*", "longtable", "tabular", "tabular*",
            "equation", "equation*", "align", "align*", "verbatim", "lstlisting")


def _drop_envs(text: str) -> str:
    """按名字配对删除整块环境（不用正则跨块，避免提示词里出现 \\end{table} 时提前截断）。"""
    for name in ENV_DROP:
        beg, end = "\\begin{%s}" % name, "\\end{%s}" % name
        out, i = [], 0
        while True:
            j = text.find(beg, i)
            if j < 0:
                out.append(text[i:])
                break
            out.append(text[i:j])
            depth, k = 1, j + len(beg)
            while depth and k < len(text):
                nb, ne = text.find(beg, k), text.find(end, k)
                if ne < 0:
                    k = len(text)
                    break
                if 0 <= nb < ne:
                    depth += 1
                    k = nb + len(beg)
                else:
                    depth -= 1
                    k = ne + len(end)
            i = k
        text = "".join(out)
    return text


def same_open_runs(sentences: list[str], k: int = 3) -> int:
    """连续 k 句以相同 3—4 字开头：同构三连。返回命中次数。"""
    def head(x):
        t = re.sub(r"[^\u4e00-\u9fa5]", "", x)
        return t[:3] if len(t) >= 6 else ""
    hits, run, last = 0, 1, ""
    for x in sentences:
        h = head(x)
        if h and h == last:
            run += 1
            if run == k:
                hits += 1
        else:
            run, last = 1, h
    return hits



CONNECTORS = ("此外", "另外", "同时", "与此同时", "进一步", "更重要的是", "不仅如此",
              "首先", "其次", "最后", "然而", "因此", "总之", "综上", "由此可见")


def connector_runs(sentences: list[str], k: int = 2) -> list[str]:
    """连续 k 句以连接词起头：机械衔接。返回命中的连接词序列。"""
    hits, run = [], []
    for x in sentences:
        t = re.sub(r"[^\u4e00-\u9fa5]", "", x)
        hit = next((c for c in CONNECTORS if t.startswith(c)), None)
        if hit:
            run.append(hit)
            if len(run) == k:
                hits.append("→".join(run))
        else:
            run = []
    return hits


FOURCHAR = re.compile(r"(?:[\u4e00-\u9fa5]{4}[、，]){2,}[\u4e00-\u9fa5]{4}")


def fourchar_runs(prose: str) -> list[str]:
    """连续三个以上四字格并列。"""
    return [m.group(0) for m in FOURCHAR.finditer(prose)]


def self_subject_runs(sentences: list[str], k: int = 3) -> int:
    """连续 k 句以「本文/我们」起头。"""
    hits, run = 0, 0
    for x in sentences:
        t = re.sub(r"[^\u4e00-\u9fa5]", "", x)
        if t.startswith("本文") or t.startswith("我们"):
            run += 1
            if run == k:
                hits += 1
        else:
            run = 0
    return hits



HEDGES = ("或许", "一定程度上", "某种程度上", "某种程度", "相对而言", "在某种意义上", "大概")
MAYBE = re.compile(r"(?<!不)可能")
def double_hedge(sentences):
    out = []
    for s in sentences:
        hits = [w for w in HEDGES if w in s] + (["可能"] if MAYBE.search(s) else [])
        if len(hits) >= 2:
            out.append(s[:60])
    return out

def sentence_stats(sent_han: list[int]) -> dict:
    """句长分布：变异系数与短句占比（顶刊节奏的两个可测特征）。"""
    import statistics
    xs = [x for x in sent_han if x > 0]
    if len(xs) < 20:
        return {"cv": None, "short_pct": None, "long_pct": None, "mean": None}
    mean = statistics.mean(xs)
    return {
        "cv": round(statistics.pstdev(xs) / mean, 3) if mean else None,
        "short_pct": round(sum(1 for x in xs if x <= 15) / len(xs) * 100, 1),
        "long_pct": round(sum(1 for x in xs if x > 90) / len(xs) * 100, 1),
        "mean": round(mean, 1),
    }

def strip_tex(text: str) -> str:
    t = _drop_envs(text)
    t = re.sub(r"(^|[^\\])%.*$", r"\1", t, flags=re.M)
    t = re.sub(r"\\[a-zA-Z@]+\*?(\[[^\]]*\])?(\{[^{}]*\})?", " ", t)
    t = re.sub(r"\$[^$\n]{0,120}\$", " ", t)
    t = re.sub(r"[{}~^_&\\\\]", " ", t)
    return t


def strip_md(text: str) -> str:
    t = re.sub(r"```.*?```", " ", text, flags=re.S)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"[*_`>|]", " ", t)
    t = re.sub(r"^\s*[-+*]\s+", "", t, flags=re.M)
    t = re.sub(r"^\s*\d+[.)]\s+", "", t, flags=re.M)
    return t


def is_heading(line: str) -> bool:
    s = line.strip()
    if not s:
        return True
    if s.startswith("\\"):
        return True
    if s.startswith("#"):
        return True
    if re.match(r"^(\d+(\.\d+)*|[一二三四五六七八九十]+[、.])\s*\S", s) and len(s) < 40 and not SENT_END.search(s):
        return True
    return False


SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", "figures", "assets",
             "data", "code", "drafts", "docs", "appendix", "refs"}
MAX_BYTES = 400_000          # 单文件上限：超过多半是数据转储，不是文稿
MAX_FILES = 120


def load_files(target: Path, exts) -> list[Path]:
    if target.is_file():
        return [target]
    out = []
    for p in sorted(target.rglob("*")):
        if p.suffix.lower() not in exts or not p.is_file():
            continue
        rel = p.relative_to(target).parts
        if any(part in SKIP_DIRS or part.startswith(".") for part in rel[:-1]):
            continue
        try:
            if p.stat().st_size > MAX_BYTES:
                continue
        except OSError:
            continue
        out.append(p)
        if len(out) >= MAX_FILES:
            break
    return out


def analyse(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    is_tex = path.suffix.lower() == ".tex"
    prose = strip_tex(raw) if is_tex else strip_md(raw)
    if is_tex:
        # 表格行（含 & 或 \\ 行尾）不参与段落统计
        pl = prose.splitlines()
        rl = raw.splitlines()
        if len(pl) == len(rl):
            pl = ["" if ("&" in r or r.rstrip().endswith("\\\\")) else x for x, r in zip(pl, rl)]
            prose = "\n".join(pl)
    han_total = len(HAN.findall(prose))

    raw_lines = [l for l in raw.splitlines()]
    paras, cur, cur_line, start_line = [], [], 0, 1
    amps = []
    for i, line in enumerate(prose.splitlines(), 1):
        if line.strip():
            if not cur:
                start_line = i
                amp = 0
            cur.append(line)
        else:
            if cur:
                paras.append((" ".join(cur), start_line))
                cur = []
    if cur:
        paras.append((" ".join(cur), start_line))

    body = []
    for text, line in paras:
        if is_heading(text):
            continue
        if text.count("&") >= 2 or text.count("\\") >= 2:
            continue
        n = len(HAN.findall(text))
        if n >= 25:
            body.append({"text": text, "han": n, "line": line})

    lens = sorted(p["han"] for p in body)
    q = lambda f: lens[min(len(lens) - 1, int(len(lens) * f))] if lens else 0
    singles = [p for p in body if len([s for s in SENT_END.split(p["text"]) if len(HAN.findall(s)) > 4]) <= 1]

    sents = [s for p in body for s in SENT_END.split(p["text"]) if len(HAN.findall(s)) >= 5]
    sent_han = [len(HAN.findall(s)) for s in sents]

    per10k = (lambda c: round(c / han_total * 10000, 3)) if han_total else (lambda c: 0.0)
    marks = {}
    for name, pat in PATTERNS.items():
        hits = re.findall(pat, prose)
        marks[name] = {"count": len(hits), "per10k": per10k(len(hits)), "samples": hits[:3]}

    coef = COEF.findall(" ".join(p["text"] for p in body))
    body_text = " ".join(p["text"] for p in body)
    coef_reg = COEF_REG.findall(body_text)
    desc_stat = DESC_STAT.findall(body_text)
    same_open = same_open_runs(sents)
    colon_leads = 0
    for p_ in body:
        t = p_["text"].replace(" ", "")
        if t.startswith("假设") or len(HAN.findall(t)) < 25:
            continue
        i = t.find("：")
        if i > 0 and len(HAN.findall(t[:i])) <= 24:
            colon_leads += 1
    sst = sentence_stats(sent_han)
    conn = connector_runs(sents)
    four = fourchar_runs(prose)
    selfruns = self_subject_runs(sents)
    # 「显著」在经济学里是统计术语（p 值在表中），不计入夸饰；只抓无数字的程度修饰
    deg = [x for x in sents if re.search(r"大幅|明显|极大|充分|优异|卓越", x) and not re.search(r"\d", x)]
    return {
        "file": str(path),
        "sent_cv": sst["cv"],
        "short_sent_pct": sst["short_pct"],
        "long_sent_pct": sst.get("long_pct"),
        "sent_mean": sst.get("mean"),
        "connector_runs": len(conn),
        "connector_samples": conn[:3],
        "fourchar_runs": len(four),
        "fourchar_samples": four[:2],
        "self_subject_runs": selfruns,
        "degree_wo_num": len(deg),
        "vague_attrib": len([x for x in sents
                             if re.search(r"研究表明|研究显示|学者认为|专家认为|业内普遍认为|有观点认为|一般认为", x)
                             and "cite" not in x and not re.search(r"[图表]|事件研究|本文的", x)]),
        "double_hedge": len(double_hedge(sents)),
        "generic_outlook": marks["泛化展望"]["count"],
        "theory_open": sum(1 for p_ in body
                           if re.search(r"^(?:依据|基于|根据|按照|遵循)[^。，；]{0,12}?(?:理论|框架|观点|原则)",
                                        HAN.sub("", p_["text"])[:30])),
        "aiword": marks["中文AI高频词"]["count"],
        "boiler": marks["模板化开头"]["count"] + marks["模板化收尾"]["count"],
        "fig_lead": marks["图表引出"]["count"],
        "han": han_total,
        "paras": len(body),
        "para_median": q(0.5),
        "para_p90": q(0.9),
        "para_max": lens[-1] if lens else 0,
        "para_over_limit": sum(1 for p in body if p["han"] > LIMITS["para_max_han"]),
        "single_para": len(singles),
        "single_para_pct": round(len(singles) / len(body) * 100, 1) if body else 0.0,
        "sent_avg": round(sum(sent_han) / len(sent_han), 1) if sent_han else 0,
        "sent_max": max(sent_han) if sent_han else 0,
        "coef_count": len(coef_reg),
        "coef_any": len(coef),
        "desc_stat": len(desc_stat),
        "coef_per10k": per10k(len(coef_reg)),
        "num_per10k": per10k(len(coef)),
        "colon": prose.count("："),
        "colon_per10k": per10k(prose.count("：")),
        "dash": prose.count("——"),
        "dash_per10k": per10k(prose.count("——")),
        "same_open_runs": same_open,
        "colon_leads": colon_leads,
        "this_word": this_word_stats(prose),
        "defensive": defensive_stats(prose),
        "marks": marks,
        "craft": craft_stats(prose, _raw_notab(raw) if is_tex else raw, sent_han) if han_total >= 500 else None,
        "_body": body,
        "_singles": singles,
    }



def ai_risk(r: dict) -> tuple[int, list[tuple[str, int, str]]]:
    """AI 味指数 0—100（越高越像 AI 稿）。四个分量加权，权重和为 100。

    设计原则：只有「实测过顶刊分布」与「词表类硬命中」进分；
    判断类项目（论证链、贡献是否成立）不进分，避免给出虚假精度。
    """
    L = LIMITS
    parts: list[tuple[str, int, str]] = []   # (分量, 得分 0—100, 依据)

    # ① 素材级（25）：词表硬命中，命中即满分风险
    lex_names = ("路标词", "伪学术腔", "讲义动作", "二人称", "模板化开头", "模板化收尾", "图表引出",
                 "泛化展望", "中文AI高频词", "免责元话语")
    # 模糊归因用过滤后的计数（已排除带 cite、带图表指代的句子）
    lex_hits = sum(r["marks"].get(n, {}).get("count", 0) for n in lex_names) + r.get("vague_attrib", 0)
    parts.append(("素材级（套话/腔调）", min(100, lex_hits * 12), f"命中 {lex_hits} 处"))

    # ② 密度级（25）：三类密度超限比例
    dens = [
        ("免责", r["marks"].get("免责与自我限定", {}).get("per10k", 0), L["footnote_density"]),
        ("元讨论", r["marks"].get("方法元讨论", {}).get("per10k", 0), L["meta_density"]),
        ("系数散文", r["coef_count"] / max(r["han"], 1) * 10000, L["coef_density"]),
        ("动词超证据", r["marks"].get("动词超证据", {}).get("per10k", 0), L["overclaim_max"]),
    ]
    ratios = [(n, v, lim) for n, v, lim in dens if lim > 0]
    over = [min(1.0, v / lim) for _, v, lim in ratios]
    worst = max(ratios, key=lambda x: x[1] / x[2]) if ratios else ("—", 0, 1)
    dens_score = round((50 * max(over) + 50 * (sum(over) / len(over))) * 1.0) if over else 0
    parts.append(("密度级（解释过度）", min(100, dens_score), f"最高 {worst[0]}"))

    # ③ 结构级（30）：模板化形状
    struct = []
    struct.append(min(1.0, r["single_para_pct"] / L["single_para_pct"]))
    struct.append(1.0 if r["colon_leads"] else 0.0)
    struct.append(1.0 if r["same_open_runs"] else 0.0)
    struct.append(1.0 if r["connector_runs"] else 0.0)
    struct.append(1.0 if r["self_subject_runs"] else 0.0)
    struct.append(min(1.0, r["colon_per10k"] / L["colon_per_10k"]))
    struct.append(min(1.0, r["para_over_limit"] / max(r["paras"], 1) * 5))
    hard_flags = struct[1:5]          # 报幕/同构/连接词/本文连排：出现即定调
    struct_score = 60 * max(hard_flags) + 40 * (sum(struct) / len(struct))
    parts.append(("结构级（模板形状）", min(100, round(struct_score)), "报幕/同构/连排/单句段"))

    # ④ 节奏级（20）：句长变异与短句占比（顶刊两个实测特征）
    rhythm = []
    if r["sent_cv"] is not None:
        rhythm.append(max(0.0, (L["burst_cv_min"] - r["sent_cv"]) / L["burst_cv_min"]))
    if r["short_sent_pct"] is not None:
        lo, hi = L["short_sentence_pct_min"], L["short_sentence_pct_max"]
        if r["short_sent_pct"] < lo:
            rhythm.append((lo - r["short_sent_pct"]) / lo)
        elif r["short_sent_pct"] > hi:
            rhythm.append(min(1.0, (r["short_sent_pct"] - hi) / hi))
        else:
            rhythm.append(0.0)
    if r.get("long_sent_pct") is not None:
        rhythm.append(max(0.0, (L["long_sentence_pct_min"] - r["long_sent_pct"]) / L["long_sentence_pct_min"]))
    parts.append(("节奏级（长短分布）", round(sum(rhythm) / len(rhythm) * 100) if rhythm else 0, "CV/短句/长句"))

    weights = (25, 25, 30, 20)
    score = round(sum(w * p[1] for w, p in zip(weights, parts)) / 100)
    out = [(name, sc, why) for (name, sc, why), w in zip(parts, weights)]
    return score, out

THISWORD = re.compile(r"这一[\u4e00-\u9fa5]{1,4}")


def this_word_stats(prose: str) -> dict:
    """指示代词粘连：每万字出现次数。顶刊 0—11（中位 4.9），密度高说明句间靠代词缝合而非内容推进。"""
    h = len(re.findall(r"[\u4e00-\u9fa5]", prose))
    c = len(THISWORD.findall(prose))
    return {"count": c, "per10k": round(10000 * c / h, 2) if h else 0.0,
            "samples": THISWORD.findall(prose)[:8]}


def _raw_notab(raw: str) -> str:
    """去掉表格/图环境的原文（保留 $0.67\\%$ 这类数学里的百分号与引号）。"""
    t = re.sub(r"\\begin\{(table|figure|longtable|tabular)\*?\}.*?\\end\{\1\*?\}", "", raw, flags=re.S)
    return "\n".join(l for l in t.splitlines() if "&" not in l)


def craft_stats(prose: str, raw: str, sent_han: list[int]) -> dict:
    """文笔层指标。只报数不对错，硬阈值见 LIMITS。

    精确百分比与具名实体在 raw 上数：strip_tex 会吃掉 $0.67\%$ 里的百分号与引号。
    """
    han = len(HAN.findall(prose)) or 1
    per = lambda n: round(n / han * 10000, 2)
    n_sent = max(len(sent_han), 1)
    commas = len(re.findall(r"[，；]", prose))
    out = {}
    for k, rx in CRAFT.items():
        out[k] = per(len(rx.findall(raw if k in ("精确百分比", "具名实体") else prose)))
    out["自述式承启"] = per(len(SELFREF.findall(prose)))
    out["逗号分号/句"] = round(commas / n_sent, 2)
    out["承接词"] = {c: per(len(re.findall(c, prose))) for c in CONNECTIVES}
    return out


def verdict(r: dict) -> list[str]:
    bad = []
    if r.get("han", 0) < 300:
        return bad  # 封面、模板片段不参与体裁判定
    if r["para_over_limit"]:
        bad.append(f"超长段 {r['para_over_limit']} 个（>{LIMITS['para_max_han']} 字）")
    tw = r.get("this_word", {})
    if tw.get("per10k", 0) > LIMITS["this_word_max"]:
        bad.append(f"指示代词粘连 {tw['count']} 处（{tw['per10k']}/万字，上限 {LIMITS['this_word_max']}）")
    cr = r.get("craft") or {} if r.get("han", 0) >= 500 else {}
    dv = r.get("defensive") or {}
    if (dv.get("失败自陈") or {}).get("per10k", 0) > LIMITS["fail_confess_max"]:
        bad.append(f"失败自陈 {(dv['失败自陈'])['per10k']}/万字（上限 {LIMITS['fail_confess_max']}；顶刊 p90 0.90，12/50 篇出现）")
    if (dv.get("局限清单") or {}).get("per10k", 0) > LIMITS["limit_list_max"]:
        bad.append(f"局限清单 {(dv['局限清单'])['per10k']}/万字（上限 {LIMITS['limit_list_max']}；50 篇顶刊仅 2 篇出现）")
    if r["marks"].get("免责元话语", {}).get("count", 0) > 0:
        bad.append(f"免责元话语 {r['marks']['免责元话语']['count']} 处（这类句子只为主张设防，直接删）")
    if (dv.get("元定级") or {}).get("per10k", 0) > LIMITS["meta_grade_max"]:
        bad.append(f"元定级 {(dv['元定级'])['per10k']}/万字（上限 {LIMITS['meta_grade_max']}；50 篇顶刊 0 篇出现）")
    if cr.get("自述式承启", 0) > LIMITS["selfref_max"]:
        bad.append(f"自述式承启（本章/本节）{cr['自述式承启']}/万字（上限 {LIMITS['selfref_max']}；顶刊 0—0.95）")
    if cr.get("精确百分比", 0) > LIMITS["precise_pct_max"]:
        bad.append(f"正文精确百分比 {cr['精确百分比']}/万字（上限 {LIMITS['precise_pct_max']}；顶刊中位 7.1，该定性处用「近三成」一类表述）")
    if r["single_para_pct"] > LIMITS["single_para_pct"]:
        bad.append(f"单句成段 {r['single_para_pct']}%（上限 {LIMITS['single_para_pct']}%）")
    for key, limit in (("免责与自我限定", LIMITS["footnote_density"]), ("方法元讨论", LIMITS["meta_density"]), ("系数散文", LIMITS["coef_density"])):
        v = r["marks"].get(key, {}).get("per10k", 0) if key != "系数散文" else r["coef_per10k"]
        if v > limit:
            bad.append(f"{key} {v}/万字（上限 {limit}）")
    if r["colon_per10k"] > LIMITS["colon_per_10k"]:
        bad.append(f"冒号 {r['colon_per10k']}/万字（上限 {LIMITS['colon_per_10k']}）")
    if r["dash_per10k"] > LIMITS["dash_per_10k"]:
        bad.append(f"破折号 {r['dash_per10k']}/万字")
    if r["sent_avg"] > LIMITS["avg_sentence_han"]:
        bad.append(f"平均句长 {r['sent_avg']} 字（上限 {LIMITS['avg_sentence_han']}）")
    if r["sent_max"] > LIMITS["max_sentence_han"]:
        bad.append(f"最长句 {r['sent_max']} 字（上限 {LIMITS['max_sentence_han']}）")
    if r.get("colon_leads", 0) > 0:
        bad.append(f"段首报幕冒号 {r['colon_leads']} 处（短句＋冒号＋解释的套式）")
    if r.get("short_sent_pct") is not None and r["short_sent_pct"] > LIMITS["short_sentence_pct_max"]:
        bad.append(f"短句过多 {r['short_sent_pct']}%（上限 {LIMITS['short_sentence_pct_max']}%，碎句是另一种改写腔）")
    if r.get("short_sent_pct") is not None and r["short_sent_pct"] < LIMITS["short_sentence_pct_min"]:
        bad.append(f"短句过少 {r['short_sent_pct']}%（下限 {LIMITS['short_sentence_pct_min']}%）")
    if r.get("long_sent_pct") is not None and r["long_sent_pct"] < LIMITS["long_sentence_pct_min"]:
        bad.append(f"长句过少 {r['long_sent_pct']}%（下限 {LIMITS['long_sentence_pct_min']}%，结果枚举处应用分号长句）")
    if r.get("sent_cv") is not None and r["sent_cv"] < LIMITS["burst_cv_min"]:
        bad.append(f"句长变异系数 {r['sent_cv']}（下限 {LIMITS['burst_cv_min']}，目标 {LIMITS['burst_cv_target']}）")
    if r.get("same_open_runs", 0) > 0:
        bad.append(f"同构三连 {r['same_open_runs']} 处（连续三句同起头）")
    if r["marks"].get("段尾抽象总结", {}).get("count", 0) > 2:
        bad.append(f"段尾抽象总结 {r['marks']['段尾抽象总结']['count']} 处（上限 2）")
    if r["marks"].get("英文AI高频词", {}).get("count", 0) > 0:
        bad.append(f"英文AI高频词 {r['marks']['英文AI高频词']['count']} 处（应为 0）")
    # 节奏类（句长 CV、短句占比、四字格连排）只作诊断：删减改不了它，
    # 且「四字格」无法区分名词枚举与排比堆砌，入门禁会假红。
    if r.get("connector_runs", 0) > LIMITS["connector_run_max"]:
        bad.append(f"连续连接词起句 {r['connector_runs']} 处（如 {'；'.join(r.get('connector_samples', [])[:2])}）")
    if r.get("self_subject_runs", 0) > LIMITS["self_subject_run_max"]:
        bad.append(f"连续三句「本文/我们」起头 {r['self_subject_runs']} 处")
    if r.get("boiler", 0) > LIMITS["boiler_max"]:
        bad.append(f"模板化开头/收尾 {r['boiler']} 处")
    if r.get("vague_attrib", 0) > LIMITS["vague_attrib_max"]:
        bad.append(f"模糊归因 {r['vague_attrib']} 处（「研究表明/专家认为」须给出处）")
    if r.get("generic_outlook", 0) > LIMITS["generic_outlook_max"]:
        bad.append(f"泛化展望 {r['generic_outlook']} 处（前景广阔/具有重要意义）")
    if r.get("double_hedge", 0) >= 1:
        bad.append(f"双重限定 {r['double_hedge']} 句（同句两个限定词）")
    if r.get("theory_open", 0) > LIMITS["theory_open_max"]:
        bad.append(f"理论起笔 {r['theory_open']} 处（「基于…理论」开头，把现象描述放到前面）")
    if r.get("fig_lead", 0) > LIMITS["fig_lead_max"]:
        bad.append(f"「从图中可以看出」式 {r['fig_lead']} 处")
    for name in ("路标词", "讲义动作", "伪学术腔", "二分对照", "二人称"):
        c = r["marks"].get(name, {}).get("count", 0)
        if c:
            bad.append(f"{name} {c} 处（应为 0）")
    return bad


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if not args:
        print(__doc__)
        return 2
    target = Path(args[0]).expanduser().resolve()
    if not target.exists():
        print(f"找不到路径：{target}")
        return 2
    files = load_files(target, EXTS)
    if not files:
        print("没有可分析的文稿")
        return 2

    results = [analyse(f) for f in files]
    agg = {
        "files": len(results),
        "han": sum(r["han"] for r in results),
        "paras": sum(r["paras"] for r in results),
        "single_para": sum(r["single_para"] for r in results),
        "para_max": max(r["para_max"] for r in results),
        "para_over_limit": sum(r["para_over_limit"] for r in results),
        "coef_count": sum(r["coef_count"] for r in results),
    }
    agg["single_para_pct"] = round(agg["single_para"] / agg["paras"] * 100, 1) if agg["paras"] else 0.0
    agg["coef_per10k"] = round(agg["coef_count"] / agg["han"] * 10000, 3) if agg["han"] else 0.0
    tw_all = {'count': 0, 'per10k': 0.0, 'samples': []}
    for r in results:
        t = r.get("this_word") or {}
        tw_all['count'] += t.get('count', 0)
        tw_all['samples'] += t.get('samples', [])
    tw_all['per10k'] = round(tw_all['count'] / agg["han"] * 10000, 2) if agg["han"] else 0.0
    tw_all['samples'] = tw_all['samples'][:8]
    agg["this_word"] = tw_all
    def_all = {k: {"count": 0, "per10k": 0.0, "samples": []} for k in DEFENSIVE}
    for r in results:
        d = r.get("defensive") or {}
        for k in DEFENSIVE:
            dd = d.get(k) or {}
            def_all[k]["count"] += dd.get("count", 0)
            def_all[k]["samples"] += dd.get("samples", [])
    for k in DEFENSIVE:
        def_all[k]["per10k"] = round(def_all[k]["count"] / agg["han"] * 10000, 2) if agg["han"] else 0.0
        def_all[k]["samples"] = def_all[k]["samples"][:4]
    agg["defensive"] = def_all
    craft_all = {k: 0.0 for k in CRAFT}
    craft_all["自述式承启"] = 0.0
    craft_all["逗号分号/句"] = 0.0
    craft_all["承接词"] = {c: 0.0 for c in CONNECTIVES}
    for r in results:
        c = r.get("craft") or {}
        for k in CRAFT:
            craft_all[k] += c.get(k, 0.0) * r["han"] / 10000
        craft_all["自述式承启"] += c.get("自述式承启", 0.0) * r["han"] / 10000
        craft_all["逗号分号/句"] += c.get("逗号分号/句", 0.0) * r["han"]
        for cc in CONNECTIVES:
            craft_all["承接词"][cc] += (c.get("承接词") or {}).get(cc, 0.0) * r["han"] / 10000
    if agg["han"]:
        for k in list(CRAFT) + ["自述式承启"]:
            craft_all[k] = round(craft_all[k] / agg["han"] * 10000, 2)
        craft_all["逗号分号/句"] = round(craft_all["逗号分号/句"] / agg["han"], 2)
        for cc in CONNECTIVES:
            craft_all["承接词"][cc] = round(craft_all["承接词"][cc] / agg["han"] * 10000, 2)
    agg["craft"] = craft_all

    scores = [(r, ai_risk(r)) for r in results]
    total_han = sum(r["han"] for r in results) or 1
    agg_score = round(sum(sc * r["han"] for r, (sc, _) in scores) / total_han)
    part_names = [n for n, _, _ in scores[0][1][1]] if scores else []
    part_agg = []
    for i, name in enumerate(part_names):
        wsum = sum(r["han"] * sc[i][1] for r, (_, sc) in scores)
        whys = [sc[i][2] for _, (_, sc) in scores if sc[i][1] > 0]
        part_agg.append((name, round(wsum / total_han), whys[0] if whys else "无超限项"))

    if "--json" in flags:
        out = {"aggregate": agg, "files": [{k: v for k, v in r.items() if not k.startswith("_")} for r in results]}
        out["ai_score"] = agg_score
        out["ai_score_parts"] = [{"part": n, "score": sc, "why": w} for n, sc, w in part_agg]
        out["problems"] = {r["file"]: verdict(r) for r in results if verdict(r)}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1 if out["problems"] else 0

    print(f"检查 {agg['files']} 个文件，正文汉字 {agg['han']}")
    print(f"段落 {agg['paras']}｜中位 {sorted(r['para_median'] for r in results)[len(results)//2]}｜最长 {agg['para_max']}｜超 {LIMITS['para_max_han']} 字 {agg['para_over_limit']} 个")
    print(f"单句成段 {agg['single_para']}（{agg['single_para_pct']}%）｜系数散文 {agg['coef_count']} 处（{agg['coef_per10k']}/万字）")
    tw = agg.get("this_word", {})
    print(f"指示代词粘连「这一 X」{tw.get('count', 0)} 处（{tw.get('per10k', 0)}/万字，顶刊 0—11，中位 4.9）")
    cr = agg.get("craft", {})
    print(f"文笔层（每万字，括号内为顶刊中位）：被动 {cr.get('被动')}（{CRAFT_BASE['被动'][0]}）｜了 {cr.get('完成体了')}（{CRAFT_BASE['完成体了'][0]}）｜精确百分比 {cr.get('精确百分比')}（{CRAFT_BASE['精确百分比'][0]}）")
    print(f"           具名实体 {cr.get('具名实体')}（{CRAFT_BASE['具名实体'][0]}）｜评价词 {cr.get('评价词')}（{CRAFT_BASE['评价词'][0]}）｜举例 {cr.get('举例')}（{CRAFT_BASE['举例'][0]}）｜逗号分号/句 {cr.get('逗号分号/句')}（{CRAFT_BASE['逗号分号/句'][0]}）")
    ct = cr.get("承接词", {})
    print(f"           承接：本章本节 {cr.get('自述式承启')}（0）｜上述 {ct.get('上述')}｜综上 {ct.get('综上')}｜此外 {ct.get('此外')}｜然而 {ct.get('然而')}｜进一步 {ct.get('进一步')}｜因此 {ct.get('因此')}")
    dv = agg.get("defensive", {})
    print(f"防御层：失败自陈 {dv.get('失败自陈', {}).get('count', 0)} 处（{dv.get('失败自陈', {}).get('per10k', 0)}/万字，上限 {LIMITS['fail_confess_max']}；顶刊 p90 0.90）"
          f"｜局限清单 {dv.get('局限清单', {}).get('count', 0)} 处（{dv.get('局限清单', {}).get('per10k', 0)}/万字，上限 {LIMITS['limit_list_max']}）"
          f"｜元定级 {dv.get('元定级', {}).get('count', 0)} 处（上限 {LIMITS['meta_grade_max']}）")
    print(f"           自我降级（只报告）：{dv.get('自我降级', {}).get('count', 0)} 处（{dv.get('自我降级', {}).get('per10k', 0)}/万字）")
    print()
    print(f"AI 味指数 {agg_score}/100（越高越像 AI 稿；60 以上建议整体过一遍，35 以下接近顶刊手感）")
    for name, sc, why in part_agg:
        print(f"   {name:<14} {sc:>3}   {why}")
    cv = [r['sent_cv'] for r in results if r['sent_cv'] is not None]
    sp = [r['short_sent_pct'] for r in results if r['short_sent_pct'] is not None]
    if cv:
        print(f"   句长 CV {min(cv)}—{max(cv)}（顶刊 0.49—0.84，中位 0.62）｜短句 {min(sp)}—{max(sp)}%（顶刊 1.9—7.3）｜均句长/长句见 --json")
    print()
    total_bad = 0
    for r in results:
        bad = verdict(r)
        if not bad and "--all" not in flags:
            continue
        total_bad += len(bad)
        print(f"■ {Path(r['file']).name}")
        for b in bad:
            print(f"   - {b}")
        for s in r["_singles"][: int(next((a.split('=')[1] for a in flags if a.startswith('--max=')), 6))]:
            print(f"   · 单句成段 L{s['line']}：{s['text'][:60]}…")
    if not total_bad:
        print("全部达标")
    return 1 if total_bad else 0


if __name__ == "__main__":
    sys.exit(main())
