"""纯本地排版测试，不依赖模型、课件文件或 PDF 引擎。"""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'examples/study'))
from slide_notes import handout, question_only, reading_lines
from adapter import slide_tex
from image_adapter import figures as read_figures


NOTE = ('# 讲义\n## 1\t课程介绍\n## 2\t本章目录\n## 3\t网络\nP\t0\t原始定义\n'
        '## 4\t层次图\nI\n## 5\t拓扑图\nI\n## 6\t示意图\nI\n## 7\t交换机\nP\t0\t交换机说明\n'
        '## 8\t回顾\nP\t0\t不应机械复制\n## 9\t复习\nP\t0\t原文补充\n'
        '## 10\t未分配图\nI\n## 11\t后续\nP\t0\t后续内容\n## 12\t结束\n')


def part(kind, text, page=3, answer=''):
    return dict(type=kind, text=text, pages=[page], answer=answer)


def section(*parts, title='网络结构', **options):
    return dict(title=title, teaching=True, blocks=parts, review=[], **options)


def layout(*sections, figures=None):
    return handout(NOTE, json.dumps(dict(lecture=sections)), figures)


def pictures(*pages):
    return {n: dict(kind='figure', file=f'src-{n}.png', width=.7, text=f'图示第 {n} 页') for n in pages}


class TeachingLayout(unittest.TestCase):
    def test_quiet_sources_after_groups_and_tables(self):
        blocks, _ = layout(section(part('paragraph', '交换机分三层。'), part('item', '接入层：连接终端。'),
                                   part('item', '汇聚层：汇总流量。'), part('item', '核心层：高速转发。', 7),
                                   dict(type='table', rows=[['名称', '用途'], ['交换机', '转发']], text='', pages=[7]),
                                   part('formula', 'a = 1', 11), part('definition', '定义：测试', 11)))
        # 本例还包含未分配的图页，末尾应保留回查索引。
        self.assertEqual([b['text'] for b in blocks if b['kind'] == 'label'], ['原页索引'])
        blocks = blocks[:next(i for i, b in enumerate(blocks) if b['kind'] == 'label')]
        self.assertEqual([b.get('source') for b in blocks[1:]], [None, None, '〔课件 3〕', '〔课件 7〕',
                                                                '〔课件 7〕', '〔课件 11〕', '〔课件 11〕'])
        tex = '\n'.join(slide_tex(blocks))
        self.assertNotIn(r'\SlideLabel', tex)
        self.assertEqual(tex.count(r'\SlideSource'), 5)
        self.assertIn(r'\textbf{汇聚层：}汇总流量。\SlideSource{〔课件 3〕}', tex)
        self.assertLess(tex.index(r'\end{SlideTable}'), tex.rindex('〔课件 7〕'))
        self.assertIn(r'测试\SlideSource{〔课件 11〕}', tex)

    def test_reading_lines_keep_terms_and_punctuation(self):
        text = '常见误解有三：其一，把传输协议和应用协议混淆；其二，误读“地址；端口；协议”；其三，误判版本（1.0；2.0）。'
        rows = reading_lines(text)
        self.assertEqual([r['bullet'] for r in rows], [False, True, True, True])
        self.assertEqual(''.join(r['lead'] + r['body'] for r in rows), text)
        self.assertEqual([r['lead'] for r in rows[1:]], ['其一，', '其二，', '其三，'])
        text = ('网关地址是192.168.1.1，转发时要检查路由表。' * 8)
        rows = reading_lines(text)
        self.assertGreater(len(rows), 1)
        self.assertFalse(any(r['bullet'] for r in rows))
        self.assertEqual(''.join(r['body'] for r in rows), text)

    def test_no_empty_exercise_chapters_and_distinct_panels(self):
        blocks, toc = layout(section(part('supplement', '【补充讲解】交换机示例'),
                                     part('caveat', '课件疑点：请检查原图'),
                                     part('knowledge_box', '知识点 6：分层'),
                                     part('exam_box', '考点提示：层次关系'),
                                     part('example', '例题：计算带宽'),
                                     part('mistake_box', '易错点: 混淆概念'),
                                     part('formula', '公式：A = B'), part('item', '• 要点')))
        self.assertTrue(toc)
        self.assertEqual([b['text'] for b in blocks if b['kind'] == 'section'], ['网络结构'])
        self.assertEqual([(b['kind'], b['lead'], b['text']) for b in blocks if 'lead' in b], [
            ('focus', '补充讲解', '交换机示例'), ('warning', '课件疑点', '请检查原图'),
            ('focus', '知识点', '分层'), ('exam', '考点', '层次关系'), ('example', '例题', '计算带宽'),
            ('warning', '易错点', '混淆概念'), ('paragraph', '公式　', 'A = B')])
        self.assertEqual([b['text'] for b in blocks if b['kind'] == 'item'], ['• 要点'])

    def test_assigned_figures_near_body_and_concise_index(self):
        pictures = {n: dict(kind='figure', text=f'原图{n}', file=f'src-{n}.png', width=.7)
                    for n in (0, 3, 4, 6, 10)}
        first = section(part('paragraph', '交换机说明', 7), part('exercise', '问题', 5, '答案'),
                        part('paragraph', '定义'), part('paragraph', '举例'), figures=[4, 4, 5, 6],
                        omissions=[dict(page=n, reason='导读') for n in (2, 1)])
        second = section(part('paragraph', '下一节', 11), title='应用', source_pages=[9, 8])
        blocks, _ = layout(first, second, figures=pictures)
        self.assertEqual([b['text'] for b in blocks if b['kind'] in ('figure', 'paragraph', 'section')],
                         ['原图0', '网络结构', '交换机说明', '原图6', '定义', '原图3', '原图4', '举例',
                          '应用', '下一节', '本章自测', '参考答案与解析'])
        self.assertEqual([b['text'] for b in blocks if b['kind'] == 'caption'],
                         ['正文未引用，请回查课件第 8–9 页。', '课件第 1–2 页　导读', '图示请回查课件第 5、10 页。'])
        self.assertEqual(len(pictures), 5)
        self.assertNotIn('不应机械复制', str(blocks))
        self.assertNotIn('层次图', str(blocks))

    def test_omitted_figure_restored_without_changing_body_sources(self):
        note = ('# 讲义\n## 69\t1.2.2 OSI参考模型\nI\n## 70\t1.2.2 OSI 参考模型（2）\nP\t0\t对等层\nI\n'
                '## 71\tPDU与数据封装\nP\t0\t封装\n## 72\t有线网与无线网的融合\nI\n')
        first = section(part('paragraph', '对等层通信', 70), part('paragraph', '封装', 71),
                        title='网络体系结构与 OSI 参考模型',
                        omissions=[dict(page=69, reason='只有标题'), dict(page=72, reason='只有标题')])
        blocks, _ = handout(note, json.dumps(dict(lecture=[first])), pictures(69, 70, 72, 73))
        self.assertEqual([b['text'] for b in blocks if b['kind'] in ('paragraph', 'figure')],
                         ['对等层通信', '图示第 69 页', '图示第 70 页', '封装'])
        self.assertEqual([b['source'] for b in blocks if 'source' in b], ['〔课件 70〕', '〔课件 71〕'])
        self.assertEqual([b['text'] for b in blocks if b['kind'] == 'caption'], [
            '课件第 69 页　已保留配图，正文取舍理由 · 只有标题', '课件第 72 页　图示请回查原页 · 只有标题'])
        self.assertNotIn('73', str(blocks))

    def test_uncertain_figures_stay_in_index(self):
        note = ('# 讲义\n## 1\t网络分层\nP\t0\t原文\n## 2\t网络分层\nI\n## 3\t网络分层\nP\t0\t原文\n'
                '## 4\t网络分层\nP\t0\t主动略过的正文\nI\n## 5\t课程介绍\nI\n'
                '## 6\t课程介绍\nP\t0\t原文\n## 7\t网络分层\nI\n## 8\t结构示例\nI\n')
        a = section(part('paragraph', '分层概念', 1), title='基本结构')
        b = section(part('paragraph', '分层实践', 3), part('paragraph', '课程', 6),
                    part('exercise', '是否分层', 8, '是'), title='应用实例')
        blocks, _ = handout(note, json.dumps(dict(lecture=[a, b])), pictures(2, 4, 5, 7, 8))
        self.assertFalse(any(block['kind'] == 'figure' for block in blocks))
        self.assertIn('图示请回查课件第 2、4–5、7–8 页。', str(blocks))

    def test_section_heading_match_and_limit_on_extra_figures(self):
        note = ('# 讲义\n## 91\t局域网参考模型（1）\nI\n## 92\t链路层\nP\t0\t原文\n'
                '## 93\t局域网参考模型（2）\nI\n## 94\t局域网参考模型（3）\nI\n')
        a = section(part('paragraph', '数据链路层', 92), title='局域网参考模型与通信子网')
        blocks, _ = handout(note, json.dumps(dict(lecture=[a])), pictures(94, 93, 91))
        self.assertEqual([b['text'] for b in blocks if b['kind'] == 'figure'], ['图示第 91 页'])
        self.assertIn('图示请回查课件第 93–94 页。', str(blocks))

    def test_protocol_images_follow_first_explicit_reference_once(self):
        note = '# 讲义\n' + ''.join(f'## {n}\t协议\nP\t0\t原文\nI\n' for n in range(87, 91))
        a = section(dict(type='paragraph', text='ICMP 与 PING', pages=[88, 87]),
                    part('paragraph', 'ARP', 89), part('paragraph', 'RARP', 90),
                    dict(type='paragraph', text='协议对比', pages=[89, 90]))
        blocks, _ = handout(note, json.dumps(dict(lecture=[a])), pictures(90, 89, 87, 88))
        self.assertEqual([b['text'] for b in blocks[1:]], ['ICMP 与 PING', '图示第 87 页', '图示第 88 页',
                         'ARP', '图示第 89 页', 'RARP', '图示第 90 页', '协议对比'])
        self.assertEqual('\n'.join(slide_tex(blocks)).count(r'\includegraphics'), 4)

    def test_duplicate_file_uses_original_source_partial_and_missing_indexed(self):
        note = ('# 讲义\n## 1\t图解\nI\n## 2\t网络\nP\t0\t文字\nI\n'
                '## 3\t地址\nP\t0\t文字\nI\n## 4\t图解\nI\n')
        assets = [dict(page=1, kind='slide', file='src-1.png', crop=[1, 2, 101, 82], size=[100, 80]),
                  dict(page=2, file='', duplicate_of=1),
                  dict(page=3, kind='image', file='src-3.png', review=True, render=True, size=[80, 80]),
                  dict(page=4, file='', duplicate_of=99), dict(page=99, file='', duplicate_of=1)]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ('src-1.png', 'src-3.png'):
                (folder / name).touch()
            (folder / 'images.json').write_text(json.dumps(assets), encoding='utf-8')
            images = read_figures(folder)
        a = section(part('paragraph', '网络', 2), part('paragraph', '地址', 3))
        blocks, _ = handout(note, json.dumps(dict(lecture=[a])), images)
        self.assertEqual([b['file'] for b in blocks if b['kind'] == 'figure'], ['src-1.png'])
        self.assertEqual(blocks[1]['source'], '〔课件 2〕')
        self.assertEqual(blocks[2]['text'], '课件图示 · 第 1 页（同图见第 2 页）')
        self.assertEqual(blocks[-1]['text'], '图示请回查课件第 3–4 页。')
        self.assertNotIn('99', str(blocks))

    def test_exact_question_answer_pairs_only_merge_sources(self):
        blocks, _ = layout(section(part('exercise', '1. 自测题1：常用端口？', 3, '参考答案：80'),
                                   part('exercise', '第 2 题：常用端口？', 7, '答案：443')),
                           section(part('exercise', '【自测题】常用端口？', 11, '80'), title='应用'))
        self.assertEqual([(b['text'], b['source']) for b in blocks if b['kind'] == 'item'],
                         [('1. 常用端口？', '〔课件 3、11〕'), ('2. 常用端口？', '〔课件 7〕')])
        self.assertEqual([(b['lead'], b['text'], b['source']) for b in blocks if b['kind'] == 'answers'],
                         [('第 1 题', '80', '〔课件 3、11〕'), ('第 2 题', '443', '〔课件 7〕')])

    def test_preserve_meaningful_prefixes(self):
        questions = ['192.168.1.1 属于哪一类？', '2.4 GHz 是频率吗？', '第 1 题中的参数如何得到？',
                     '1. 输入是什么？2. 输出是什么？', '1、2、3 分别表示什么？', '自测题：']
        blocks, _ = layout(section(part('definition', '定义域如何确定？'), part('example', '例题 2 中的条件'),
                                   *[part('exercise', q, answer='1.5') for q in questions]))
        self.assertEqual([b['text'] for b in blocks if b['kind'] == 'item'],
                         [f'{i}. {q}' for i, q in enumerate(questions, 1)])
        self.assertIn('定义域如何确定？', str(blocks))
        self.assertIn('例题 2 中的条件', str(blocks))

    def test_teaching_question_removes_only_explicit_trailing_solution(self):
        blocks, _ = layout(section(
            part('exercise', '判断题：物理拓扑一定等同于逻辑拓扑。答案：错误。两者可以不同。', 3, '答案：错误，两者可不同。'),
            part('exercise', '判断题：物理拓扑一定等同于逻辑拓扑。', 7, '错误，两者可不同。'),
            part('exercise', '【自测题】怎样区分？\n【参考答案】观察连接。', 11, '观察连接。')))
        self.assertEqual([(b['text'], b['source']) for b in blocks if b['kind'] == 'item'], [
            ('1. 判断题：物理拓扑一定等同于逻辑拓扑。', '〔课件 3、7〕'), ('2. 怎样区分？', '〔课件 11〕')])
        self.assertEqual([b['text'] for b in blocks if b['kind'] == 'answers'], ['错误，两者可不同。', '观察连接。'])
        for marker in ['答案：', '答案: ', '【答案】', '【答案】：', '参考答案与解析：']:
            self.assertEqual(question_only('如何选择？' + marker + '丙', '丙。理由如下。'), '如何选择？')
        self.assertEqual(question_only('说明原因\n【答案】甲', '甲。理由如下。'), '说明原因')

    def test_protected_question_text(self):
        for question in ['请判断“是否成功？答案：是。”', '请判断「是否成功？【答案】是。」',
                         '请分析 print("问题？答案：是")', '阅读 `问题？答案：是`',
                         '阅读以下代码。\n```\n问题？\n答案：是\n```',
                         '变量名为答案：请说明含义。', '题目？答案：____', '题目？答案：',
                         '判断学生给出的答案。答案：否。', '问题？答案：是。请指出错误。',
                         '题目？答案：是。请判断这位学生的答案是否正确？', '【答案】字段为何为空？']:
            with self.subTest(question=question):
                self.assertEqual(question_only(question, '是'), question)
        for answer in ['', ' ', '略', '同上', '答案：']:
            self.assertEqual(question_only('题目？答案：是', answer), '题目？答案：是')

    def test_chapter_quota_order_coverage_and_merged_citations(self):
        for pages, limit in [(30, 6), (61, 7), (100, 10), (101, 11), (150, 12)]:
            note = '# 讲义\n' + ''.join(f'## {n}\t页\nP\t0\t原文\n' for n in range(1, pages + 1))
            sections = [section(part('exercise', f'名词{i}是什么？', i, '解释'),
                                part('exercise', f'如何解释机制{i}？', i, f'推理{i}'),
                                title=f'概念{i}', priority='core' if i == 5 else 'standard', practice=i in (5, 17))
                        for i in range(1, 23)]
            sections.append(section(part('exercise', '如何解释机制5？', 27, '推理5'), priority='brief'))
            blocks, _ = handout(note, json.dumps(dict(lecture=sections)))
            questions = [b for b in blocks if b['kind'] == 'item']
            answers = [b for b in blocks if b['kind'] == 'answers']
            ids = [int(b['text'][2:]) for b in answers]
            with self.subTest(pages=pages):
                self.assertEqual(len(ids), limit)
                self.assertEqual(ids, sorted(set(ids)))
                self.assertIn(5, ids)
                self.assertIn(17, ids)
                self.assertIn(22, ids)
                self.assertEqual([b['text'] for b in questions],
                                 [f'{i}. 如何解释机制{n}？' for i, n in enumerate(ids, 1)])
                self.assertEqual([b['lead'] for b in answers], [f'第 {i} 题' for i in range(1, limit + 1)])
                self.assertEqual([b['source'] for b in answers], [b['source'] for b in questions])
                self.assertEqual(answers[ids.index(5)]['source'], '〔课件 5、27〕')

    def test_few_topics_per_section_cap_and_alternate_answers(self):
        blocks, _ = layout(section(part('exercise', '如何选择？', 3, '条件一用甲'),
                                   part('exercise', '如何选择？', 7, '条件二用乙'),
                                   *[part('exercise', f'题{i}？', answer='答') for i in range(10)]),
                           section(part('exercise', '另一主题？', 11, '独立答案'), title='应用'))
        self.assertEqual([b['text'] for b in blocks if b['kind'] == 'answers'],
                         ['条件一用甲', '条件二用乙', '答', '独立答案'])

    def test_large_legacy_exercise_set_is_unchanged(self):
        legacy = dict(title='旧版', blocks=[part('exercise', f'题{i}？答案：原文', 3, '答案：原文') for i in range(20)])
        blocks, _ = layout(legacy)
        self.assertEqual([b['text'] for b in blocks if b['kind'] == 'item'],
                         [f'{i + 1}. 题{i}？答案：原文（课件第 3 页）' for i in range(20)])

    def test_legacy_lecture_keeps_original_text_review_and_exercises(self):
        legacy = dict(title='旧版', blocks=[part('example', '例题：原文'),
                                          part('exercise', '自测题1：练习', 3, '答案：一')],
                      source_pages=[8], review=[dict(id=2, text='原知识点')])
        blocks, _ = layout(legacy)
        for text in ('例题：原文', '不应机械复制', '原知识点', '1. 自测题1：练习（课件第 3 页）', '答案：一', '原页回查'):
            self.assertIn(text, str(blocks))


if __name__ == '__main__':
    unittest.main()
