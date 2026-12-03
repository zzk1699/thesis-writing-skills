# thesis-writing-skills

面向**中文学位论文与期刊长文**的两个 agent skill：一个把成稿压回顶刊体裁，一个用导师／盲审视角找问题。

判例中的原文均已抽象化——不含真实稿件、机构或可识别的数据口径。

```
paper-detox      诊断 → 删改 → 复测，三段闭合
thesis-reviewer  宏观评审 + 语义精审 + AI 痕迹体检
```

## 包含什么

| 技能 | 做什么 | 什么时候用 |
|---|---|---|
| [paper-detox](./paper-detox/) | 先用数字定位病灶，再按「这段在干什么」删，改完必须复测 | 去 AI 味、压啰嗦、段落太长、论文太长、润色成顶刊风格、体裁体检 |
| [thesis-reviewer](./thesis-reviewer/) | 以导师／盲审专家视角做结构、论证、语义、规范四层审查 | 论文评审、盲审意见、语义重复与冗余排查、术语冲突、跨章重复、衔接断裂 |

两者是「找问题 → 解决问题」的关系：`thesis-reviewer` 出问题清单，`paper-detox` 按体裁标准改并复测。

## 安装

技能就是一个含 `SKILL.md` 的目录，放到 agent 的技能目录即可。

```bash
git clone --depth 1 https://github.com/zzk1699/thesis-writing-skills.git /tmp/tws
mkdir -p ~/.dsh/skills                     # Claude Code 用 ~/.claude/skills
cp -R /tmp/tws/paper-detox /tmp/tws/thesis-reviewer ~/.dsh/skills/
```

不想全量克隆时，用稀疏检出只取一个：

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/zzk1699/thesis-writing-skills.git /tmp/tws
git -C /tmp/tws sparse-checkout set paper-detox
```

技能通过 `SKILL.md` 的 frontmatter 被发现：`name` 决定调用名，`description` 决定触发时机——改 `description` 等于改触发条件。

## 快速开始

```bash
# 1. 先量：AI 味指数、段长分布、单句成段比例
python3 paper-detox/scripts/audit.py 你的文稿.md

# 2. 按 rules.md / defensive.md 逐段处理，不要整篇重写

# 3. 复测：同一脚本，看四项分量是否都降下来
python3 paper-detox/scripts/audit.py 你的文稿.md

# 4. 定稿前跑终检清单（机检 + 对读）
open paper-detox/references/thesis-final-audit.md
```

论文级体检（编译、目录页码、引注、图表编号、跨章重复）：

```bash
python3 paper-detox/scripts/audit_thesis.py --dir 你的论文目录
```

## 效果预览

`audit.py` 的真实输出（示例稿 `docs/demo.md`，274 汉字，刻意写成 AI 腔）：

![audit.py 输出示例](docs/audit-demo.png)

它只回答一个问题：**这篇稿子离顶刊体裁有多远，差在哪一层**。前四行给规模与节奏，中间三行按文笔、承接、防御分层给密度并与顶刊中位对照，最后把四类偏差合成 0—100 的 AI 味指数——35 以下接近顶刊手感，60 以上建议整体过一遍。分数只用于定位，改法在 `paper-detox/references/`。

## 工作流

先用同一把尺量一遍，再按病灶层级改，改完再用同一把尺复测——「通过」指回到阈值以内，不是读着顺了。

![paper-detox 工作流：量 → 判 → 改 → 测 → 终检](docs/workflow.png)

两条旁支值得看一眼：复测仍有超限项时，回到 **02 判读**重新定位层级，只改命中的那几段，不整篇重写；`thesis-reviewer` 则从另一侧给同一份稿子——不判分数，判「导师和盲审会怎么问」。图的源文件是可编辑的独立 HTML（`docs/workflow.html`），改完文案重截即可。


## 目录

```text
paper-detox/
├── SKILL.md                     入口：何时用、四问、复测口径
├── scripts/
│   ├── audit.py                 AI 味指数四分量打分
│   ├── audit_thesis.py          论文级七项机检
│   └── leak_scan.py             开源前泄露自检（n-gram 重合）
└── references/                  18 份规则与判例
    ├── index.md                 先读这个：文件地图
    ├── rules.md                 硬规则：删什么、留什么
    ├── baselines.md             顶刊体裁基线数值
    ├── corpus-benchmark.md      55 篇语料取法与基准表
    ├── abstract-benchmark.md    摘要写法对标
    ├── defensive.md             防御性写作判例
    ├── evidence-boundary.md     证据边界：不把相关读成机制
    ├── deletable.md             六类可删文字
    ├── pitfalls.md              二十三个坑（含工具链假红）
    ├── consistency-audit.md     一致性审计十一项
    ├── thesis-final-audit.md    终检：机检五项 + 对读七查
    └── distilled-*.md           外部方法论文档的蒸馏笔记

thesis-reviewer/
├── SKILL.md
└── references/review-checklist.md
```

## 设计取舍

**先量化再改。** 没有基线就没有「太长」。预算、句长、单句成段比例、分号密度都先量，改完复测，避免「凭感觉删」。

**按功能分类，不按句式分类。** 一条规则要说清「这段在做什么」——自证、报幕、免责、二选一对照——才删得准；只禁词表会让正确的写法一起被误杀。

**中位数不是目标值。** 语料中位只说明「多数人这样写」。句长中位 50 字不等于你该写 50 字，段落中位 181 字也不等于每段都要 181 字。

**学位论文 ≠ 期刊论文。** 章首路线图、章末小结在期刊里多余，在学位论文规范里是硬要求。技能里对这两类文稿给了不同判据。

**三类重复应当保留。** 政策原话、结论复述、定义。删之前先分清「发现」「担心」与「别人的证据」。

## 已知边界

- 数值基线取自一批中文实证论文。不同学科的段落厚度、句长与承接习惯差异较大，换学科时建议先用 `audit.py` 量 10—20 篇本领域样刊，再按自己的分布定阈值。
- `audit.py` 的四分量是启发式，不替代人工判断；它给的是**排序**，不是分数。
- PDF 解析依赖可提取文字层，扫描件需先 OCR。
- 不判断学术观点是否正确，也不替你做文献核查。

## 泄露自检

如果你也用这套技能改过真实稿件，公开前先自查：

```bash
python3 paper-detox/scripts/leak_scan.py --ref 你的论文.tex --dir . --n 10
```

`n=10` 命中＝整句被引用，必须改写；`n=8` 多为方法术语，人工判断。退出码 0/1，可接 CI。

关键词 grep 抓不到整句引用（换个近义词就漏），也抓不到自述结论句，n-gram 比对才可靠。

## 使用边界

这些规则用于提升表达与评审质量，**不用于规避查重或 AI 检测**，不得借它虚构数据、文献或结论。详见 [DISTRIBUTION.md](./DISTRIBUTION.md)。

## 许可

MIT，见 [LICENSE](./LICENSE)。若要用于教材或商业培训，建议改为 CC BY 4.0 并保留出处。
