#!/usr/bin/env python3
"""开源前泄露自检：把你的论文原文与技能目录做 n-gram 重合比对。

用法:
  python3 leak_scan.py --ref 论文.tex --dir ~/.dsh/skills --n 10
  python3 leak_scan.py --ref 论文.pdf --dir . --n 8      # PDF 需 pymupdf

判定: n=10 命中 => 整句被引用，必须改写；n=8 命中 => 多为方法术语，人工判断。
退出码: 0 无重合 / 1 有重合 / 10 参数错误。
"""
import argparse, os, re, sys, collections

CJK = re.compile(r'[\u4e00-\u9fff]')
EXTS = {'.md', '.py', '.json', '.yml', '.yaml', '.tex', '.txt', '.csv'}
SKIP = {'.venv', 'node_modules', '__pycache__', '.git', 'dist', 'build'}
BOM = '\ufeff'


def read_ref(path):
    if path.lower().endswith('.pdf'):
        import fitz  # pymupdf
        return ''.join(p.get_text() for p in fitz.open(path))
    return open(path, encoding='utf-8', errors='ignore').read()


def shingles(text, n):
    out = set()
    for run in re.findall(r'[\u4e00-\u9fff]{%d,}' % (n + 2), text):
        out.update(run[i:i + n] for i in range(len(run) - n + 1))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ref', required=True, help='论文原文（.tex/.txt/.md/.pdf）')
    ap.add_argument('--dir', default='.', help='被检查目录，默认当前目录')
    ap.add_argument('--n', type=int, default=10, help='汉字 n-gram 长度，默认 10')
    ap.add_argument('--show', type=int, default=3, help='每个文件展示几条样例')
    a = ap.parse_args()
    if not os.path.exists(a.ref):
        print('找不到 --ref:', a.ref); return 10
    ref = shingles(read_ref(a.ref), a.n)
    rows = []
    for dp, dn, fn in os.walk(a.dir):
        dn[:] = [d for d in dn if d not in SKIP]
        for f in fn:
            if os.path.splitext(f)[1] not in EXTS:
                continue
            p = os.path.join(dp, f)
            try:
                s = open(p, encoding='utf-8', errors='ignore').read()
            except Exception:
                continue
            if not CJK.search(s):
                continue
            hit = collections.Counter()
            for run in re.findall(r'[\u4e00-\u9fff]{%d,}' % (a.n + 2), s):
                for i in range(len(run) - a.n + 1):
                    g = run[i:i + a.n]
                    if g in ref:
                        hit[g] += 1
            if hit:
                rows.append((sum(hit.values()), os.path.relpath(p, a.dir), hit))
    rows.sort(reverse=True)
    print(f'n={a.n}：{len(rows)} 个文件存在重合')
    for cnt, p, hit in rows:
        print(f'\n{cnt:>4} 处  {p}')
        for g, k in hit.most_common(a.show):
            print(f'        {g}  ×{k}')
    return 1 if rows else 0


if __name__ == '__main__':
    sys.exit(main())
