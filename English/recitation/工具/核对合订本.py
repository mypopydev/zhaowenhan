#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""核对合订本.py —— 独立核对 `合订/` 下三份全库合订本（本地或远端 git blob）

用法
----
    python3 工具/核对合订本.py              # 核对本地 合订/
    python3 工具/核对合订本.py --remote     # 核对 origin/master 上的远端 blob

核对项（口径与 `工具/合并打印版.py` 的生成逻辑严格一致）
--------------------------------------------------------
  1. 三份各 98 页 / 98 书签；
  2. 书签期号序列 = 三版单期期号交集、**按数值升序**（38–138，缺期 97／109／137 如实跳过）；
  3. 书签起页 1→98 连续递增、每个书签落点都在页范围内；
  4. 三版期号集合完全一致；
  5. **逐页逐字**：合并件每页与对应单期成品页用 `pdftotext` 比对（两侧同一抽取器，
     可查出页序错位，比「整篇字符数相等」更严）；
  6. `--remote` 时另比对远端 blob 与本地文件是否逐字节一致。

⚠ 期号排序是本脚本最要紧的一条
--------------------------------
  单期文件名是 `recitation_<期号>_*.pdf`，`sorted(glob.glob(...))` 给的是**字典序**：
  三位数期号会排到两位数之前（`recitation_100…` < `recitation_38…`），
  与生成脚本按 `int` 数值升序拼接的页序不符，逐页比对第一页就错位。
  2026-11-30 核对远端时踩过一次（报「0 字符不一致」），故本脚本统一用
  `sorted(int)` 取期号，绝不用文件名排序。见 `issues()`。

退出码：全部一致 0；任一不符 1。
"""
import glob
import io
import os
import re
import subprocess
import sys
import tempfile

from pypdf import PdfReader

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.normpath(os.path.join(HERE, '..'))
REPO = os.path.normpath(os.path.join(REC, '..', '..'))
OUT_DIR = os.path.join(REC, '合订')

VERSIONS = [
    ('默写', '默写', '_zh2en.pdf', '合并打印版_默写.pdf'),
    ('答案', '答案', '_ans.pdf', '合并打印版_答案.pdf'),
    ('回译', '回译', '_en2zh.pdf', '合并打印版_回译.pdf'),
]
SINGLE_RE = re.compile(r'^recitation_(\d+)_')
BOOKMARK_RE = re.compile(r'^第 (\d+) 期')


def singles(src_dir, suffix):
    """单期成品 {期号(int): 路径}；`recitation_bundle_*` 不合纯数字段正则，天然排除。"""
    out = {}
    for p in glob.glob(os.path.join(REC, src_dir, 'recitation_*' + suffix)):
        m = SINGLE_RE.match(os.path.basename(p))
        if m:
            out[int(m.group(1))] = p
    return out


def issues_of(smaps):
    """三版期号交集，**按数值升序**——这是本脚本的核心口径，见文件头。"""
    common = set.intersection(*[set(d) for d in smaps.values()])
    return sorted(common)  # int → 数值升序；不要改成文件名排序


def page_texts(path):
    out = subprocess.run(['pdftotext', path, '-'], capture_output=True, text=True).stdout
    pages = [p.strip() for p in out.split('\f')]
    while pages and not pages[-1]:
        pages.pop()
    return pages


def remote_pdfs(tmpdir):
    """从 origin/master 的 blob 取出三份合订本到临时目录（二进制安全）。"""
    out = {}
    for label, _, _, outname in VERSIONS:
        rel = 'English/recitation/合订/' + outname
        dst = os.path.join(tmpdir, outname)
        r = subprocess.run(['git', '-C', REPO, 'cat-file', 'blob', 'origin/master:' + rel],
                           capture_output=True)
        if r.returncode != 0:
            sys.exit('❌ 取远端 blob 失败：%s' % rel)
        with io.open(dst, 'wb') as fh:
            fh.write(r.stdout)
        out[label] = dst
    return out


def md5(path):
    import hashlib
    return hashlib.md5(io.open(path, 'rb').read()).hexdigest()


def main():
    remote = '--remote' in sys.argv[1:]
    smaps = {}
    for label, src_dir, suffix, _ in VERSIONS:
        smaps[label] = singles(src_dir, suffix)
    issues = issues_of(smaps)
    if not issues:
        sys.exit('❌ 三版目录里没有共同的单期 PDF，先跑 make')
    missing = [n for n in range(min(issues), max(issues) + 1) if n not in issues]
    print('期号 %d 个（%d–%d），按数值升序；区间内缺期：%s' %
          (len(issues), min(issues), max(issues), '、'.join(map(str, missing)) or '无'))
    print('核对来源：%s\n' % ('远端 origin/master 的 git blob' if remote else '本地 合订/'))

    fail = []
    with tempfile.TemporaryDirectory() as tmpdir:
        remote_map = remote_pdfs(tmpdir) if remote else {}
        sets = []
        for label, _, _, outname in VERSIONS:
            local = os.path.join(OUT_DIR, outname)
            pdf = remote_map.get(label, local)
            r = PdfReader(pdf)
            marks = r.outline
            titles = [it.title for it in marks]
            nums = [int(BOOKMARK_RE.match(t).group(1)) for t in titles
                    if BOOKMARK_RE.match(t)]
            pages = [r.get_destination_page_number(it) + 1 for it in marks]
            sets.append(set(nums))

            print('  【%s】%d 页 / %d 书签' % (label, len(r.pages), len(marks)))
            checks = [
                ('页数 = 期数', len(r.pages) == len(issues)),
                ('书签数 = 期数', len(marks) == len(issues)),
                ('书签期号序列 == 数值升序期号', nums == issues),
                ('书签起页连续递增', all(pages[i] + 1 == pages[i + 1]
                                       for i in range(len(pages) - 1))),
                ('首书签落在第 1 页', pages[0] == 1),
                ('书签落点均在页范围内', all(1 <= p <= len(r.pages) for p in pages)),
                ('区间内缺期都不在书签里', all(x not in nums for x in missing)),
            ]
            for name, ok in checks:
                print('    %s %s' % ('✅' if ok else '❌', name))
                if not ok:
                    fail.append('%s：%s' % (label, name))

            # 逐页逐字：合并件页序必须按数值升序的 issues 拼
            mp = page_texts(pdf)
            i, nchar, ok = 0, 0, True
            for n in issues:
                sp = page_texts(smaps[label][n])
                for k, src in enumerate(sp):
                    if i + k >= len(mp) or mp[i + k] != src:
                        ok = False
                        break
                    nchar += len(src)
                if not ok:
                    break
                i += len(sp)
            ok = ok and i == len(mp)
            print('    %s 逐页逐字：远端/本地 %d 页 vs 来源累计 %d 页，%d 字符' %
                  ('✅' if ok else '❌', len(mp), i, nchar))
            if not ok:
                fail.append('%s：逐页逐字不一致' % label)

            if remote:
                same = md5(pdf) == md5(local)
                print('    %s 远端 blob 与本地文件逐字节一致（%s）' %
                      ('✅' if same else '❌', md5(pdf)[:12]))
                if not same:
                    fail.append('%s：远端与本地字节不一致' % label)
            print()

        print('  %s 三版期号集合完全一致（共 %d 期）' %
              ('✅' if sets[0] == sets[1] == sets[2] else '❌', len(sets[0])))
        if not (sets[0] == sets[1] == sets[2]):
            fail.append('三版期号集合不一致')

    print('结论：' + ('✅ 全部核对通过' if not fail else '❌ 未通过：' + '；'.join(fail)))
    sys.exit(1 if fail else 0)


if __name__ == '__main__':
    main()
