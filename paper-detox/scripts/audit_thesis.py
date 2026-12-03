#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""成稿一致性机检（配合 references/consistency-audit.md）。

只做能自动化的 7 项，全部「只报警、不判断改法」：
  1 表间同变量系数矩阵        2 正文数字 vs 表内数字
  3 表注列号 vs 表体列数      4 图表标签闭环
  5 符号表 vs 正文            6 图件有效字号
  7 作者称呼（等 / et al.）

用法：
  python3 audit_thesis.py --tex-dir ../data --fig-dir ../figures --bib ../reference.bib
所有参数可省略：tex 目录默认当前目录，fig 目录与 bib 缺失时跳过对应检查。
仅依赖标准库；图件尺寸检查需要 pymupdf 或 PIL，缺则跳过。
"""
import argparse, glob, os, re, sys
from collections import defaultdict

ENV_SKIP = r'(table|figure|tabular|longtable|equation|align|verbatim)'
CN = r'[\u4e00-\u9fa5]'


def read(p):
    return open(p, encoding='utf-8', errors='ignore').read()


def strip_cmd(s):
    """去命令但保留花括号内文字（用于统计正文文字）。"""
    s = re.sub(r'\\[a-zA-Z@]+\*?(\[[^\]]*\])?\{([^{}]*)\}', r'\2', s)
    s = re.sub(r'\\[a-zA-Z@]+\*?', ' ', s)
    return s


def prose(paths):
    out = []
    for p in paths:
        s = read(p)
        s = re.sub(r'(?m)^\s*%.*$', '', s)
        s = re.sub(r'\\begin\{%s\}.*?\\end\{\1\}' % ENV_SKIP, ' ', s, flags=re.S)
        out.append((p, strip_cmd(s)))
    return out


def tables(paths):
    res = []
    for p in paths:
        s = read(p)
        for m in re.finditer(r'\\begin\{table\}(.*?)\\end\{table\}', s, re.S):
            b = m.group(1)
            lab = re.search(r'\\label\{(tab:[^}]+)\}', b)
            cap = re.search(r'\\caption\{([^}]*)\}', b)
            res.append({
                'file': p, 'label': lab.group(1) if lab else '',
                'caption': cap.group(1) if cap else '', 'body': b,
            })
    return res


def nums(s):
    s = s.replace('{,}', ',')
    out = set()
    for m in re.finditer(r'-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+\.\d+|-?\d+(?=%)', s):
        t = m.group(0).replace(',', '')
        try:
            out.add(round(float(t), 6))
        except ValueError:
            pass
    return out


def check_cross_table(tabs):
    print('\n[1] 表间同变量系数矩阵')
    rows = defaultdict(dict)
    for t in tabs:
        for line in t['body'].split('\\\\'):
            cells = [c.strip() for c in line.split('&')]
            if len(cells) < 2:
                continue
            name = strip_cmd(cells[0]).strip()
            if not re.search(r'(估计|系数|债|股|比)', name):
                continue
            vals = [re.sub(r'\$|\^|\{|\}|\\[a-zA-Z]+', '', c).strip() for c in cells[1:]]
            vals = [v for v in vals if re.fullmatch(r'-?\d\.\d+\**', v or '')]
            if vals:
                rows[name][t['label']] = vals[:6]
                break
    for k, v in rows.items():
        print(f'  {k}: ' + ' | '.join(f'{t}={x}' for t, x in v.items()))
    print('  判读：同一设定必须逐位相同；星号差异须由样本/se 解释且在表注写明。')


def check_prose_vs_table(prose_items, tabs):
    print('\n[2] 正文数字 vs 表内数字')
    allt = set()
    for t in tabs:
        allt |= nums(t['body'])
    bad = 0
    for p, s in prose_items:
        for sent in re.split(r'(?<=[。；])', s):
            for v in nums(sent):
                if v in allt:
                    continue
                if abs(v) < 1e-6:
                    continue
                if len(str(v).split('.')[-1]) <= 4 and ',' not in str(v):
                    continue
                bad += 1
                if bad <= 25:
                    print(f'  ⚠ {os.path.basename(p)}: {v} 未在表内出现｜{sent.strip()[:56]}')
    print(f'  合计报警 {bad} 处；先按四型误报（一段引两表/单位换算/小数位/跨表引用）归类，再动手。')


def check_note_cols(tabs):
    print('\n[3] 表注列号 vs 表体列数')
    for t in tabs:
        spec = re.findall(r'\\begin\{tabular\*?\}\{[^}]*\}\{([^}]*)\}|\\begin\{tabular\}\{([^}]*)\}', t['body'])
        if not spec:
            continue
        coldef = ''.join(x for pair in spec for x in pair if x)
        ncol = len(re.findall(r'[lcrX]', coldef))
        note = re.search(r'注：(.{0,600})', t['body'], re.S)
        if not note:
            continue
        cols = [int(x) for x in re.findall(r'列（(\d)）', note.group(1))]
        if not cols:
            continue
        # 双面板表：列号按面板累加，阈值放宽一倍
        panels = len(re.findall(r'面板\s*[A-ZＡ-Ｚ]', t['body']))
        limit = ncol * max(1, panels)
        over = [c for c in cols if c > limit]
        flag = '⚠ 注引列超出表体' if over else 'ok'
        print(f'  {t["label"]:18s} 列{ncol} 面板{panels or 1} 注引列{sorted(set(cols))} {flag}')


def check_labels(tex_files):
    print('\n[4] 图表标签闭环')
    labels, refs = set(), set()
    for p in tex_files:
        s = read(p)
        labels |= set(re.findall(r'\\label\{((?:tab|fig):[^}]+)\}', s))
        refs |= set(re.findall(r'\\(?:ref|tabref|figref|autoref)\{((?:tab|fig):[^}]+)\}', s))
    dangling = refs - labels
    unused = labels - refs
    print(f'  标签 {len(labels)}｜引用 {len(refs)}｜悬空引用 {len(dangling)}｜未被引用 {len(unused)}')
    for x in sorted(dangling):
        print('  ⚠ 悬空:', x)
    for x in sorted(unused):
        print('  ⚠ 未引用:', x)


SYMBOL_HINT = ('denotation', 'symbol', 'notation', 'glossary')


def check_symbols(tex_files):
    print('\n[5] 符号表 vs 正文')
    sm = None
    body = ''
    body_raw = ''
    for p in tex_files:
        s = read(p)
        base = os.path.basename(p).lower()
        if sm is None and (any(h in base for h in SYMBOL_HINT) or '主要符号' in s):
            sm = s
        else:
            body += strip_cmd(s)
            body_raw += s
    if not sm:
        print('  未找到符号表文件，跳过')
        return
    syms = []
    for line in sm.split('\\\\'):
        cells = [c.strip() for c in line.split('&')]
        if len(cells) < 2:
            continue
        tok = re.sub(r'^\$|\$$', '', cells[0]).strip()
        if not tok or len(tok) > 16:
            continue
        if not re.fullmatch(r'[A-Za-z\\][A-Za-z0-9_\{\}\^$\\]*', tok):
            continue
        syms.append(tok)
    syms = sorted(set(syms))
    miss = []
    for s0 in syms:
        base = re.split(r'[_^\{]', s0)[0] or s0
        if base.startswith('\\'):
            if base not in body_raw:
                miss.append(s0)
        elif base not in body:
            miss.append(s0)
    print(f'  符号表 {len(syms)} 项｜正文缺失 {len(miss)} 项')
    for m in miss[:12]:
        print('  ⚠ 正文未见:', m)


def check_fig_size(fig_dir, tex_files):
    print('\n[6] 图件有效字号（A4 正文宽 14.6cm）')
    if not fig_dir or not os.path.isdir(fig_dir):
        print('  未给 --fig-dir，跳过')
        return
    try:
        from PIL import Image
    except Exception:
        print('  缺 PIL，跳过')
        return
    width = {}
    s = ''.join(read(p) for p in tex_files)
    for m in re.finditer(r'\\includegraphics\[[^\]]*width\s*=\s*([\d.]+)?\s*\\(?:linewidth|textwidth)\]\{([^}]+)\}', s):
        width[m.group(2).split('/')[-1]] = float(m.group(1) or 1)
    for m in re.finditer(r'\\includegraphics\[[^\]]*width\s*=\s*([\d.]+)cm\][^{]*\{([^}]+)\}', s):
        width[m.group(2).split('/')[-1]] = None
    for name, frac in sorted(width.items()):
        hit = glob.glob(os.path.join(fig_dir, name + '.png')) + glob.glob(os.path.join(fig_dir, name + '.PNG'))
        if not hit:
            continue
        w, h = Image.open(hit[0]).size
        nat_cm = w / 300 * 2.54
        if frac is None:
            continue
        eff = 14.6 * frac
        # 无法从 PNG 得知原图字号，用保守假定量：以 1% 画布宽的字高估算
        print(f'  {name:16s} 原图 {w}px≈{nat_cm:.1f}cm 排版 {frac:.2f}× → 缩放 {eff/nat_cm:.2f}×；'
              f'若原字号 12pt 则印出 {12*eff/nat_cm:.1f}pt')
    print('  判据：≥7pt 可读；<5pt 必须重绘（砍画布不砍字号）。')


def check_authors(tex_files, bib):
    print('\n[7] 作者称呼（等 / et al.）')
    if not bib or not os.path.exists(bib):
        print('  未给 --bib，跳过')
        return
    b = read(bib)
    keys = {}
    for m in re.finditer(r'@\w+\{([^,]+),(.*?)\n\}', b, re.S):
        au = re.search(r'author\s*=\s*\{(.*?)\},', m.group(2), re.S)
        if not au:
            continue
        raw = re.sub(r'\s+', ' ', au.group(1))
        keys[m.group(1)] = (len([x for x in re.split(r'\s+and\s+', raw) if x.strip()]), raw)
    bad = []
    for p in tex_files:
        s = read(p)
        for m in re.finditer(r'(.{0,16})\\citeyearcn\{([^}]+)\}', s):
            pre, k = m.group(1), m.group(2)
            if k not in keys:
                continue
            n, raw = keys[k]
            cn = bool(re.search(CN, raw))
            if n >= 3 and cn and '等' not in pre:
                bad.append((p, k, n, pre.strip(), '中文≥3 人缺「等」'))
            if n == 2 and not re.search(r'等|和|与|\\&| and ', pre):
                bad.append((p, k, n, pre.strip(), '2 人缺连接词'))
            if n >= 3 and not cn and 'et al' not in pre:
                bad.append((p, k, n, pre.strip(), '英文≥3 缺 et al.'))
    print(f'  可疑 {len(bad)} 处')
    for x in bad[:12]:
        print(f'  ⚠ {os.path.basename(x[0])} {x[1]} n={x[2]} 「{x[3]}」 {x[4]}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tex-dir', default='.')
    ap.add_argument('--fig-dir', default=None)
    ap.add_argument('--bib', default=None)
    ap.add_argument('--only', default=None, help='逗号分隔的检查编号，如 1,3,4')
    a = ap.parse_args()
    tex = sorted(glob.glob(os.path.join(a.tex_dir, '*.tex')))
    if not tex:
        sys.exit('未找到 .tex 文件')
    want = set(a.only.split(',')) if a.only else None

    def run(i, fn, *args):
        if want and str(i) not in want:
            return
        fn(*args)

    tabs = tables(tex)
    run(1, check_cross_table, tabs)
    run(2, check_prose_vs_table, prose(tex), tabs)
    run(3, check_note_cols, tabs)
    run(4, check_labels, tex)
    run(5, check_symbols, tex)
    run(6, check_fig_size, a.fig_dir, tex)
    run(7, check_authors, tex, a.bib)


if __name__ == '__main__':
    main()
