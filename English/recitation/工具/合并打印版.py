#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""合并打印版.py —— 把英语链三版的**单期成品 PDF** 各拼成一份全库合订本

用法
----
    python3 工具/合并打印版.py        # → 合订/合并打印版_{默写,答案,回译}.pdf
    make bundle                      # 上面这一步

与「合册」的区别
----------------
  · `生成tex.py --bundle 10` 生成的**合册**是 XeLaTeX 重排的分册（每 10 期一册，
    册内题号连续、每期小标题），十册三版共 30 份；
  · 本脚本是**全库一份**的合订本，照 Mathematics/papers/工具/合并试卷.py 的口径：
    只把已有成品 PDF 用 pypdf 逐页拼接、不新增 tex、不重排、不动任何既有产物，
    每期加一个 PDF 书签便于电脑上跳转。

约定
----
  · 期号集合取三版目录的**交集**，用 `recitation_(\\d+)_` 精确匹配文件名
    （`recitation_bundle_*` 不含纯数字段，天然排除；也避开 10 册合册）。
  · 按期号数值升序；缺期（97、109、137）如实跳过，不按连续区间硬生成。
  · 每期单期 PDF 均为 1 页，故每版合订本页数 = 期数；仍按来源实际页数累加，
    不写死「1 页」这个前提。
  · 书签名「第 N 期 · 标题」，标题取 原文/<N>.json 的 title；缺 json 时回退为「第 N 期」。
  · 自校验三条（与数学合订本同一口径）：页数吻合、书签数吻合、
    **pdftotext 逐页逐字**比对合并件与来源（防止页序错位/漏页）；
    两侧都用同一支抽取器，比「整篇字符数相等」更严。

为什么不用 `--bundle 98` 重排
----------------------------
  会把 98 期塞进一份 tex（XeTeX 单文件内存/编译时间有风险），且新增 tex 会被
  Makefile 的 `$(PDF)` 纳入 `make check`，而 check 对 *bundle* 只允许 1–12 页 → 必然报红。
"""
import glob
import io
import json
import os
import re
import subprocess
import sys

from pypdf import PdfReader, PdfWriter

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.normpath(os.path.join(HERE, '..'))
OUT_DIR = os.path.join(REC, '合订')
RAW = os.path.join(REC, '原文')

# 三版：输出名后缀 → (来源目录, 单期 PDF 后缀, 合订本文件名, 用途)
VERSIONS = [
    ('默写', '默写', '_zh2en.pdf', '合并打印版_默写.pdf', '中 → 英（英文留空）'),
    ('答案', '答案', '_ans.pdf', '合并打印版_答案.pdf', '中英对照（背诵 · 答案）'),
    ('回译', '回译', '_en2zh.pdf', '合并打印版_回译.pdf', '英 → 中（中文留空）'),
]

SINGLE_RE = re.compile(r'^recitation_(\d+)_')


def singles(src_dir, suffix):
    """单期 PDF 的 {期号: 路径}，排除 recitation_bundle_* 合册。"""
    out = {}
    for p in glob.glob(os.path.join(REC, src_dir, 'recitation_*' + suffix)):
        m = SINGLE_RE.match(os.path.basename(p))
        if m:
            out[int(m.group(1))] = p
    return out


def title_of(n):
    """第 N 期的书签名；标题取 json，缺则回退。"""
    fp = os.path.join(RAW, '%d.json' % n)
    t = ''
    if os.path.exists(fp):
        try:
            t = (json.load(io.open(fp, encoding='utf-8')).get('title') or '').strip()
        except Exception:
            pass
    return ('第 %d 期 · %s' % (n, t)) if t else ('第 %d 期' % n)


def page_texts(path):
    """抽一份 PDF 的逐页文本（按分页符切；末尾空元素去掉）。"""
    out = subprocess.run(['pdftotext', path, '-'], capture_output=True, text=True).stdout
    pages = [p.strip() for p in out.split('\f')]
    while pages and not pages[-1]:
        pages.pop()
    return pages


def verify(merged, keep):
    """逐页比对：合并件的每一页必须与来源 PDF 的对应页逐字相同。

    两侧都用 pdftotext（同一支抽取器），比「整篇字符数相等」更严——
    整篇相等理论上可能掩盖「两页对调」（同页文本完全相同时）。
    """
    mp = page_texts(merged)
    i, nchar = 0, 0
    for n, f in keep:
        sp = page_texts(f)
        for k, src in enumerate(sp):
            if i + k >= len(mp):
                return False, '合并件页数不足：第 %d 期第 %d 页找不到对应页' % (n, k + 1)
            if mp[i + k] != src:
                return False, ('第 %d 期第 %d 页与合并件第 %d 页不一致' %
                               (n, k + 1, i + k + 1))
            nchar += len(src)
        i += len(sp)
    if i != len(mp):
        return False, '合并件多出 %d 页' % (len(mp) - i)
    return True, '%d 页逐字相同、合计 %d 字符' % (len(mp), nchar)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    # 期号取三版交集，保证三份合订本覆盖完全相同的一组期
    sets = [set(singles(d, suf)) for _, d, suf, _, _ in VERSIONS]
    issues = sorted(set.intersection(*sets))
    if not issues:
        sys.exit('❌ 三版目录里没有共同的单期 PDF，先跑 make')
    missing = [n for n in range(min(issues), max(issues) + 1) if n not in issues]
    print('期号 %d 个（%d–%d）；区间内缺期：%s' %
          (len(issues), min(issues), max(issues), '、'.join(map(str, missing)) or '无'))

    for label, src_dir, suffix, outname, purpose in VERSIONS:
        smap = singles(src_dir, suffix)
        keep = [(n, smap[n]) for n in issues]
        out = os.path.join(OUT_DIR, outname)

        w = PdfWriter()
        rows = []
        for n, f in keep:
            r = PdfReader(f)
            start = len(w.pages)
            for p in r.pages:
                w.add_page(p)
            w.add_outline_item(title_of(n), start)
            rows.append((n, len(r.pages), start + 1))
        total = len(w.pages)
        w.add_metadata({
            '/Title': '上海高考高分翻译背诵 · %s 全库 %d 期合订（%d 页）'
                      % (label, len(keep), total),
            '/Subject': purpose + '；按期号升序，每期独立页码，缺期如实跳过',
            '/Creator': 'English/recitation · 工具/合并打印版.py',
        })
        with io.open(out, 'wb') as fh:
            w.write(fh)

        # 自校验：页数、书签数、逐页逐字
        chk = PdfReader(out)
        marks = chk.outline
        n_marks = len(marks) if marks else 0
        head = '  【%s】%d 期 / %d 页；书签 %d 个' % (label, len(keep), len(chk.pages), n_marks)
        if len(chk.pages) != total or n_marks != len(keep):
            sys.exit('❌ %s 自校验失败：页数或书签数与预期不符' % label)
        ok, msg = verify(out, keep)
        if not ok:
            sys.exit('❌ %s 逐页比对失败：%s' % (label, msg))
        print(head)
        print('     逐页比对：%s' % msg)
        print('     起页：第 %d 期起第 %d 页 … 第 %d 期起第 %d 页' %
              (rows[0][0], rows[0][2], rows[-1][0], rows[-1][2]))

    print('✅ 已生成 合订/ 下三份全库合订本（未改动任何既有产物）')


if __name__ == '__main__':
    main()
