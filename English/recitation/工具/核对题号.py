#!/usr/bin/env python3
"""只读核对英语翻译背诵的 JSON、TeX 和 PDF 题号。"""

from dataclasses import dataclass, field
from itertools import zip_longest
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unicodedata


ROOT = Path(__file__).resolve().parents[1]
VERSIONS = (('默写', 'zh2en'), ('答案', 'ans'), ('回译', 'en2zh'))
VOLUME_SIZE = 10

TEX_NUMBER = re.compile(r'^\s*\\num\{([0-9]+)\}(.*)$')
PDF_NUMBER = re.compile(r'^\s*([0-9]+)\.(?:\s+(.*)|\s*)$')
TEX_SINGLE = re.compile(r'^\s*\{\\LARGE\\bfseries 上海高考高分翻译背诵\s+\\quad\s+([0-9]+)\}')
TEX_VOLUME = re.compile(r'^\s*\\vspace\{[^}]*\}\\noindent\{\\large\\bfseries 第\s+([0-9]+)\s*期')
PDF_SINGLE = re.compile(r'^\s*上海高考高分翻译背诵\s+([0-9]+)\s*$')
PDF_VOLUME = re.compile(r'^\s*第\s+([0-9]+)\s*期')
LEADING_NUMBER = re.compile(r'^(?:\((?P<paren>[0-9]{1,2})\)\s*|(?P<bare>[0-9]{1,2})'
                            r'(?:\s*[、)]\s*|\s*[.:](?!\s*[0-9])\s*|(?P<space>\s+)))(?=\S)')
QUANTITY = re.compile(r'^[0-9]+\s+(?:年|岁|月|日|天|个|名|位|人|次|米|公里|小时|分钟|years?\b|months?\b|days?\b|people\b)', re.I)
CLAUSE_START = re.compile(r'^(?:因(?:为|准备|未|不|缺|受|没)|由于|虽然|尽管|如果)')


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def normalized(text):
    return unicodedata.normalize('NFKC', text).lstrip(' \t\u200b\ufeff')


def compact(text):
    return re.sub(r'\s+', '', normalized(text))


def load_issues(raw, report):
    issues = []
    for path in sorted(raw.glob('*.json')):
        try:
            issue = json.loads(path.read_text(encoding='utf-8'))
            number = int(issue['issue'])
            items = issue['items']
            if number < 1 or path.stem != str(number) or not isinstance(items, list) or not items:
                raise ValueError('文件名应为期号，且 items 应为非空列表')
            if any(not isinstance(item[k], str) for item in items for k in ('zh', 'en')):
                raise ValueError('题干的 zh/en 应为文本')
            numbers = [item['no'] for item in items]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            report.errors.append(f'{path}：无法读取题号数据：{exc}')
            continue
        if any(type(n) is not int or n != i for i, n in enumerate(numbers, 1)):
            report.errors.append(f'{path}：第 {number} 期题号序列应为 1–{len(items)}，实际 {numbers}')
        for i, item in enumerate(items, 1):
            for lang in ('zh', 'en'):
                body = normalized(item[lang])
                prefix = LEADING_NUMBER.match(body)
                if not prefix or QUANTITY.match(body):
                    continue
                label = f'{path}：第 {number} 期第 {i} 题（{lang}）'
                source_number = int(prefix['paren'] or prefix['bare'])
                rest = body[prefix.end():]
                # 并列数字可能是数量；只有空格时，需有中文分句作为依据。
                definite = not rest[0].isdigit() and (not prefix['space'] or
                                                     (lang == 'zh' and CLAUSE_START.match(rest)))
                if source_number == i and definite:
                    report.errors.append(f'{label}重复题号：{body[:45]}')
                else:
                    report.warnings.append(f'{label}待复核：{body[:45]}')
        issues.append(issue)
    if not issues:
        report.errors.append(f'{raw}：没有可校验的期号 JSON')
    return sorted(issues, key=lambda issue: int(issue['issue']))


def answer_text(item):
    # 生成器会各自去掉句末反斜杠，TeX 会把反斜杠加空格排成空格。
    text = item['en'].rstrip('\\')
    if correction := item.get('correction'):
        note = (item.get('editor_note', '原文参考译文有误') or '').rstrip('\\')
        revised = correction.rstrip('\\')
        text = f'原文参考译文（{note}）：{text} 修订：{revised}'
    return compact(re.sub(r'\\(?=\s)', '', text))


def check_layout(lines, location, issues, version, numbers, headings, report):
    expected = []
    expected_headings = []
    for issue in issues:
        n = int(issue['issue'])
        expected_headings.append((n, len(expected)))
        lang = 'en' if version == 'en2zh' else 'zh'
        expected.extend((n, f'第 {i} 题', item[lang], answer_text(item) if version == 'ans' else '')
                        for i, item in enumerate(issue['items'], 1))
        expected.extend((n, name, '', '') for key, name in (('proverb', '谚语'), ('vocab', '本期词汇')) if issue.get(key))

    printed = []
    seen_headings = []
    answer_left = ''
    for where, line in lines:
        if match := headings.match(line):
            seen_headings.append(((int(match[1]), len(printed)), where))
            answer_left = ''
            continue
        if numbers is PDF_NUMBER and printed:
            # pdftotext 的缩进随字体变化；只有与原题或译文对齐的行才视为正文。
            _, parts, start = printed[-1]
            continuation = compact(line)
            if start == where and continuation and len(printed) <= len(expected):
                body = ' '.join(parts)
                rendered = [compact(body)]
                if prefix := LEADING_NUMBER.match(normalized(body)):
                    rendered.append(compact(normalized(body)[prefix.end():]))
                source = compact(expected[len(printed) - 1][2])
                candidates = [continuation]
                # 只有去掉行尾连字符后仍与原文对齐，才按排版断词处理。
                if len(continuation) > 1 and continuation.endswith('-'):
                    candidates.append(continuation[:-1])
                for part in candidates:
                    if any(lead and len(lead) < len(source) and source.startswith((lead + part)[:len(source)])
                           for lead in rendered):
                        parts.append(line.strip() if part == continuation else line.strip()[:-1])
                        break
                    if answer_left.startswith(part):
                        answer_left = answer_left[len(part):]
                        break
                else:
                    part = None
                if part is not None:
                    continue
        if match := numbers.match(line):
            body = (match[2] or '').removeprefix(r'\textbf{')
            if numbers is TEX_NUMBER:
                body = re.sub(r'\\([#%&_\${}])|\\([~^])\{\}', lambda m: m[1] or m[2], body)
            answer_left = expected[len(printed)][3] if len(printed) < len(expected) else ''
            printed.append((int(match[1]), [body], where))

    for want, seen in zip_longest(expected_headings, seen_headings):
        got, where = seen or (None, location)
        if want != got:
            report.errors.append(f'{where}：期号或分期题数错误，应为 {want}，实际 {got}（期号，之前题数）')
            break

    for idx, (target, row) in enumerate(zip_longest(expected, printed), 1):
        got, _, where = row or (None, '', location)
        if idx != got or target is None:
            expected_number = idx if target else '无（多出题号）'
            context = f'第 {target[0]} 期{target[1]}' if target else ''
            report.errors.append(f'{where}：{context}题号序列错误，应为 {expected_number}，实际 {got if row else "缺失"}')
            break
        _, parts, _ = row
        body = normalized(' '.join(parts))
        prefix = LEADING_NUMBER.match(body)
        if not prefix or not target[2]:
            continue
        # 仅当去掉前缀后重新对上 JSON，才把卷面数字判成多印的题号。
        clean = compact(target[2])[:8]
        actual = compact(body)
        after = compact(body[prefix.end():])
        if clean and not actual.startswith(clean) and after.startswith(clean):
            report.errors.append(f'{where}：第 {target[0]} 期{target[1]}重复题号：{idx}. {body[:45]}')


def check_tex_text(text, path, issues, version, mode, report):
    lines = ((f'{path}:{i}', line) for i, line in enumerate(text.splitlines(), 1))
    check_layout(lines, str(path), issues, version, TEX_NUMBER,
                 TEX_VOLUME if mode == 'volume' else TEX_SINGLE, report)


def check_pdf_text(text, path, issues, version, mode, report):
    before = len(report.errors)
    pages = text.split('\f')
    if not pages[-1].strip():
        pages.pop()
    numbered_pages = [(f'{path} 第 {i} 页', page) for i, page in enumerate(pages, 1)]
    if mode == 'volume':
        lines = ((where, line) for where, page in numbered_pages for line in page.splitlines())
        check_layout(lines, str(path), issues, version, PDF_NUMBER, PDF_VOLUME, report)
    else:
        if len(pages) != len(issues):
            report.errors.append(f'{path}：应有 {len(issues)} 页，实际 {len(pages)} 页')
        for (where, page), issue in zip(numbered_pages, issues):
            check_layout(((where, line) for line in page.splitlines()), where, [issue], version,
                         PDF_NUMBER, PDF_SINGLE, report)
    return len(report.errors) != before


def check_library(root, report):
    issues = load_issues(root / '原文', report)
    if not issues:
        return 0, 0, 0
    sets = [(f"recitation_{d['issue']}", [d], 'single') for d in issues]
    for i in range(0, len(issues), VOLUME_SIZE):
        group = issues[i:i + VOLUME_SIZE]
        first, last = int(group[0]['issue']), int(group[-1]['issue'])
        sets.append((f'recitation_bundle_{first:03d}_{last:03d}', group, 'volume'))

    tex_count = pdf_count = 0

    def check_pdf(path, group, version, mode):
        nonlocal pdf_count
        try:
            if not path.is_file():
                raise FileNotFoundError('文件缺失')
            text = subprocess.run(['pdftotext', '-enc', 'UTF-8', '-layout', str(path), '-'],
                                  check=True, capture_output=True, encoding='utf-8').stdout
        except subprocess.CalledProcessError as exc:
            report.errors.append(f'{path}：无法抽取 PDF 文字：{exc.stderr.strip()}')
        except (OSError, UnicodeError) as exc:
            report.errors.append(f'{path}：无法读取 PDF：{exc}')
        else:
            pdf_count += 1
            check_pdf_text(text, path, group, version, mode, report)

    for folder, version in VERSIONS:
        for name, group, mode in sets:
            base = f'{name}_{version}'
            tex = root / '源码' / f'{base}.tex'
            try:
                text = tex.read_text(encoding='utf-8')
            except (OSError, UnicodeError) as exc:
                report.errors.append(f'{tex}：无法读取 LaTeX：{exc}')
            else:
                tex_count += 1
                check_tex_text(text, tex, group, version, mode, report)
            check_pdf(root / folder / f'{base}.pdf', group, version, mode)
        check_pdf(root / '合订' / f'合并打印版_{folder}.pdf', issues, version, 'merged')
    return len(issues), tex_count, pdf_count


def main():
    if not shutil.which('pdftotext'):
        print('找不到 pdftotext，请先安装 Poppler。', file=sys.stderr)
        return 1
    report = Report()
    issues, tex, pdf = check_library(ROOT, report)
    for message in report.warnings:
        print(message)
    for message in report.errors:
        print(message, file=sys.stderr)
    print(f'已检查 {issues} 期 JSON、{tex} 份 LaTeX、{pdf} 份 PDF：'
          f'{len(report.errors)} 处错误，{len(report.warnings)} 处待复核。')
    return int(bool(report.errors))


if __name__ == '__main__':
    sys.exit(main())
