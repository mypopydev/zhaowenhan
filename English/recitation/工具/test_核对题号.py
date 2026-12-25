import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from 核对题号 import Report, check_library, check_pdf_text, check_tex_text, load_issues


def issue(number, *items, **tails):
    return {'issue': str(number), 'items': [
        {'no': i, 'zh': text, 'en': 'The sentence is correct.'}
        for i, text in enumerate(items, 1)
    ], **tails}


class QuestionNumbersTest(unittest.TestCase):
    def setUp(self):
        self.report = Report()
        self.pdf = Path('答案/测试卷.pdf')

    def test_pdf_reports_extra_number_in_single_and_volume(self):
        issues = [issue(38, '示例题干。'), issue(42, '因准备不充分，项目推迟。')]
        self.assertTrue(check_pdf_text('上海高考高分翻译背诵 42\n1. 1 因准备不充分，项目推迟。\f',
                                       self.pdf, issues[1:], 'ans', 'single', self.report))
        self.assertTrue(check_pdf_text('第 38 期 标题\n1. 示例题干。\f第 42 期 标题\n2. 1 因准备不充分，项目推迟。\f',
                                       self.pdf, issues, 'ans', 'volume', self.report))
        self.assertEqual(len(self.report.errors), 2)
        self.assertIn('第 1 页', self.report.errors[0])
        self.assertIn('第 2 页', self.report.errors[1])
        self.assertIn('第 42 期第 1 题', self.report.errors[1])
        self.assertIn('重复题号', self.report.errors[1])

    def test_single_pdf_rejects_wrong_number_sequences(self):
        issues = [issue(42, '甲题', '乙题', '丙题')]
        for numbers in ([1, 3], [1, 2, 2], [1, 3, 2]):
            with self.subTest(numbers=numbers):
                report = Report()
                text = '上海高考高分翻译背诵 42\n' + '\n'.join(f'{n}. 题干' for n in numbers)
                self.assertTrue(check_pdf_text(text, self.pdf, issues, 'ans', 'single', report))
                self.assertIn('题号序列', '\n'.join(report.errors))

    def test_volume_cannot_restart_numbering_on_next_page(self):
        issues = [issue(42, '甲题', '乙题')]
        text = '第 42 期 标题\n1. 甲题\f1. 乙题\f'
        self.assertTrue(check_pdf_text(text, self.pdf, issues, 'ans', 'volume', self.report))
        self.assertIn('第 2 页', '\n'.join(self.report.errors))

    def test_merged_rejects_swapped_issues_with_equal_item_counts(self):
        issues = [issue(42, '甲题'), issue(44, '乙题')]
        text = '上海高考高分翻译背诵 44\n1. 乙题\f上海高考高分翻译背诵 42\n1. 甲题\f'
        self.assertTrue(check_pdf_text(text, self.pdf, issues, 'ans', 'merged', self.report))
        self.assertIn('期号', '\n'.join(self.report.errors))

    def test_pdf_accepts_numbers_in_text_and_counts_tail_blocks(self):
        cases = [('1 年后再来。', '2.5 公里。', '2026 年上映。'),
                 ('1 岁时就会走路了。', '2 个苹果。', '3000 人到场。')]
        for texts in cases:
            with self.subTest(texts=texts):
                issues = [issue(42, *texts, proverb={'zh': '开卷有益。'}, vocab=[{'zh': '示例'}])]
                text = ('上海高考高分翻译背诵 42\n2026-08-02\n24 一模\n'
                        + '\n'.join(f'{i}. {s}' for i, s in enumerate(texts, 1))
                        + '\n4. 谚语 开卷有益。\n5. 本期词汇 示例\n1\f')
                self.assertFalse(check_pdf_text(text, self.pdf, issues, 'ans', 'single', self.report))
                self.assertEqual(self.report.errors, [])

    def test_pdf_does_not_count_number_at_start_of_continuation(self):
        data = issue(42, '宾馆于一月一日开业。')
        data['items'][0]['en'] = 'The hotel opens on January 1. Guests are welcome.'
        text = ('上海高考高分翻译背诵 42\n'
                '  1. The hotel opens on January\n1. Guests are welcome.\f')
        self.assertFalse(check_pdf_text(text, self.pdf, [data], 'en2zh', 'single', self.report))

    def test_pdf_accepts_number_at_start_of_hyphenated_continuation(self):
        data = issue(42, '旅馆在一月一日开业。')
        data['items'][0]['en'] = 'The hotel opens on January 1. International guests are welcome.'
        text = ('上海高考高分翻译背诵 42\n'
                ' 1. The hotel opens on January\n  1. Interna-\n  tional guests are welcome.\f')
        self.assertFalse(check_pdf_text(text, self.pdf, [data], 'en2zh', 'single', self.report))

    def test_answer_pdf_does_not_count_number_at_start_of_translation(self):
        data = issue(42, '二零二六年变化很大。', '我们记得那个时候。')
        data['items'][0]['en'] = '2026. It was a year of change.'
        header = '上海高考高分翻译背诵 42\n 1. 二零二六年变化很大。\n  2026. It was a year of change.\n'
        self.assertFalse(check_pdf_text(header + ' 2. 我们记得那个时候。\f',
                                        self.pdf, [data], 'ans', 'single', self.report))
        self.assertTrue(check_pdf_text(header + '   3. 我们记得那个时候。\f',
                                       self.pdf, [data], 'ans', 'single', self.report))
        self.assertIn('应为 2，实际 3', '\n'.join(self.report.errors))

    def test_answer_pdf_matches_tex_escaped_space_in_translation(self):
        data = issue(42, '那一年，访客突然来了。')
        data['items'][0]['en'] = r'2026. Visitors\ suddenly came.'
        text = ('上海高考高分翻译背诵 42\n 1. 那一年，访客突然来了。\n'
                '    2026. Visitors suddenly came.\f')
        self.assertFalse(check_pdf_text(text, self.pdf, [data], 'ans', 'single', self.report),
                         self.report.errors)

    def test_answer_pdf_accepts_numeric_continuations_in_original_and_corrected_translations(self):
        data = issue(42, '旅馆在一月一日开业。', '我们后来才到。')
        data['items'][0].update(en='The hotel opens on January 1. Guests are welcome.',
                                correction='The hotel opened on January 1. Guests were welcome.')
        text = ('第 42 期 标题\n 1. 旅馆在一月一日开业。\n'
                '  原文参考译文（原文参考译文有误）：The hotel opens on January\n'
                '  1. Guests are welcome.\n'
                '  修订：The hotel opened on January\n'
                '  1. Guests were welcome.\n')
        self.assertFalse(check_pdf_text(text + ' 2. 我们后来才到。\f', self.pdf,
                                        [data], 'ans', 'volume', self.report), self.report.errors)
        self.assertTrue(check_pdf_text(text + ' 3. 我们后来才到。\f', self.pdf,
                                       [data], 'ans', 'volume', self.report))
        self.assertIn('应为 2，实际 3', '\n'.join(self.report.errors))

    def test_answer_pdf_does_not_count_number_at_start_of_translation_continuation(self):
        data = issue(42, '旅馆在一月一日开业。')
        data['items'][0]['en'] = 'The hotel opens on January 1. Guests are welcome.'
        text = ('第 42 期 标题\n 1. 旅馆在一月一日开业。\n'
                '  The hotel opens on January\n  1. Guests are welcome.\f')
        self.assertFalse(check_pdf_text(text, self.pdf, [data], 'ans', 'volume', self.report))

    def test_pdf_detects_extra_number_when_question_wraps(self):
        text = '上海高考高分翻译背诵 42\n 1. 1 因准备\n不充分，项目推迟。\f'
        check_pdf_text(text, self.pdf, [issue(42, '因准备不充分，项目推迟。')], 'zh2en', 'single', self.report)
        self.assertIn('重复题号', '\n'.join(self.report.errors))

    def test_tex_detects_extra_number_before_escaped_text(self):
        text = ('{\\LARGE\\bfseries 上海高考高分翻译背诵 \\quad 42}\n'
                '\\num{1}\\textbf{1 在研发\\&测试阶段，应尽早复核。}\n')
        check_tex_text(text, Path('源码/测试卷.tex'), [issue(42, '在研发&测试阶段，应尽早复核。')],
                       'zh2en', 'single', self.report)
        self.assertIn('重复题号', '\n'.join(self.report.errors))

    def test_tex_reports_extra_number_with_line_number(self):
        text = '\\begin{document}\n{\\LARGE\\bfseries 上海高考高分翻译背诵 \\quad 42}\\\\[0.25em]\n'
        text += '\\num{1}\\textbf{１、因准备不充分，项目推迟。}\n\\end{document}\n'
        path = Path('源码/测试卷.tex')
        check_tex_text(text, path, [issue(42, '因准备不充分，项目推迟。')], 'zh2en', 'single', self.report)
        self.assertIn(f'{path}:3', '\n'.join(self.report.errors))
        self.assertIn('重复题号', '\n'.join(self.report.errors))

    def test_json_reports_wrong_order_and_marks_ambiguous_prefix(self):
        with TemporaryDirectory() as tmp:
            raw = Path(tmp)
            data = issue(42, '9 因准备不充分，项目推迟。', '2 岁时就会走路了。')
            data['items'][1]['no'] = 1
            (raw / '42.json').write_text(json.dumps(data), encoding='utf-8')
            load_issues(raw, self.report)
        self.assertIn('题号序列', '\n'.join(self.report.errors))
        self.assertEqual(len(self.report.warnings), 1)
        self.assertIn('第 42 期第 1 题', self.report.warnings[0])

    def test_json_rejects_same_number_prefix_even_when_exports_match(self):
        items = ['这是正常的翻译题。'] * 6 + ['7 因准备不充分，项目推迟。']
        data = issue(42, *items)
        with TemporaryDirectory() as tmp:
            raw = Path(tmp)
            (raw / '42.json').write_text(json.dumps(data), encoding='utf-8')
            issues = load_issues(raw, self.report)
        text = '上海高考高分翻译背诵 42\n' + '\n'.join(f'{i}. {s}' for i, s in enumerate(items, 1))
        check_pdf_text(text + '\f', self.pdf, issues, 'ans', 'single', self.report)
        self.assertIn('第 42 期第 7 题（zh）重复题号', '\n'.join(self.report.errors))
        self.assertFalse(self.report.warnings)

    def test_json_accepts_quantities_that_match_question_number(self):
        data = issue(42, '１ 年后再来。', '2 架无人机起飞了。', '3.5 公里不算远。',
                     '4:30 可以入场。', '5、6 名学生提前到了。')
        data['items'][1]['en'] = '2 drones took off.'
        data['items'][3]['en'] = '4:30 is when the doors open.'
        with TemporaryDirectory() as tmp:
            raw = Path(tmp)
            (raw / '42.json').write_text(json.dumps(data), encoding='utf-8')
            load_issues(raw, self.report)
        self.assertFalse(self.report.errors)

    def test_library_reports_missing_artifacts_in_all_versions(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '原文').mkdir()
            for n in (38, 40):
                (root / '原文' / f'{n}.json').write_text(json.dumps(issue(n, '示例题干。')), encoding='utf-8')
            check_library(root, self.report)
        errors = '\n'.join(self.report.errors)
        for suffix in ('ans', 'zh2en', 'en2zh'):
            self.assertIn(f'源码/recitation_bundle_038_040_{suffix}.tex', errors)
        self.assertIn('合订/合并打印版_答案.pdf', errors)
        self.assertNotIn('recitation_39_', errors)
        self.assertEqual(len(self.report.errors), 21)


if __name__ == '__main__':
    unittest.main()
