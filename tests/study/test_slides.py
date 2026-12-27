"""Exercise offline and opt-in slide review with local OOXML and HTTP fixtures."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

EXE = Path(sys.argv.pop(1)).resolve()
TYPST = Path(__file__).resolve().parents[2] / '.deps/bin/typst.exe'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS = (f'xmlns:r="{REL}" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"')


def deck(path, pages):
    # 故意按相反的文件编号播放，验证导入器没有依赖 ZIP 内部顺序。
    with ZipFile(path, 'w', ZIP_DEFLATED) as z:
        ids, links = [], []
        for i, (show, content) in enumerate(pages, 1):
            part = f'slides/slide{len(pages) + 1 - i}.xml'
            ids.append(f'<p:sldId id="{255+i}" r:id="rId{i}"/>')
            links.append(f'<Relationship Id="rId{i}" Type="{REL}/slide" Target="{part}"/>')
            z.writestr('ppt/' + part, f'<p:sld {NS} show="{show}"><p:cSld><p:spTree>{content}'
                                      '</p:spTree></p:cSld></p:sld>')
        z.writestr('ppt/presentation.xml', f'<p:presentation {NS}><p:sldIdLst>{"".join(ids)}'
                                           '</p:sldIdLst></p:presentation>')
        z.writestr('ppt/_rels/presentation.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/relationships">' + ''.join(links) + '</Relationships>')


def shape(text):
    return f'<p:sp><p:txBody><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>'


def title(text):
    return shape(text).replace('<p:sp>', '<p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>')


class Slides(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.input = Path(temp.name) / '中文 课件.PPTX'
        self.output = Path(temp.name) / '讲义.pdf'

    def invoke(self, expected, boost=False, sections=False, lecture=False, refine=False, review=False, **config):
        env = {k: v for k, v in os.environ.items() if not k.startswith('STUDY_')}
        if (os.name == 'nt' and TYPST.is_file()) or shutil.which('typst'):
            env['STUDY_PDF_ENGINE'] = 'typst'
        env.update(config)
        args = [EXE, 'slides', self.input, self.output] + (['--boost'] if boost else [])
        if sections:
            args.append('--sections')
        if lecture:
            args.append('--lecture')
        if refine:
            args.append('--refine-plan')
        if review:
            args.append('--review')
        result = subprocess.run(args, env=env,
                                capture_output=True, timeout=90)
        log = (result.stdout + result.stderr).decode('utf-8', 'replace')
        self.assertEqual(result.returncode, expected, log)
        self.assertNotIn('test-only-token', log)
        self.assertFalse(list(self.input.parent.glob('workflow-study-*')))
        return log

    def model(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                self.server.calls.append((self.headers.get('Authorization'), data))
                self.send_response(200)
                self.end_headers()
                content = self.server.content
                if callable(content):
                    content = content(json.loads(data['messages'][1]['content']))
                choice = {'message': {'content': content}, 'finish_reason': self.server.finish_reason}
                self.wfile.write(json.dumps({'choices': [choice]}).encode())

        server = HTTPServer(('127.0.0.1', 0), Handler)
        server.calls, server.content = [], ''
        server.finish_reason = 'stop'
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        config = dict(STUDY_LLM_URL=f'http://127.0.0.1:{server.server_port}/v1/chat/completions',
                      STUDY_LLM_MODEL='mock-model', STUDY_LLM_KEY='test-only-token', NO_PROXY='*')
        return server, config

    def quick(self, expected, text, *args, book=False, classic=False, **config):
        env = {k: v for k, v in os.environ.items() if not k.startswith('STUDY_')}
        env['LOCALAPPDATA' if os.name == 'nt' else 'XDG_CACHE_HOME'] = str(self.input.parent)
        if (os.name == 'nt' and TYPST.is_file()) or shutil.which('typst'):
            env['STUDY_PDF_ENGINE'] = 'typst'
        env.update(config)
        command = [EXE, *args] if book or classic else [EXE, '--summary', *args]
        if classic:
            command.append('--classic')
        result = subprocess.run(command, env=env, cwd=self.input.parent, input=text.encode('utf-8'),
                                capture_output=True, timeout=90)
        log = (result.stdout + result.stderr).decode('utf-8')
        self.assertEqual(result.returncode, expected, log)
        self.assertNotIn('private-quick-token', log)
        self.assertNotIn('test-only-token', log)
        self.assertFalse(list(self.input.parent.glob('workflow-study-*')))
        return log

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_default_book_cancel_and_preflight(self):
        deck(self.input, [(1, shape('先进先出'))])
        log = self.quick(2, f'"{self.input}"\r\n\r\n', book=True)
        self.assertIn('https://api.deepseek.com/chat/completions', log)
        self.assertIn('deepseek-flash', log)
        self.assertLess(log.index('最多 2 次'), log.index('API Key'))
        self.assertIn('已取消', log)
        server, config = self.model()
        deck(self.input, [(1, shape('正常')), (1, shape('字' * 24001))])
        log = self.quick(2, '', self.input, book=True, **config)
        self.assertNotIn('API Key', log)
        self.assertIn('slide 2', log)
        self.assertFalse(server.calls)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_book_plans_do_not_cross_chapter_boundaries(self):
        deck(self.input, [(1, shape('第一章') + shape('进程管理')), (1, shape('调度')),
                          (1, shape('第二章') + shape('内存管理')), (1, shape('分页'))])
        server, config = self.model()
        def reply(data):
            if 'id' in data:
                return '{}'
            nums = list(data)
            return json.dumps(dict(sections=[dict(title='标题', points=['概念'], pages=nums[0] + '–' + nums[-1])]))
        server.content = reply
        log = self.quick(2, 'private-quick-token\n', self.input, classic=True, **config)
        requests = [json.loads(data['messages'][1]['content']) for _, data in server.calls]
        self.assertEqual([list(data) for data in requests[:2]], [['1', '2'], ['3', '4']])
        self.assertEqual(list(requests[2]['pages']), ['1', '2'])
        self.assertIn('Iteration 1/2', log)
        self.assertEqual(len(server.calls), 3)
        self.assertFalse(list(self.input.parent.glob('*.pdf')))

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_book_recovers_missing_plan_pages_within_second_batch(self):
        deck(self.input, [(0, shape('隐藏页')), (1, shape('第一章')), (1, shape('介绍')), (1, shape('概览')),
                          (1, shape('第二章') + shape('章标题'))] + [(1, shape(f'原文{n}')) for n in range(6, 55)])
        server, config = self.model()
        args = (self.input, '--refine-plan')
        config['STUDY_PDF_ENGINE'] = 'invalid'
        def section(refs):
            return dict(title=f'主题{refs[0]}', points=['概念'], pages=refs)
        def reply(data):
            if 'sections' in data:
                return '{"keep":true}'
            if 'id' in data:
                pages = list(map(int, data['pages']))
                return json.dumps(dict(id=data['id'], blocks=[
                    dict(type='paragraph', pages=pages, points=[1], text='正文'),
                    dict(type='exercise', pages=[pages[0]], text='题目', answer='答案')]))
            if '5' in data:
                return json.dumps(dict(sections=[section(list(range(30, 52))), section(list(range(6, 28)))]))
            return json.dumps(dict(sections=[section(list(map(int, data)))]))

        # 第一次只缓存第一批。重复页或跨批页码不能借补页绕过校验。
        for bad in ([6, 6], [4, 6], [1, 6]):
            server.content = lambda d: json.dumps(dict(sections=[section(bad)])) if '5' in d else reply(d)
            log = self.quick(2, 'private-quick-token\n', *args, classic=True, **config)
            self.assertIn('Unknown or repeated slide', log)
            self.assertNotIn('补入本批', log)
            self.assertEqual(len(list((self.input.parent / 'Renector/lecture').glob('*.json'))), 1)
        server.calls.clear()
        server.content = reply
        log = self.quick(2, 'private-quick-token\n', *args, classic=True, **config)
        self.assertIn('规划第 2/3 批（课件第 5–52 页）', log)
        self.assertIn('第 5 页未分节，已按相邻第 6 页补入本批第 2 节', log)
        self.assertIn('coverage  OK', log)
        calls = [json.loads(body['messages'][1]['content']) for _, body in server.calls]
        self.assertEqual(len(calls), 9)  # 两批规划、三批复核、四节编写
        self.assertEqual(list(map(int, calls[0])), list(range(5, 53)))
        self.assertIn('5、6、7', server.calls[0][1]['messages'][0]['content'])
        expected = [list(range(29, 53)), list(range(5, 29))]
        self.assertEqual([s['pages'] for s in calls[3]['sections']], expected)
        self.assertEqual([list(map(int, d['pages'])) for d in calls[5:]], [[2, 3, 4], *expected, [53, 54]])
        self.assertIn('章标题', str(calls[7]['pages']['5']))
        log = self.quick(2, '', *args, classic=True, **config)
        self.assertIn('coverage  OK', log)
        self.assertNotIn('API Key', log)
        self.assertEqual(len(server.calls), 9)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_section_review_resume_report_and_original_draft(self):
        if not (TYPST.is_file() or shutil.which('typst') or shutil.which('xelatex')):
            self.skipTest('requires a PDF engine')
        server, config, _, reply = self.lecture_fixture()
        def respond(data):
            if 'sections' in data:
                return '{"keep":true}'
            if 'blocks' not in data:
                return reply(data)
            issues = []
            if data['id'] == 1:
                issues.append(dict(type='unclear', page=1, block=1, quote='后进先出',
                                   problem='没有说明操作顺序', suggestion='举一个具体的入栈例子'))
            return json.dumps(dict(id=data['id'], passed=not issues, issues=issues))
        server.content = respond
        args = (self.input, '--refine-plan', '--review')
        cache = self.input.parent / 'Renector/lecture'
        report = self.input.with_name('中文 课件-复习资料.review.txt')
        log = self.quick(2, 'private-quick-token\n', *args, classic=True, STUDY_PDF_ENGINE='invalid', **config)
        self.assertLess(log.index('合计最多 12 次'), log.index('API Key'))
        self.assertIn('coverage  OK', log)
        self.assertFalse(report.exists())
        calls = [json.loads(body['messages'][1]['content']) for _, body in server.calls]
        self.assertEqual([c.get('id') for c in calls], [None, None, 1, 1, 2, 2, 3, 3])
        self.assertNotIn('隐藏答案', str(calls))
        for i in (3, 5, 7):
            self.assertEqual(calls[i]['pages'], calls[i-1]['pages'])
            self.assertEqual(calls[i]['blocks'][0]['block'], 1)
            self.assertEqual(calls[i]['blocks'][0]['text'], '讲解' + calls[i]['title'])
            exercises = [b['answer'] for b in calls[i]['blocks'] if b['type'] == 'exercise']
            self.assertEqual(exercises, ['参考解法'])
        self.assertEqual(calls[3]['blocks'][1]['rows'][1], ['出栈', '栈顶'])
        self.assertEqual(len(list(cache.glob('*.json'))), 8)
        report.write_text('已有报告', encoding='utf-8')
        log = self.quick(0, '', *args, classic=True, **config)
        self.assertNotIn('API Key', log)
        self.assertEqual(len(server.calls), 8)
        self.assertEqual(report.read_text(encoding='utf-8'), '已有报告')
        path = self.input.with_name('中文 课件-复习资料 (2).review.txt')
        text = path.read_text(encoding='utf-8')
        for part in ['建议核对 1 节', '未完成审核 0 节', '未发现问题 2 节', '原文：后进先出', '初稿：讲解栈的基本操作',
                     '举一个具体的入栈例子']:
            self.assertIn(part, text)
        self.assertNotIn('private-quick-token', text)
        pdf = self.input.with_name('中文 课件-复习资料 (2).pdf')
        self.assertTrue(pdf.read_bytes().startswith(b'%PDF-'))
        self.assertFalse(list(cache.glob('*.json')))
        if shutil.which('pdftotext'):
            raw = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', pdf, '-'])
            content = ''.join(raw.decode('utf-8').split())
            self.assertIn('讲解栈的基本操作', content)
            self.assertNotIn('举一个具体的入栈例子', content)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_section_review_bad_evidence_not_cached(self):
        server, config, _, reply = self.lecture_fixture()
        issue = dict(type='unclear', page=1, block=1, quote='后进先出', problem='需要核对', suggestion='补例子')
        def respond(data):
            if 'blocks' not in data:
                return reply(data)
            if data['id'] == 1:
                return json.dumps(dict(id=1, passed=False, issues=[issue, dict(issue, quote='伪造的引文')]))
            if data['id'] == 2:
                return json.dumps(dict(id=2, passed=False, issues=[issue]))
            return '{private-model-response'
        server.content = respond
        args = (self.input, '--review')
        log = self.quick(2, 'private-quick-token\n', *args, classic=True, STUDY_PDF_ENGINE='invalid', **config)
        self.assertEqual(log.count('未完成审核，保留初稿'), 3)
        self.assertIn('coverage  OK', log)
        self.assertNotIn('private-model-response', log)
        self.assertEqual(len(list((self.input.parent / 'Renector/lecture').glob('*.json'))), 4)
        if TYPST.is_file() or shutil.which('typst') or shutil.which('xelatex'):
            self.quick(0, 'private-quick-token\n', *args, classic=True, **config)
            self.assertEqual(len(server.calls), 10)
            text = self.input.with_name('中文 课件-复习资料.review.txt').read_text(encoding='utf-8')
            self.assertIn('未完成审核 3 节，未发现问题 0 节', text)
            self.assertNotIn('伪造的引文', text)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_section_review_explicit_and_guards(self):
        server, config, _, reply = self.lecture_fixture()
        self.assertIn('requires --lecture', self.invoke(1, review=True, **config))
        existing = self.output.with_suffix('.review.txt')
        existing.write_text('unchanged', encoding='utf-8')
        self.assertIn('already exists', self.invoke(1, lecture=True, review=True, **config))
        self.assertFalse(server.calls)
        self.output = self.input.with_name('reviewed.pdf')
        def respond(data):
            if 'blocks' not in data:
                return reply(data)
            if data['id'] == 1:
                return json.dumps(dict(id=99, passed=True, issues=[]))
            if data['id'] == 2:
                return json.dumps(dict(id=2, passed=False, issues=[]))
            return json.dumps(dict(id=3, passed=False, issues=[dict(type='missing', page=6, block=999,
                                quote='下标', problem='test', suggestion='test')]))
        server.content = respond
        log = self.invoke(2, lecture=True, review=True, STUDY_PDF_ENGINE='invalid', **config)
        self.assertEqual(log.count('未完成审核，保留初稿'), 3)
        self.assertIn('coverage  OK', log)
        self.assertEqual(existing.read_text(encoding='utf-8'), 'unchanged')
        self.assertFalse(self.output.with_suffix('.review.txt').exists())
        if TYPST.is_file() or shutil.which('typst') or shutil.which('xelatex'):
            def accept(data):
                if 'blocks' not in data:
                    return reply(data)
                return json.dumps(dict(id=data['id'], passed=True, issues=[]))
            server.content = accept
            self.invoke(0, lecture=True, review=True, **config)
            self.assertTrue(self.output.read_bytes().startswith(b'%PDF-'))
            self.assertIn('未发现问题 3 节', self.output.with_suffix('.review.txt').read_text(encoding='utf-8'))

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_section_review_local_coverage_and_missing_block(self):
        if not (TYPST.is_file() or shutil.which('typst') or shutil.which('xelatex')):
            self.skipTest('requires a PDF engine')
        server, config, _, reply = self.lecture_fixture()
        def respond(data):
            if 'blocks' not in data:
                result = json.loads(reply(data))
                if data.get('id') == 1:
                    result['blocks'][0].update(points=[1], pages=[1])
                return json.dumps(result)
            issues = []
            if data['id'] == 2:
                issues.append(dict(type='missing', page=3, block=0, quote='先进先出',
                                   problem='漏讲队列顺序', suggestion='举例说明入队和出队'))
            return json.dumps(dict(id=data['id'], passed=not issues, issues=issues))
        server.content = respond
        self.quick(0, 'private-quick-token\n', self.input, '--review', classic=True, **config)
        text = self.input.with_name('中文 课件-复习资料.review.txt').read_text(encoding='utf-8')
        for part in ['建议核对 2 节', '未发现问题 1 节', '正文未引用课件第 10 页', '缺少讲解编号（操作位置）',
                     '【漏讲】课件第 3 页', '漏讲队列顺序']:
            self.assertIn(part, text)
        self.assertNotIn('第 0 个内容块', text)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_section_review_oversize_and_service_failure(self):
        server, config, _, reply = self.lecture_fixture()
        def respond(data):
            if 'blocks' in data:
                server.finish_reason = 'length'
                return '{'
            out = json.loads(reply(data))
            if data.get('id') == 1:
                out['blocks'] += [dict(type='paragraph', pages=[1], points=[1], text='x'*4200)] * 6
            return json.dumps(out)
        server.content = respond
        log = self.quick(2, 'private-quick-token\n', self.input, '--review', classic=True, **config)
        self.assertIn('未发送该节审核请求', log)
        self.assertIn('Iteration 2/3: review:', log)
        self.assertEqual(len(server.calls), 4)
        self.assertFalse(list(self.input.parent.glob('*.pdf')))
        self.assertFalse(list(self.input.parent.glob('*.review.txt')))

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_refine_plan_merges_without_crossing_batches_and_resumes(self):
        deck(self.input, [(1, shape('第一章') + shape('虹膜特征')), (0, shape('隐藏答案')),
                          (1, shape('虹膜识别流程')), (1, shape('第二章') + shape('智能卡'))])
        server, config = self.model()
        def reply(data):
            if 'id' in data:
                refs = list(map(int, data['pages']))
                return json.dumps(dict(id=data['id'], blocks=[
                    dict(type='paragraph', text='概念', pages=refs, points=[1]),
                    dict(type='exercise', text='问题', answer='解析', pages=refs)]))
            if 'sections' in data:
                if '4' in data['pages']:
                    return '{"keep":true}'
                return json.dumps(dict(sections=[dict(title='虹膜的特征与识别', points=['特征与流程'], pages=[1, 3])]))
            return json.dumps(dict(sections=[dict(title='智能卡' if n == '4' else '虹膜识别',
                                                  points=['特征'], pages=[int(n)]) for n in data]))
        server.content = reply
        args = (self.input, '--refine-plan')
        log = self.quick(2, 'private-quick-token\n', *args, classic=True, STUDY_PDF_ENGINE='invalid', **config)
        self.assertIn('refine_plan  OK', log)
        self.assertLess(log.index('合计最多 7 次'), log.index('API Key'))
        calls = [json.loads(body['messages'][1]['content']) for _, body in server.calls]
        self.assertEqual(len(calls), 6)
        self.assertEqual([list(d['pages']) for d in calls[2:]], [['1', '3'], ['4'], ['1', '3'], ['4']])
        self.assertEqual(calls[2]['next_title'], '智能卡')
        self.assertEqual(calls[3]['previous_title'], '虹膜的特征与识别')
        self.assertNotIn('previous_title', calls[2])
        self.assertNotIn('next_title', calls[3])
        self.assertEqual([d['id'] for d in calls[4:]], [1, 2])
        self.assertEqual([d['outline'] for d in calls[4:]], [['虹膜的特征与识别'], ['智能卡']])
        self.assertNotIn('隐藏答案', str(calls))
        log = self.quick(2, '', *args, classic=True, STUDY_PDF_ENGINE='invalid', **config)
        self.assertEqual(log.count('已恢复'), 6)
        self.assertNotIn('API Key', log)
        self.assertEqual(len(server.calls), 6)
        if TYPST.is_file() or shutil.which('typst') or shutil.which('xelatex'):
            log = self.quick(0, '', *args, classic=True, **config)
            self.assertEqual(len(server.calls), 6)
            self.assertTrue(self.input.with_name('中文 课件-复习资料.pdf').read_bytes().startswith(b'%PDF-'))
            self.assertFalse(list((self.input.parent / 'Renector/lecture').glob('*.json')))

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_refine_plan_rejects_invalid_candidates_without_caching_them(self):
        server, config, plan, reply = self.lecture_fixture()
        self.assertIn('requires --lecture', self.invoke(1, refine=True, **config))
        self.assertFalse(server.calls)
        invalid = [json.dumps(dict(sections=[dict(plan[0], title='不应进入正文', pages=refs), *plan[1:]]))
                   for refs in ([1, 4], [1, 4, 10, 3], [1, 4, 10, 2])]
        invalid += ['{private-response', json.dumps(dict(sections=[dict(s, title='重复标题') for s in plan]))]
        for bad in invalid:
            server.content = lambda d: bad if 'sections' in d else reply(d)
            log = self.quick(2, 'private-quick-token\n', self.input, '--refine-plan', classic=True,
                             STUDY_PDF_ENGINE='invalid', **config)
            self.assertIn('保留本批原规划', log)
            self.assertNotIn('private-response', log)
            self.assertIn('coverage  OK', log)
        calls = [json.loads(body['messages'][1]['content']) for _, body in server.calls]
        self.assertEqual(len([d for d in calls if 'sections' in d]), len(invalid))
        self.assertEqual([d['title'] for d in calls if 'id' in d], [s['title'] for s in plan])
        self.assertEqual(len(list((self.input.parent / 'Renector/lecture').glob('*.json'))), 4)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_explicit_lecture_refinement(self):
        server, config, plan, reply = self.lecture_fixture()
        revised = [dict(plan[0], title='栈的存取'), *plan[1:]]
        server.content = lambda d: json.dumps(dict(sections=revised)) if 'sections' in d else reply(d)
        log = self.invoke(2, lecture=True, refine=True, STUDY_PDF_ENGINE='invalid', **config)
        self.assertIn('coverage  OK', log)
        calls = [json.loads(body['messages'][1]['content']) for _, body in server.calls]
        self.assertEqual(calls[1]['sections'], plan)
        self.assertEqual(calls[2]['title'], '栈的存取')
        self.assertEqual(len(calls), 5)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_book_unwritable_cache_stops_requests(self):
        server, config = self.model()
        deck(self.input, [(1, shape('第一章')), (1, shape('第二章'))])
        blocked = self.input.parent / 'not-a-directory'
        blocked.write_text('leave intact', encoding='utf-8')
        log = self.quick(2, 'private-quick-token\n', self.input, classic=True, **config, STUDY_CACHE_DIR=str(blocked))
        self.assertIn('没有可写的进度目录', log)
        self.assertNotIn('API Key', log)
        self.assertFalse(server.calls)
        self.assertEqual(blocked.read_text(encoding='utf-8'), 'leave intact')

        # 启动检查后模拟目录变成不可写。第一次提交失败后不得请求第二批。
        root = self.input.parent / 'checkpoints'
        def fail_after_preflight(data):
            directory = root / 'lecture'
            directory.rmdir()
            directory.write_text('blocked', encoding='utf-8')
            return json.dumps(dict(sections=[dict(title='主题', pages=[1], points=['概念'])]))
        server.content = fail_after_preflight
        log = self.quick(2, 'private-quick-token\n', self.input, classic=True, **config, STUDY_CACHE_DIR=str(root))
        self.assertIn('进度写入或回读失败', log)
        self.assertIn('系统错误码', log)
        self.assertEqual(len(server.calls), 1)
        self.assertFalse(list(self.input.parent.glob('*.pdf')))

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_book_local_cache_when_both_profile_directories_fail(self):
        server, config = self.model()
        deck(self.input, [(1, shape('进程管理'))])
        config['USERPROFILE' if os.name == 'nt' else 'HOME'] = str(self.input.parent)
        for name in ('Renector', '.cache'):
            (self.input.parent / name).write_text('blocked', encoding='utf-8')
        cache = self.input.parent / '.renector-cache/lecture'
        server.content = lambda data: '{}' if 'id' in data else json.dumps(
            dict(sections=[dict(title='进程', pages=[1], points=['概念'])]))
        log = self.quick(2, 'private-quick-token\n', self.input, classic=True, **config)
        self.assertLess(log.index(str(cache)), log.index('API Key'))
        self.assertEqual(len(list(cache.glob('*.json'))), 1)
        self.assertFalse(list(cache.glob('*.tmp')))
        self.assertFalse(list(cache.glob('probe-*')))
        self.assertEqual(len(server.calls), 2)
        log = self.quick(2, '\n', self.input, classic=True, **config)
        self.assertIn('已恢复', log)
        self.assertEqual(len(server.calls), 2)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_book_cache_fallback_and_resume_oversized_plan(self):
        deck(self.input, [(1, shape('第一章'))] + [(1, shape('正文'))] * 12 + [(1, shape('第二章'))])
        server, config = self.model()
        config['USERPROFILE' if os.name == 'nt' else 'HOME'] = str(self.input.parent)
        (self.input.parent / 'Renector').write_text('blocked', encoding='utf-8')
        def first(data):
            if '1' in data:
                return json.dumps(dict(sections=[dict(title='进程', pages='1–13', points=['概念'] * 25)]))
            return json.dumps(dict(sections=[dict(title='内存', pages=[14], points=[])]))
        server.content = first
        log = self.quick(2, 'private-quick-token\n', self.input, classic=True, **config)
        self.assertIn('备用进度目录', log)
        self.assertIn('13 页、25 个知识点', log)
        self.assertIn('规划第 2/2 批', log)
        self.assertIn('sections[0].points 实际有 0 项', log)
        self.assertEqual(len(server.calls), 2)
        self.assertEqual(len(list((self.input.parent / '.cache/Renector/lecture').glob('*.json'))), 1)
        def resume(data):
            if 'id' not in data:
                return json.dumps(dict(sections=dict(title='内存', pages=14, points='概念')))
            refs = list(map(int, data['pages']))
            return json.dumps(dict(id=data['id'], blocks=[
                dict(type='paragraph', text='内容', pages=refs, points=list(range(1, len(data['points']) + 1))),
                dict(type='exercise', text='提问', pages=refs, answer='解答')]))
        server.content = resume
        log = self.quick(2, 'private-quick-token\n', self.input, classic=True, **config, STUDY_PDF_ENGINE='invalid')
        self.assertIn('已恢复', log)
        self.assertIn('coverage  OK', log)
        self.assertEqual(len(server.calls), 5)
        self.assertEqual(list(json.loads(server.calls[2][1]['messages'][1]['content'])), ['14'])

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_book_point_review_is_visible_and_resumable(self):
        if not (TYPST.is_file() or shutil.which('typst') or shutil.which('xelatex')):
            self.skipTest('requires a PDF engine')
        server, config, plan, reply = self.lecture_fixture()
        plan[0]['points'] += ['例题说明', '定义说明', 'OS与应用软件的关系']
        def incomplete(data):
            draft = json.loads(reply(data))
            if data.get('id') == 1:
                blocks = draft['blocks']
                blocks[0]['points'] = ['1', '2']
                # 表格和自测中的标注不计作正文，定义和例题中的显式标注可用。
                for block in blocks:
                    if block['type'] in ('table', 'exercise'):
                        block['points'] = [5]
                    elif block['type'] == 'definition':
                        block['points'] = '4'
                blocks.append(dict(type='example', text='举例', points=3, pages=[1]))
                blocks.append(dict(type='paragraph', text='未编号段落', pages=[4]))
            return json.dumps(draft)
        server.content = incomplete
        log = self.quick(2, 'private-quick-token\n', self.input, classic=True, STUDY_PDF_ENGINE='invalid', **config)
        self.assertIn('第 1 节第 5 点未找到对应讲解编号', log)
        self.assertIn('1 个知识点待核对', log)
        self.assertIn('coverage  OK', log)
        self.assertEqual(len(server.calls), 4)
        self.assertIn('1、2、3、4、5', server.calls[1][1]['messages'][0]['content'])
        log = self.quick(0, '', self.input, classic=True, **config)
        self.assertEqual(len(server.calls), 4)
        self.assertEqual(log.count('已恢复'), 4)
        self.assertIn('1 个知识点待核对', log)
        self.assertNotIn('API Key', log)
        if shutil.which('pdftotext'):
            pdf = next(self.input.parent.glob('*.pdf'))
            text = ''.join(subprocess.check_output(['pdftotext', '-enc', 'UTF-8', pdf, '-']).decode().split())
            self.assertIn('OS与应用软件的关系', text)
            self.assertIn('待核对', text)
            self.assertIn('讲解数组', text)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_book_omitted_sources_are_local_and_resumable(self):
        server, config, _, reply = self.lecture_fixture()
        def omitted(data):
            result = json.loads(reply(data))
            if data.get('id') == 1:
                # 第 1 页只在题目出现，第 10 页完全漏引。两页都必须单列。
                for block in result['blocks']:
                    block['pages'] = [1] if block['type'] == 'exercise' else [4]
            return json.dumps(result)
        server.content = omitted
        log = self.quick(2, 'private-quick-token\n', self.input, classic=True, STUDY_PDF_ENGINE='invalid', **config)
        self.assertIn('第 1 节正文未引用课件第 1 页', log)
        self.assertIn('第 1 节正文未引用课件第 10 页', log)
        self.assertIn('coverage  OK', log)
        self.assertNotIn('页码与知识点编号检查通过', log)
        self.assertEqual(len(server.calls), 4)
        if TYPST.is_file() or shutil.which('typst') or shutil.which('xelatex'):
            log = self.quick(0, '', self.input, classic=True, **config)
            self.assertIn('已单列 2 页原页内容', log)
            self.assertNotIn('API Key', log)
            self.assertEqual(len(server.calls), 4)
            if shutil.which('pdftotext'):
                pdf = next(self.input.parent.glob('*.pdf'))
                text = ''.join(subprocess.check_output(['pdftotext', '-enc', 'UTF-8', pdf, '-']).decode().split())
                self.assertIn('原页补录课件第1页', text)
                self.assertIn('后进先出', text)
                self.assertIn('入栈', text)
                self.assertNotIn('隐藏答案', text)
        server.calls.clear()
        self.assertIn('Draft omitted slide 1', self.invoke(2, lecture=True, **config))
        self.assertEqual(len(server.calls), 2)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_book_invalid_references_still_stop(self):
        server, config, _, reply = self.lecture_fixture()
        for fault, expected in [('point', '知识点编号无效'), ('page', 'Unassigned slide'),
                                ('body', '没有可用的正文讲解')]:
            def invalid(data):
                draft = json.loads(reply(data))
                if data.get('id') == 1:
                    if fault == 'body':
                        draft['blocks'] = [dict(type='table', rows=[['甲','乙'],['丁','丙']],
                                                pages=[1, 4, 10], points=[1, 2]), draft['blocks'][-1]]
                    elif fault == 'page':
                        draft['blocks'][0]['pages'] = [3]
                    else:
                        draft['blocks'][0]['points'] = [1, 9]
                return json.dumps(draft)
            server.content = invalid
            server.calls.clear()
            log = self.quick(2, 'private-quick-token\n', self.input, classic=True, **config)
            self.assertIn(expected, log)
            self.assertIn('Iteration 1/3', log)
            self.assertFalse(list(self.input.parent.glob('*.pdf')))
            self.assertEqual(len(server.calls), 2 if fault == 'point' else 1)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_default_book_resume(self):
        if not (TYPST.is_file() or shutil.which('typst') or shutil.which('xelatex')):
            self.skipTest('requires a PDF engine')
        server, config, plan, _ = self.lecture_fixture()
        def reply(data):
            if 'id' not in data:
                return json.dumps(dict(sections=[dict(title=s['title'], goal='理解' + s['title'], pages=s['pages'])
                                                 for s in plan], omissions=[]))
            return json.dumps(dict(id=data['id'], blocks=[dict(type='paragraph', text='讲解', pages=list(map(int, data['pages'])))]))
        server.content = lambda data: '{}' if data.get('id') == 2 else reply(data)
        log = self.quick(2, f'"{self.input}"\r\nprivate-quick-token\r\n', book=True, **config)
        self.assertIn('Iteration 2/3', log)
        self.assertEqual(len(server.calls), 3)
        self.assertEqual(log.count('API Key'), 1)
        self.assertFalse(list(self.input.parent.glob('*.pdf')))
        cache = self.input.parent / 'Renector/lecture'
        files = list(cache.glob('*.json'))
        self.assertEqual(len(files), 2)
        for path in files:
            self.assertNotIn('private-quick-token', path.read_text(encoding='utf-8'))
        server.content = reply
        log = self.quick(2, 'private-quick-token\n', self.input, book=True, STUDY_PDF_ENGINE='invalid', **config)
        self.assertEqual(log.count('已恢复'), 2)
        self.assertIn('coverage  OK', log)
        self.assertEqual([auth for auth, _ in server.calls], ['Bearer private-quick-token'] * 5)
        self.assertEqual([json.loads(body['messages'][1]['content']).get('id') for _, body in server.calls],
                         [None, 1, 2, 2, 3])
        log = self.quick(0, '', self.input.name, book=True, **config)
        self.assertNotIn('API Key', log)
        self.assertEqual(len(server.calls), 5)
        self.assertFalse(list(cache.glob('*.json')))
        self.assertTrue(self.input.with_name('中文 课件-复习资料.pdf').read_bytes().startswith(b'%PDF-'))
        for name in ['import', 'extract', 'render', 'knowledge', 'overview', 'syllabus', 'chapters', 'coverage', 'material']:
            self.assertIn(name + '  OK', log)
        self.assertNotIn('llm  OK', log)

    def test_quick_cancel(self):
        self.assertIn('找不到课件', self.quick(1, 'missing.pptx\n'))
        deck(self.input, [(1, shape('先进先出'))])
        log = self.quick(2, f'"{self.input}"\r\n\r\n')
        self.assertIn('https://api.deepseek.com/chat/completions', log)
        self.assertIn('deepseek-flash', log)
        self.assertIn('已取消', log)
        server, config = self.model()
        self.assertIn('已取消', self.quick(2, '\n', self.input, **config))
        deck(self.input, [(1, '<p:pic/>')])
        self.assertNotIn('API Key', self.quick(2, '', self.input, **config))
        self.assertEqual(server.calls, [])
        self.assertFalse(list(self.input.parent.glob('*.pdf')))

    @unittest.skipUnless((os.name == 'nt' and TYPST.is_file()) or shutil.which('typst') or shutil.which('xelatex'),
                         'requires Typst or XeLaTeX')
    def test_quick_export(self):
        deck(self.input, [(1, shape('先进先出'))])
        server, config = self.model()
        topic = dict(title='队列', pages=[1], summary='先进先出', pitfall='区别于栈',
                     question='甲先乙后，谁先出队？', answer='甲先出队。')
        server.content = json.dumps({'topics': [topic]})
        log = self.quick(0, f'  "{self.input}"  \r\nprivate-quick-token\r\n', **config)
        self.assertIn(config['STUDY_LLM_URL'], log)
        first = self.input.with_name('中文 课件-复习资料.pdf')
        self.assertIn(str(first), log)
        original = first.read_bytes()
        self.assertTrue(original.startswith(b'%PDF-'))
        log = self.quick(0, 'private-quick-token\n', self.input.name, **config)
        second = self.input.with_name('中文 课件-复习资料 (2).pdf')
        self.assertIn(str(second), log)
        self.assertTrue(second.read_bytes().startswith(b'%PDF-'))
        self.assertEqual(first.read_bytes(), original)
        self.assertEqual([auth for auth, _ in server.calls], ['Bearer private-quick-token'] * 2)

    def test_quick_long_preflight(self):
        server, config = self.model()
        deck(self.input, [(1, shape('知识' * 6100)), (1, shape('正文' * 6100))])
        log = self.quick(2, f'"{self.input}"\r\n\r\n', **config)
        self.assertIn('已取消', log)
        self.assertLess(log.index('预计请求 2 次'), log.index('API Key'))
        deck(self.input, [(1, shape('可用')), (1, shape('字' * 24001))])
        log = self.quick(2, 'private-quick-token\n', self.input, **config)
        self.assertIn('第 2 页单页提纲超过', log)
        self.assertNotIn('API Key', log)
        self.assertEqual(server.calls, [])
        self.assertFalse(list(self.input.parent.glob('*.pdf')))

    @unittest.skipUnless((os.name == 'nt' and TYPST.is_file()) or shutil.which('typst') or shutil.which('xelatex'),
                         'requires Typst or XeLaTeX')
    def test_quick_batches(self):
        body = ''.join(shape(str(i) + '知识点。' * 35) for i in range(45))
        deck(self.input, [(1, body), (0, shape('隐藏页')), (1, body), (1, body),
                          (1, body), (1, body), (1, body), (1, body)])
        server, config = self.model()

        def reply(page):
            topic = dict(title=f'主题{page}', pages=[page], summary='要点', pitfall='易错点',
                         question='请回答。', answer='参考答案。')
            return json.dumps({'topics': [topic]})

        # 首批含待核对引用。第二批缺正文仍需停止并允许恢复。
        server.content = lambda pages: reply(2) if '1' in pages else '{"topics":[{"pages":[5],"title":"主题"}]}'
        log = self.quick(2, 'private-quick-token\n', self.input, **config)
        self.assertIn('第 2/3 批失败', log)
        self.assertIn('summary 缺失', log)
        self.assertIn('下次可从第 2 批继续', log)
        self.assertEqual(len(server.calls), 2)
        self.assertFalse(list(self.input.parent.glob('*.pdf')))
        first = server.calls[0][1]['messages'][1]['content']
        progress, = (self.input.parent / 'Renector/progress').glob('*.json')
        raw = progress.read_text(encoding='utf-8')
        self.assertNotIn('private-quick-token', raw)
        self.assertNotIn('知识点。', raw)
        self.assertEqual(len(json.loads(raw)), 1)
        self.assertEqual(json.loads(raw)[0][0]['pages'], [])
        self.assertTrue(json.loads(raw)[0][0]['pages_pending'])
        server.calls.clear()
        log = self.quick(2, '\n', self.input, **dict(config, STUDY_LLM_MODEL='another-model'))
        self.assertIn('预计请求 3 次', log)
        self.assertIn('预计请求 2 次', self.quick(2, '\n', self.input, **config))
        self.assertFalse(server.calls)
        server.content = lambda pages: reply(int(next(iter(pages))))
        log = self.quick(0, f'"{self.input}"\r\nprivate-quick-token\r\n', **config)
        self.assertEqual(log.count('API Key'), 1)
        self.assertIn('已恢复 1/3 批', log)
        self.assertIn('来源页码待核对', log)
        self.assertIn('预计请求 2 次', log)
        self.assertIn('第 3/3 批', log)
        self.assertEqual([auth for auth, _ in server.calls], ['Bearer private-quick-token'] * 2)
        self.assertFalse(progress.exists())
        texts = [first] + [data['messages'][1]['content'] for _, data in server.calls]
        self.assertTrue(all(len(text) <= 24000 for text in texts))
        self.assertEqual([int(p) for text in texts for p in json.loads(text)], [1, 3, 4, 5, 6, 7, 8])
        self.assertEqual(len(list(self.input.parent.glob('*.pdf'))), 1)

    def test_quick_response_diagnostics(self):
        deck(self.input, [(1, shape('分页'))])
        server, config = self.model()
        for reason, content, message in [('length', '{', '回复被截断'), ('stop', '   ', '未返回有效正文'),
                ('stop', '{private-content', '第 1 行第 2 列'), ('stop', '{}', '缺少 topics'),
                ('stop', '{"topics":[{"pages":[1],"title":"private-content"}]}', 'summary 缺失'),
                ('stop', '{"topics":[{"pages":[true]}]}', '页码类型不受支持')]:
            with self.subTest(message=message):
                server.finish_reason, server.content = reason, content
                log = self.quick(2, 'private-quick-token\n', self.input, **config)
                self.assertIn(message, log)
                self.assertNotIn('private-content', log)
        self.assertEqual(len(server.calls), 6)
        self.assertFalse(list(self.input.parent.glob('*.pdf')))

    def test_page_reference_forms(self):
        adapter = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'examples/study/adapter.py'))
        normalize = adapter['normalize_pages']
        pages = {n: [] for n in range(1, 87) if n != 9}
        for refs, expected in [(7, [7]), ('第 7 页', [7]), ('第1至3页、5，７', [1, 2, 3, 5, 7]),
                               ([8, 7, 6, 5, 4, 3, 2, 1, 1], list(range(1, 9))),
                               (['2', '4–6', '5', '第7页到第8页'], [2, 4, 5, 6, 7, 8]),
                               ('[1, 3, 6]', [1, 3, 6])]:
            with self.subTest(refs=refs):
                self.assertEqual(normalize(refs, pages), expected)
        for bad in [None, [], '', '页码未知', '3.14', 1.7, -1, True, {'page': 1}, ['1-9999'],
                    [1, '8-10'], [1, 87], [1, False], '10-1', '第1章第2页', '1,2,private']:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize(bad, pages)

    @unittest.skipUnless((os.name == 'nt' and TYPST.is_file()) or shutil.which('typst') or shutil.which('xelatex'),
                         'requires Typst or XeLaTeX')
    def test_quick_fourth_topic_pages(self):
        deck(self.input, [(1, shape(f'进程管理{i}')) for i in range(1, 11)])
        server, config = self.model()
        def topic(refs, index):
            return dict(title=f'主题{index}', pages=refs, summary=f'保留正文{index}', pitfall='易错点',
                        question='自测题', answer='答案')
        topics = [topic(refs, i) for i, refs in enumerate(
            [1, '第2至4页、6', ['7', 8, 8], list(range(1, 11)), [1, 999]], 1)]
        server.content = json.dumps({'topics': topics})
        log = self.quick(0, 'private-quick-token\n', self.input, **config)
        self.assertEqual(len(server.calls), 1)
        self.assertIn('第 5 个主题已保留', log)
        self.assertNotIn('第 4 个主题的 pages', log)
        if shutil.which('pdftotext'):
            pdf, = self.input.parent.glob('*.pdf')
            text = ''.join(subprocess.check_output(['pdftotext', '-enc', 'UTF-8', pdf, '-']).decode().split())
            for part in ['课件第1–10页', '保留正文4', '来源页码待核对', '保留正文5']:
                self.assertIn(part, text)
            self.assertNotIn('999', text)

    def test_deepseek_structured_boost(self):
        adapter = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'examples/study/adapter.py'))
        topic = dict(title='页面替换', pages=['87'], summary='简介。' * 110, pitfall='误解',
                     question='问题', answer='解析')
        def fake_post(prefix, payload, **kwargs):
            self.assertEqual(payload['response_format'], {'type': 'json_object'})
            self.assertEqual(payload['thinking'], {'type': 'disabled'})
            self.assertEqual(payload['max_tokens'], 8192)
            self.assertIn('"pages":[87]', payload['messages'][0]['content'])
            return {'choices': [{'message': {'content': '\ufeff```json\n' + json.dumps([topic]) + '\n```'}}]}
        generate = adapter['generate_boost']
        with patch.dict(os.environ, STUDY_LLM_URL='https://api.deepseek.com/chat/completions',
                        STUDY_LLM_MODEL='deepseek-flash'), patch.dict(generate.__globals__, post_model=fake_post):
            output = json.loads(generate('# 课件复习提纲\n## 87\t操作系统\nP\t0\t页面替换\n'))
        self.assertEqual(output, [dict(topic, pages=[87])])

    def test_invalid_boost(self):
        deck(self.input, [(1, shape('后进先出')), (0, shape('隐藏答案')), (1, '<p:pic/>')])
        self.assertIn('STUDY_LLM_URL', self.invoke(2, boost=True))
        server, config = self.model()
        for content, error in [('bad json', 'Invalid --boost JSON'),
                               ('{"topics":[{"pages":[2]}]}', 'Invalid slide reference'),
                               ('{"topics":[{"pages":[3]}]}', 'Invalid slide reference'),
                               ('{"topics":[{"pages":[1]}]}', 'Invalid --boost JSON')]:
            server.content = content
            log = self.invoke(2, boost=True, **config)
            self.assertIn(error, log)
            self.assertIn('material  skipped after llm', log)
            self.assertFalse(self.output.exists())
        deck(self.input, [(1, shape('字' * 24001))])
        self.assertIn('24000', self.invoke(2, boost=True, **config))
        self.assertEqual(len(server.calls), 4)

    @unittest.skipUnless((os.name == 'nt' and TYPST.is_file()) or shutil.which('typst') or shutil.which('xelatex'),
                         'requires Typst or XeLaTeX')
    def test_boost(self):
        deck(self.input, [(1, shape('栈是后进先出')), (0, shape('隐藏答案')), (1, shape('队列是先进先出'))])
        server, config = self.model()
        self.invoke(0, **config)
        self.assertEqual(server.calls, [])
        self.output = self.input.parent / 'boost.pdf'
        topic = dict(title='取出顺序', pages=[1, 3], summary='栈与队列的取出顺序不同。',
                     pitfall='不要混淆两种规则。', question='先放甲再放乙，栈先取谁？', answer='乙先出，因为它最后进入。')
        server.content = '```json\n' + json.dumps({'topics': [topic]}) + '\n```'
        self.assertIn('llm  OK', self.invoke(0, boost=True, **config))
        self.assertEqual(len(server.calls), 1)
        auth, body = server.calls[0]
        self.assertEqual(auth, 'Bearer test-only-token')
        self.assertNotIn('隐藏答案', str(body))
        self.assertNotIn(self.input.name, str(body))
        self.assertEqual(set(json.loads(body['messages'][1]['content'])), {'1', '3'})
        self.assertTrue(self.output.read_bytes().startswith(b'%PDF-'))
        if shutil.which('pdftotext'):
            raw = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', self.output, '-'])
            text = ''.join(raw.decode('utf-8').split())
            for part in ('取出顺序', '第1、3页', '不要混淆', '乙先出', '队列是先进先出'):
                self.assertIn(part, text)
            self.assertLess(text.index('自测'), text.index('乙先出'))
            self.assertLess(text.index('原文'), text.index('自测'))

    def lecture_fixture(self):
        deck(self.input, [(1, title('栈') + shape('后进先出')), (0, shape('隐藏答案')),
                          (1, shape('先进先出')), (1, shape('从栈顶取出')), (1, title('示意图') + '<p:pic/>'),
                          (1, shape('元素按下标访问'))] + [(0, shape('隐藏答案'))] * 3 + [(1, shape('入栈'))])
        server, config = self.model()
        plan = [dict(title='栈的基本操作', points=['存取顺序', '操作位置'], pages=[1, 4, 10]),
                dict(title='队列的特点', points=['先进先出'], pages=[3]),
                dict(title='数组的访问', points=['下标'], pages=[6])]

        def reply(data):
            if 'id' not in data:
                return json.dumps({'sections': plan})
            pages = list(map(int, data['pages']))
            blocks = [dict(type='paragraph', text='讲解' + data['title'], pages=pages,
                           points=list(range(1, len(data['points']) + 1))),
                      dict(type='exercise', text='检查第%d题' % data['id'], answer='参考解法', pages=pages)]
            if data['id'] == 1:
                blocks.insert(1, dict(type='table', rows=[['操作', '位置'], ['出栈', '栈顶']], pages=[4]))
                for kind in ('definition', 'knowledge_box', 'exam_box', 'mistake_box', 'example', 'formula', 'item'):
                    blocks.append(dict(type=kind, text='测试 & 100% #1', pages=[1]))
            return json.dumps(dict(id=data['id'], blocks=blocks))

        server.content = reply
        return server, config, plan, reply

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_lecture(self):
        server, config, _, _ = self.lecture_fixture()
        self.invoke(1, lecture=True, boost=True, **config)
        self.assertEqual(server.calls, [])
        for engine in ('typst', 'xelatex'):
            if not shutil.which(engine) and not (engine == 'typst' and os.name == 'nt' and TYPST.is_file()):
                continue
            server.calls.clear()
            self.output = self.input.with_name(engine + '.pdf')
            log = self.invoke(0, lecture=True, STUDY_PDF_ENGINE=engine, **config)
            self.assertIn('coverage  OK', log)
            calls = [json.loads(data['messages'][1]['content']) for _, data in server.calls]
            self.assertEqual(list(calls[0]), ['1', '3', '4', '6', '10'])
            self.assertEqual([list(c['pages']) for c in calls[1:]], [['1', '4', '10'], ['3'], ['6']])
            self.assertNotIn('隐藏答案', str(calls))
            self.assertNotIn(self.input.name, str(calls))
            self.assertTrue(self.output.read_bytes().startswith(b'%PDF-'))
            if shutil.which('pdftotext'):
                raw = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', self.output, '-'])
                text = ''.join(raw.decode('utf-8').split())
                for part in ('课件第1、4、10页', '栈顶', '图示待核对', '第5页', '参考解法'):
                    self.assertIn(part, text)
                self.assertLess(text.index('讲解栈'), text.index('讲解队列'))
                self.assertLess(text.index('检查第3题'), text.index('参考解法'))

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture build')
    def test_lecture_failure(self):
        server, config, plan, reply = self.lecture_fixture()
        for pages, error in [([1], 'omitted slide 4'), ([1, 2], 'Unknown or repeated slide 2'),
                             ([1, 1], 'Unknown or repeated slide 1')]:
            plan[0]['pages'] = pages
            self.assertIn(error, self.invoke(2, lecture=True, **config))
            self.assertEqual(len(server.calls), 1)
            server.calls.clear()
        plan[0]['pages'] = [1, 4, 10]
        for fault, error in [('page', 'Unassigned slide 4'), ('point', 'Missing explanation'),
                             ('width', 'Invalid table width'), ('json', 'Invalid lecture draft JSON')]:
            def invalid(data):
                if data.get('id') != 2:
                    return reply(data)
                draft = json.loads(reply(data))
                if fault == 'page':
                    draft['blocks'][0]['pages'] = [4]
                elif fault == 'point':
                    draft['blocks'][0]['type'] = 'example'
                elif fault == 'width':
                    draft['blocks'].append(dict(type='table', rows=[['A', 'B'], ['C']], pages=[3]))
                else:
                    return 'private error body'
                return json.dumps(draft)
            server.content = invalid
            log = self.invoke(2, lecture=True, **config)
            self.assertIn('Iteration 2/3: writer: ' + error, log)
            self.assertNotIn('private error body', log)
            self.assertEqual(len(server.calls), 3)
            self.assertFalse(self.output.exists())
            server.calls.clear()

    def test_section_failure_stops_before_next_request(self):
        deck(self.input, [(1, title(f'第{n}节 例题') + shape(f'练习{n}')) for n in range(1, 4)])
        server, config = self.model()
        topic = dict(title='第一题', pages=[1], summary='例题', pitfall='误区', question='问题', answer='解答')
        # 第二节引用上一节的原页，必须失败。第三节不应再计费。
        server.content = json.dumps({'topics': [topic]})
        log = self.invoke(2, boost=True, sections=True, **config)
        self.assertIn('Iteration 2/3: write: Invalid slide reference', log)
        self.assertIn('material  skipped after sections', log)
        self.assertEqual(len(server.calls), 2)
        self.assertFalse(self.output.exists())

    @unittest.skipUnless((os.name == 'nt' and TYPST.is_file()) or shutil.which('typst') or shutil.which('xelatex'),
                         'requires a PDF engine')
    def test_section_notes(self):
        deck(self.input, [(1, title('1.1 栈') + shape('先进后出')),
                          (0, title('1.2 隐藏') + shape('隐藏答案')),
                          (1, title('1.1 栈续页') + shape('栈顶')),
                          (1, title('1.2 插图') + '<p:pic/>'),
                          (1, title('1.3 队列') + shape('先进先出'))])
        server, config = self.model()
        self.assertIn('sections  OK', self.invoke(0, sections=True, **config))
        self.assertEqual(server.calls, [])
        self.output = self.input.parent / 'sections.pdf'
        def reply(pages):
            n = int(next(iter(pages)))
            topic = dict(title=f'主题{n}', pages=[n], summary=f'讲解{n}', pitfall='误区', question='问题', answer='答案')
            return json.dumps({'topics': [topic]})
        server.content = reply
        self.invoke(0, boost=True, sections=True, **config)
        calls = [json.loads(data['messages'][1]['content']) for _, data in server.calls]
        self.assertEqual([list(pages) for pages in calls], [['1', '3'], ['5']])
        self.assertNotIn('隐藏答案', str(calls))
        self.assertTrue(self.output.read_bytes().startswith(b'%PDF-'))
        if shutil.which('pdftotext'):
            raw = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', self.output, '-'])
            text = ''.join(raw.decode('utf-8').split())
            self.assertLess(text.index('讲解1'), text.index('栈顶'))
            self.assertLess(text.index('栈顶'), text.index('待核对'))
            self.assertLess(text.index('待核对'), text.index('讲解5'))
            self.assertLess(text.index('讲解5'), text.index('先进先出'))

    def test_section_page_limit(self):
        deck(self.input, [(1, title('1.2 主题') + shape('首张'))] + [(1, shape('材料'))] * 12
             + [(1, title('1.2 同一主题续页') + shape('结尾'))])
        server, config = self.model()
        server.content = json.dumps({'topics': [dict(title='主题', pages=[1], summary='摘要',
                                                      pitfall='误区', question='问题', answer='答案')]})
        self.assertIn('Iteration 2/2', self.invoke(2, boost=True, sections=True, **config))
        calls = [json.loads(data['messages'][1]['content']) for _, data in server.calls]
        self.assertEqual([list(pages) for pages in calls], [list(map(str, range(1, 8))), list(map(str, range(8, 15)))])

    def test_reading_layout(self):
        adapter = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'examples/study/adapter.py'))
        note = ('# 课件复习提纲\n## 1\t1.1 传输层\nP\t0\t说明：使用 | 和 ｜ 作为文字。\n'
                'P\t0\t协议类别\nP\t1\t面向连接\nP\t1\t无连接\n## 2\t1.1 传输层\n'
                'T\t1\nR\t协议\t特点\nR\tTCP\t可靠 & 有序\nR\tTCP\t可靠 & 有序\nC\t端口\n'
                'T\t0\nR\t1. 引言\nR\t2. 总结\nI\n## 4\t1.1 传输层\nP\t0\t继续。\n')
        tex = adapter['typeset'](note, '示例.pptx', '', True)
        self.assertNotIn(r'\begin{knowledgebox}', tex)
        self.assertIn(r'\SlideText{说明：}', tex)
        self.assertIn(r'\SlideLabel{协议类别}', tex)
        self.assertEqual(tex.count(r'\begin{SlideTable}'), 1)
        self.assertEqual(tex.count(r'可靠 \& 有序'), 2)
        self.assertIn(r'\SlideItem{1. 引言}', tex)
        self.assertIn('课件第 1–2 页', tex)
        self.assertIn('课件第 4 页', tex)
        self.assertNotIn('课件第 1–4 页', tex)
        self.assertEqual(set(adapter['model_pages'](note)), {1, 2, 4})
        blocks, toc = adapter['handout'](note, '')
        self.assertFalse(toc)
        self.assertEqual(sum(b['kind'] == 'table' for b in blocks), 1)
        long_note = note + ''.join(f'## {i}\t1.2 网络层\nP\t0\t第 {i} 页。\n' for i in range(5, 14))
        self.assertTrue(adapter['handout'](long_note, '')[1])

    def test_chapter_layout(self):
        adapter = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'examples/study/adapter.py'))
        note = ('# 课件复习提纲\n## 1\t第一章 概述\nP\t0\t模型。\n## 2\t1.1 协议\nP\t0\t比较两种协议。\n'
                '## 3\t1.1.1 传输层\nP\t0\tTCP是面向连接的。\nP\t0\tUDP是无连接的。\n'
                'P\t0\t注意：这是普通段落。\nP\t0\t甲方的职责是提出需求。\nP\t0\t乙方的职责是实施项目。\n'
                + ''.join(f'## {i}\t补充材料\nP\t0\t第 {i} 页。\n' for i in range(4, 13)))
        topics = [dict(title=t, pages=[3], summary='传输层。', pitfall='易错 & 提示',
                       question='含义？', answer='答案。') for t in ('定义', '对比')]
        tex = adapter['typeset'](note, '2026-网络工程第1章.pptx', json.dumps(topics), True)
        self.assertIn(r'\newcommand{\ReviewCourse}{网络工程}', tex)
        self.assertIn(r'\tableofcontents\clearpage', tex)
        self.assertIn(r'\SlideContents{2}', tex)
        self.assertIn(r'\SlideTopic{传输层}', tex)
        self.assertIn(r'\SlideText{注意：}', tex)
        self.assertEqual(tex.count(r'\begin{SlideTable}'), 2)
        self.assertIn(r'{TCP} & {是面向连接的。}', tex)
        self.assertIn(r'\begin{knowledgebox}', tex)
        self.assertIn(r'\begin{mistakebox}', tex)
        self.assertIn(r'易错 \& 提示', tex)
        self.assertLess(tex.index(r'\SlideSection{考前自测清单}'), tex.index(r'\begin{answerbox}'))

    @unittest.skipUnless((os.name == 'nt' and TYPST.is_file()) or shutil.which('typst') or shutil.which('xelatex'),
                         'requires a PDF engine')
    def test_multicolumn_import(self):
        def cell(text, attr=''):
            return f'<a:tc {attr}><a:txBody><a:p><a:r><a:t>{text}</a:t></a:r></a:p></a:txBody></a:tc>'
        table = ('<p:graphicFrame><a:graphic><a:graphicData><a:tbl><a:tblPr firstRow="1"/><a:tr>'
                 + cell('网络平台') + cell('交换设备') + cell('全局管理', 'rowSpan="2"') + '</a:tr><a:tr>'
                 + cell('系统平台') + cell('数据服务') + cell('', 'vMerge="1"') + '</a:tr>'
                 '</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')
        deck(self.input, [(1, shape('教学示例') + table)])
        self.invoke(0)
        if shutil.which('pdftotext'):
            text = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', self.output, '-']).decode('utf-8')
            self.assertIn('各行共同涉及全局管理', ''.join(text.split()))
            self.assertNotIn('｜', text)
            self.assertIn('交换设备', text)
            self.assertIn('数据服务', text)

    def test_bad_inputs(self):
        self.input.write_bytes(b'bad')
        self.assertIn('PPTX', self.invoke(2))
        deck(self.input, [(1, '<p:pic/>'), (0, shape('hidden'))])
        self.assertIn('OCR', self.invoke(2))
        self.input = self.input.with_suffix('.ppt')
        self.assertIn('.pptx', self.invoke(2))
        self.assertFalse(self.output.exists())

    @unittest.skipUnless((os.name == 'nt' and TYPST.is_file()) or shutil.which('typst') or shutil.which('xelatex'),
                         'requires Typst or XeLaTeX')
    def test_visible_slides(self):
        table = ('<p:graphicFrame><a:graphic><a:graphicData><a:tbl><a:tr><a:tc><a:txBody>'
                 '<a:p><a:r><a:t>入队</a:t></a:r></a:p></a:txBody></a:tc></a:tr></a:tbl>'
                 '</a:graphicData></a:graphic></p:graphicFrame>')
        deck(self.input, [(1, '<p:grpSp>' + shape('先进先出') * 2 + '</p:grpSp>'),
                          (0, shape('隐藏页')), (1, table), (1, '<p:pic/>')])
        self.assertIn('material  OK', self.invoke(0))
        pdf = self.output.read_bytes()
        self.assertTrue(pdf.startswith(b'%PDF-'))
        if shutil.which('pdftotext'):
            raw = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', self.output, '-'])
            text = ''.join(raw.decode('utf-8').split())
            self.assertEqual(text.count('先进先出'), 1)
            self.assertNotIn('隐藏页', text)
            self.assertNotIn('课件第2页', text)
            self.assertLess(text.index('课件第3页'), text.index('入队'))
            self.assertLess(text.index('入队'), text.index('课件第4页'))
            self.assertIn('待核对', text)
            self.assertLess(text.index('先进先出'), text.index('入队'))
        self.invoke(1)
        self.assertEqual(self.output.read_bytes(), pdf)


if __name__ == '__main__':
    unittest.main(verbosity=2)
