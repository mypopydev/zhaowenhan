# -*- coding: utf-8 -*-
r"""生成真题出处按试卷.py —— 把 README 的两档高考出处台账按「试卷」重排成
`../真题出处按试卷.md`。

用法：
    python3 工具/生成真题出处按试卷.py
    make sourcemap           # papers/ 或 源码/ 下的一键入口

设计要点
1. **README.md 是唯一真值源**。本脚本只读 README 的两张表：
     「### 能考据到的高考出处」表（表头 `| 本库题目 | 出处 | 关系 |`）
     「**① 机判报了、但未计入本表的题位**」台账（表头 `| 机判报过的题位 | 机判出处 | 为什么不计入 |`）
   边界一律按**表头定位**，不写死行号——README 增删行不会让解析串位。
2. **一道真题 = 一个出处单元格全文**。少数单元格本身列了多个真题
   （如「2008 陕西卷（文）／2013 湖北卷（文）／…」），按 README 口径保留原文不拆分，
   这正是「105 道真题」按出处文本去重的数法。
3. 全表的每一行、每个统计数字、乃至末尾「规律」段的具体数字都由 README 现态现算，
   **输出里没有任何硬编码的份数/日期/批次**：改了 README 再跑一次即与 README 同步，
   同一状态下重复运行产物逐字节相同（幂等）。
4. 表格里不出现裸 `|`（出处中的绝对值等一律走 LaTeX  `\lvert…\rvert` 或全角／斜杠），
   每张表的列数固定；这与 README 转 tex 的渲染要求一致。

退出码：正常 0；README 里找不到两处表头则抛 AssertionError（宁可报错也不静默出错表）。
"""
import io
import os
import re
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
PAPERS = os.path.normpath(os.path.join(HERE, '..'))
README = os.path.join(PAPERS, 'README.md')
OUT = os.path.join(PAPERS, '真题出处按试卷.md')
L = io.open(README, encoding='utf-8').read().split('\n')


# ----------------------------------------------------------------- 数据段定位（按表头，不写死行号）
def bounds():
    reg_head = next((i for i, l in enumerate(L) if l.startswith('| 本库题目 | 出处')), None)
    non_head = next((i for i, l in enumerate(L) if l.startswith('| 机判报过的题位')), None)
    if reg_head is None or non_head is None:
        raise AssertionError('README 里找不到真题出处表或①机判未计入台账的表头')
    reg_end = next(i for i in range(reg_head + 1, len(L))
                   if L[i].startswith('**① 机判报了') or L[i].startswith('### '))
    non_end = next(i for i in range(non_head + 1, len(L)) if L[i].startswith('### '))
    return L[reg_head + 1:reg_end], L[non_head + 1:non_end]


REG, NON = bounds()
SECTION_TITLE = next((l for l in L if l.startswith('### 能考据到的高考出处')),
                     '### 能考据到的高考出处')


def datarows(seg):
    return [l for l in seg if l.startswith('|') and not re.match(r'^\|\s*-', l)
            and not l.startswith('| 本库题目') and not l.startswith('| 机判报过的题位')]


def cols(r):
    return [x.strip() for x in r.split('|')]


def clean(s):
    return s.replace('**', '').strip()


def locs(cell):
    """本库题位单元格 → 紧凑题位列表（覆盖「第 N 题」「附加 N 题」「附加题第 N 题」三种写法）"""
    out = []
    for m in re.finditer(r'高一(\d+|[abc])\s*(?:第\s*(\d+)\s*题|附加(?:题)?\s*第?\s*(\d+)\s*题|附加\s*(\d+)\s*题)', cell):
        v, q, f = m.group(1), m.group(2), (m.group(3) or m.group(4))
        out.append(f'{v}#{q}' if q else f'{v}附{f}')
    return out


REG_REL = ('原题照录', '改编', '借定义', '借同一对集合另问', '借同一对集合',
           '同构改编', '两种改法', '借了真题第一集合', '互为逐字同题', '逐字同题')
NON_REL = ('只共套话', '只共开头', '同模板变式', '机判命中同型真题', '按 145 成例',
           '不扩表', '题干逐字全同', '各只共用')


def norm_rel(raws, tier):
    """把台账里自由书写的「关系／为什么不计入」压成标准类型词。"""
    out = []
    for s in raws:
        if tier == 'reg' and '借' in s and '定义' in s and '借定义' not in out:
            out.append('借定义')
        for w in (REG_REL if tier == 'reg' else NON_REL):
            if w in s and w not in out:
                out.append(w)
    if out:
        return '/'.join(out[:3])
    return '只共片段' if '只共' in ' '.join(raws) else '详注'


def parse_src(src):
    """出处全文 → (卷名分组键, 年份, 展示名)"""
    s = re.sub(r'[“"].*$', '', clean(src)).strip()
    m = re.match(r'((?:19|20)\d{2})\s*年?\s*(.*)', s)
    y = int(m.group(1)) if m else 0
    rest = m.group(2).strip() if m else s
    cut = re.search(r'第\s*\d+\s*题|填空\s*\d*|选择\s*\d*|单选\s*\d*|解答\s*\d*|选考|选做', rest)
    grp = re.sub(r'\s+', ' ', (rest[:cut.start()] if cut else rest)).strip()
    return grp, y, s


def major(grp):
    """卷名分组键 → 大卷种（把文理括号、全国系各卷并到一起）"""
    g = re.sub(r'[（(].*$', '', grp).strip()
    g = re.sub(r'\s+', ' ', g).strip()
    if g.startswith('全国') or any(k in g for k in ['新高考', '新课标', '大纲', '三南', '海南宁夏']):
        return '全国卷系'
    if '山东' in g:
        return '山东卷'
    if '广东' in g:
        return '广东卷'
    return g or grp[:8]


AGG = collections.OrderedDict()


def put(src, ls, reason, tier):
    grp, y, disp = parse_src(src)
    d = AGG.setdefault(disp, {'grp': grp, 'year': y, 'reg': [], 'non': [], 'raw': []})
    (d['reg'] if tier == 'reg' else d['non']).extend(ls)
    d['raw'].append(clean(reason))


for r in datarows(REG):
    c = cols(r)
    if len(c) >= 4:
        put(c[2], locs(c[1]), c[3], 'reg')
for r in datarows(NON):
    c = cols(r)
    if len(c) >= 4:
        put(c[2], locs(c[1]), c[3], 'non')


def dedup(xs):
    return '、'.join(dict.fromkeys(xs))


def disp_of(key):
    return re.sub(r'^(?:19|20)\d{2}\s*年?\s*', '', key)


S = collections.defaultdict(list)
for key, d in AGG.items():
    S[major(d['grp'])].append((key, d))
sec_order = sorted(S, key=lambda k: (-len(S[k]), k))

reg_rows = len(datarows(REG))
non_rows = len(datarows(NON))
reg_locs = sum(len(d['reg']) for d in AGG.values())
reg_papers = sum(1 for d in AGG.values() if d['reg'])
non_papers = sum(1 for d in AGG.values() if not d['reg'] and d['non'])

o = []
w = o.append

w('# 高考真题出处映射表（按试卷重排）\n')
w('> **本文件由 `工具/生成真题出处按试卷.py` 从 `README.md` 现态即时派生，`README.md` 仍是唯一真值源。**')
w('> 这里只是把 README 里按年份、逐行登记的两张台账改按「试卷（真题）」重排，便于按高考卷检索；')
w('> 不新增、不改写任何判定。改了 README 后跑一次 `make sourcemap` 即刷新，')
w('> 因此本表不会与 README 脱节，同一状态下重复运行产物逐字节相同。\n')
w(f'> 数据来源：`README.md` 的「{SECTION_TITLE.lstrip("# ").strip()}」表，')
w('> 与紧随其后的「**① 机判报了、但未计入本表的题位**」台账。\n')

w('## 口径\n')
w('- 主键＝**一道真题（试卷名＋题号）**；按「大卷种」分节，节内按试卷名聚拢＋年份降序。')
w('- 题位记号：`30#12`＝高一30 第12题，`b#11`＝高一b 第11题，`35附20`＝高一35 附加20题。')
w('- **档**：「登记」＝人工认定共享真题核心设定、计入真题出处表；「未计入」＝机判报了相似，')
w('  但判为只共套话／同模板变式／按 145 成例不扩出处表，只留在待核台账。')
w('- 「关系／不计入原因」列是**归一后的类型词**（原题照录／改编／借定义／只共套话／按 145 成例 …）；')
w('  台账里的完整说明、公共子串与逐条证据见 README 原表。')
w('- 少数出处单元格本身列了多个真题（如「2008 陕西卷（文）／2013 湖北卷（文）／2018 浙江卷／')
w('  2008 四川卷（理）单选」），本表按 README 口径**保留原文不拆分**——这正是「真题道数」')
w('  按出处文本去重的数法。\n')

w('## 大卷种总览\n')
w('| 大卷种 | 真题数 | 登记 | 未计入 | 登记题位 | 年份跨度 |')
w('|---|---|---|---|---|---|')
for sec in sec_order:
    rows = S[sec]
    nreg = sum(1 for _, d in rows if d['reg'])
    nloc = sum(len(dict.fromkeys(d['reg'])) for _, d in rows if d['reg'])
    yrs = [d['year'] for _, d in rows if d['year']]
    span = f'{min(yrs)}–{max(yrs)}' if yrs else '—'
    w(f'| {sec} | {len(rows)} | {nreg} | {len(rows) - nreg} | {nloc} | {span} |')
w('')

w('## 完整映射表（按试卷分节）\n')
for sec in sec_order:
    rows = S[sec]
    nreg = sum(1 for _, d in rows if d['reg'])
    w(f'### {sec}（{len(rows)} 道：登记 {nreg}／未计入 {len(rows) - nreg}）\n')
    w('| 试卷·题号 | 年份 | 档 | 本库题位 | 关系／不计入原因 |')
    w('|---|---|---|---|---|')
    for key, d in sorted(rows, key=lambda kv: (kv[1]['grp'], -kv[1]['year'], kv[0])):
        is_reg = bool(d['reg'])
        ls = dedup(d['reg']) if is_reg else dedup(d['non'])
        why = norm_rel(d['raw'], 'reg' if is_reg else 'non')
        w(f'| {disp_of(key)} | {d["year"]} | {"登记" if is_reg else "未计入"} | {ls} | {why} |')
    w('')

w('## 统计与校验\n')
w(f'- 登记：{reg_rows} 行 / {reg_locs} 题位 / {reg_papers} 道真题')
w(f'- 未计入：{non_rows} 行 / {non_papers} 道真题')
w(f'- 去重真题合计 **{len(AGG)}** 道，大卷种 **{len(S)}** 类。')
w('- 这三个数由 `工具/计数核对.py` 逐行守住；本表的分节统计与它同源，改 README 后两处一起变。\n')

# ---- 末尾「规律」段也全部现算，避免加卷后留下一串过期数字 ----
w('## 按试卷看重排后浮现的规律\n')
top = sec_order[0]
trows = S[top]
tnreg = sum(len(dict.fromkeys(d['reg'])) for _, d in trows if d['reg'])
tyrs = [d['year'] for _, d in trows if d['year']]
pct = round(100 * tnreg / reg_locs) if reg_locs else 0
w(f'- **{top}一家独大**：{len(trows)} 道真题、{tnreg} 个登记题位，占全部登记题位的约 {pct}%；'
  f'年份跨度 {min(tyrs)}–{max(tyrs)}。')

hot = sorted(((dedup(d['reg']), disp_of(k)) for k, d in AGG.items() if d['reg']),
             key=lambda x: (-len(x[0].split('、')), x[1]))
hot = [(n, name) for n, name in hot if len(n.split('、')) >= 3][:6]
w('- **被复用最多的单道真题**（按登记题位数）：' +
  '、'.join(f'{name}（{len(n.split("、"))} 题位）' for n, name in hot) + '。')

nontop = sorted(((sum(1 for _, d in S[s] if not d['reg'] and d['non']), s) for s in S),
                reverse=True)[:2]
w(f'- **「未计入」集中在{"与".join(s for n, s in nontop if n)}**'
  f'（{" + ".join(str(n) for n, s in nontop)} = {sum(n for n, s in nontop)}/{non_papers}）：'
  '145 卷起机判命中一律按成例不扩出处表。')
zero = [s for s in sec_order if all(d['reg'] for _, d in S[s])]
w(f'- 全部为「登记」、零未计入的卷种：{"、".join(zero) if zero else "（无）"}。')

io.open(OUT, 'w', encoding='utf-8').write('\n'.join(o) + '\n')
print(f'✅ 已生成 {os.path.relpath(OUT, PAPERS)}：'
      f'{reg_rows} 登记行 / {reg_locs} 题位 / {reg_papers} 道 + '
      f'{non_rows} 未计入行 / {non_papers} 道 = {len(AGG)} 道真题，{len(S)} 类大卷种')
