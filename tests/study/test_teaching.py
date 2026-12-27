"""教学图的本地模拟服务、断点和来源边界回归。"""
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import unittest

fixtures = runpy.run_path(str(Path(__file__).with_name('test_slides.py')))
deck, shape, title = (fixtures[k] for k in ('deck', 'shape', 'title'))


def plan(numbers, omissions=()):
    return json.dumps(dict(sections=[dict(title='理解传输', goal='解释交付保证', pages=numbers)], omissions=omissions))


def draft(data):
    return json.dumps(dict(id=data['id'], blocks=[dict(type='paragraph', text='本节讲解', pages=list(map(int, data['pages'])))]))


class Teaching(unittest.TestCase):
    setUp = fixtures['Slides'].setUp
    model = fixtures['Slides'].model
    quick = fixtures['Slides'].quick

    def test_chapter_outline_figures_omissions_and_resume(self):
        deck(self.input, [(1, title('课程安排')), (0, shape('隐藏答案'))] +
             [(1, shape(f'正文{n}')) for n in range(3, 54)] + [(1, title('传输示意图') + '<p:pic/>')])
        server, env = self.model()
        def reply(data):
            if 'id' not in data:
                return plan([n for n in range(3, 55) if n != 5], [dict(page=1, reason='课程安排')])
            return draft(data)
        server.content = reply
        env['STUDY_PDF_ENGINE'] = 'invalid'
        log = self.quick(2, 'private-quick-token\n', self.input, book=True, **env)
        self.assertIn('第 5 页未分节', log)
        self.assertIn('coverage  OK', log)
        self.assertIn('合计最多 54 次', log)
        first, second = [json.loads(b['messages'][1]['content']) for _, b in server.calls]
        self.assertEqual(first['figures'], [54])
        self.assertEqual(first['pages']['54'], '传输示意图')
        self.assertNotIn('隐藏答案', str(server.calls))
        self.assertEqual(list(map(int, second['pages'])), list(range(3, 54)))
        self.assertNotIn('points', second)
        self.assertEqual(second['goal'], '解释交付保证')
        log = self.quick(2, '', self.input, '--teaching', book=True, **env)
        self.assertNotIn('API Key', log)
        self.assertEqual(log.count('已恢复'), 2)
        self.assertEqual(len(server.calls), 2)

    def test_invalid_sources_cannot_be_cached(self):
        deck(self.input, [(1, shape('课程安排')), (0, shape('隐藏答案')), (1, shape('网络'))])
        server, env = self.model()
        for bad in (plan([1, 3], [dict(page=1, reason='冲突')]), plan([3], [dict(page=1, reason=' ')]),
                    plan([2, 3]), plan([3, 3]), '{"sections":[],"omissions":[]}'):
            server.content = bad
            log = self.quick(2, 'private-quick-token\n', self.input, book=True, **env)
            self.assertIn('syllabus  failed', log)
            self.assertFalse(list((self.input.parent / 'Renector/lecture').glob('*.json')))
        server.content = lambda d: (plan([3], [dict(page=1, reason='课程安排')]) if 'id' not in d else
                                    json.dumps(dict(id=1, blocks=[dict(type='paragraph', text='越界', pages=[1])])))
        log = self.quick(2, 'private-quick-token\n', self.input, book=True, **env)
        self.assertIn('Unassigned slide 1', log)
        self.assertEqual(len(server.calls), 7)
        self.assertEqual(len(list((self.input.parent / 'Renector/lecture').glob('*.json'))), 1)

    def test_long_inputs_split_on_page_boundaries(self):
        deck(self.input, [(1, shape('字' * 12500)), (1, shape('题' * 12500))] + [(1, shape('正文'))] * 179)
        server, env = self.model()
        server.content = lambda d: draft(d) if 'id' in d else plan(list(map(int, d['pages'])))
        log = self.quick(2, 'private-quick-token\n', self.input, book=True, STUDY_PDF_ENGINE='invalid', **env)
        self.assertIn('coverage  OK', log)
        self.assertIn('合计最多 183 次', log)
        texts = [b['messages'][1]['content'] for _, b in server.calls]
        self.assertTrue(all(len(s) <= 24000 for s in texts))
        a, b, *sections = map(json.loads, texts)
        self.assertTrue(a['overview'] and b['overview'])
        self.assertEqual(b['previous_title'], '理解传输')
        self.assertEqual([s['id'] for s in sections], [1, 2, 3])
        self.assertEqual([int(n) for s in sections for n in s['pages']], list(range(1, 182)))
        self.assertIn('字' * 12500, sections[0]['pages']['1'])

    def test_selective_revision_and_untrusted_feedback(self):
        if not (fixtures['TYPST'].is_file() or shutil.which('typst') or shutil.which('xelatex')):
            self.skipTest('requires a PDF engine')
        deck(self.input, [(1, shape('原文依据')), (1, shape('不同来源'))])
        server, env = self.model()
        def issue(block, replacement, **changes):
            data = dict(type='unclear', page=1, quote='原文依据', block=block, problem='需解释', suggestion='核对')
            return dict(data, replacement=replacement, **changes)
        def reply(data):
            if 'id' not in data:
                return plan([1, 2])
            if 'blocks' not in data:
                return json.dumps(dict(id=1, blocks=[dict(type='paragraph', pages=[1], text='待修改'),
                    dict(type='paragraph', pages=[2], text='保留原段'), dict(type='definition', pages=[1], text='冲突原段'),
                    dict(type='caveat', pages=[1], text='课件疑点内容'), dict(type='supplement', pages=[1], text='补充内容'),
                    dict(type='exercise', pages=[1], text='原始题干', answer='原始答案')]))
            return json.dumps(dict(id=1, passed=False, issues=[
                issue(1, dict(text='有效修订')), issue(2, dict(text='跨页冒用')),
                issue(3, dict(text='冲突甲')), issue(3, dict(text='冲突乙')),
                issue(4, dict(text='掩盖疑点'), type='source'), issue(5, dict(text='虚构引文'), quote='伪引句'),
                issue(6, dict(text='新题干', answer='新答案'), type='exercise')]))
        server.content = reply
        args = (self.input, '--review')
        self.quick(2, 'private-quick-token\n', *args, book=True, STUDY_PDF_ENGINE='invalid', **env)
        self.assertEqual(len(server.calls), 3)
        log = self.quick(0, 'private-quick-token\n', *args, book=True, **env)
        self.assertEqual(log.count('已恢复'), 2)
        self.assertEqual(len(server.calls), 4)
        report = next(self.input.parent.glob('*.review.txt')).read_text(encoding='utf-8')
        for word in ('审核不完整', '已修订 2 个内容块', '待修改', '有效修订', '原始答案', '新答案', '原文疑点'):
            self.assertIn(word, report)
        if shutil.which('pdftotext'):
            pdf = next(self.input.parent.glob('*.pdf'))
            text = ''.join(subprocess.check_output(['pdftotext', '-enc', 'UTF-8', str(pdf), '-']).decode().split())
            for word in ('有效修订', '保留原段', '冲突原段', '补充讲解', '课件疑点内容', '新题干', '新答案'):
                self.assertIn(word, text)
            for word in ('待修改', '跨页冒用', '冲突甲', '冲突乙', '掩盖疑点', '虚构引文', '原始答案'):
                self.assertNotIn(word, text)


if __name__ == '__main__':
    unittest.main()
