"""Local-only H5 integration test. Run after building workflow_study with lecture support."""
import asyncio
import json
import os
import re
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from unittest.mock import patch
from urllib.parse import quote
from zipfile import ZipFile

from aiohttp.test_utils import TestClient, TestServer


ROOT = Path(__file__).resolve().parents[2]
bridge = runpy.run_path(str(ROOT / 'examples/study/web/server.py'))
with patch.object(sys, 'argv', ['test_slides.py', str(bridge['EXE'])]):
    fixtures = runpy.run_path(str(ROOT / 'tests/study/test_slides.py'))


async def exercise(slides):
    def nodes(task):
        return re.findall(r'^第 (?!\d+ 个子步骤).*? \[([a-z_]+)\]$', '\n'.join(task['events']), re.M)

    target = bridge['launch_target']
    with patch.dict(target.__globals__, running_config=lambda port: {'teaching': port == 8766}):
        assert target(8765) == (8766, True)
    with patch.dict(target.__globals__, running_config=lambda port: {'installed': True} if port == 8765 else None):
        assert target(8765) == (8766, False)
    with patch.dict(target.__globals__, running_config=lambda port: {'teaching': True}):
        assert target(8765) == (8765, True)
    flags = bridge['generator_flags']
    assert flags(dict(refine=True, review=True)) == ['--classic', '--refine-plan', '--review']
    assert flags(dict(refine=False, review=False)) == ['--classic']
    assert flags(dict(teaching=False, refine=True, review=True)) == ['--classic', '--review']
    assert flags(dict(teaching=True, refine=True, review=False)) == ['--teaching']
    title = bridge['course_title']
    assert title(None) == title('bad%FF.pptx') == title('notes.txt') == ''
    assert title(quote('../folder/课件\x00\r\n\u202e.PPTX')) == '课件'
    assert title(quote('字' * 255 + '.pptx')) == '字' * 120
    server, env, _, reply = slides.lecture_fixture()
    with ZipFile(slides.input, 'a') as deck:
        deck.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
    def respond(data):
        if 'sections' in data:
            return '{"keep":true}'
        if 'blocks' in data:
            return json.dumps(dict(id=data['id'], passed=True, issues=[]))
        return reply(data)
    server.content = respond
    os.environ.update(env)
    if fixtures['TYPST'].is_file():
        os.environ['STUDY_PDF_ENGINE'] = 'typst'
    headers = {'Host': '127.0.0.1:8765', 'X-Renector': '1'}
    async with TestClient(TestServer(bridge['make_app'](8765)), headers=headers) as client:
        async def wait_for(state):
            async with asyncio.timeout(60):
                while True:
                    task = await (await client.get(uri)).json()
                    assert task['state'] != 'failed', task
                    assert 'local-only-token' not in json.dumps(task)
                    if task['state'] == state:
                        return task
                    await asyncio.sleep(.2)

        assert (await client.get('/api/config', headers={'Origin': 'https://example.org'})).status == 403
        assert (await (await client.get('/api/config')).json())['teaching'] is True
        assert (await client.post('/api/jobs', data=b'not a deck')).status == 400
        data = slides.input.read_bytes()
        job = await (await client.post('/api/jobs?review=1&refine=1', data=data)).json()
        assert job['settings'] == dict(review=True, refine=True)
        uri = '/api/jobs/' + job['id']
        assert (await client.post('/api/jobs', data=data)).status == 409
        task = await wait_for('ready')
        assert task['maximum'] == 18 and task['pages'] == 5 and not server.calls
        assert any('6 次自动恢复额度已计入上限' in line for line in task['events'])
        assert nodes(task) == ['import', 'extract', 'render', 'knowledge', 'plan'], task
        assert (await client.post(uri + '/authorize', data=b'bad\nkey')).status == 400
        canceled = await (await client.post(uri + '/cancel')).json()
        assert canceled['state'] == 'canceled' and nodes(canceled)[-1] == 'plan'
        assert (await client.post(uri + '/retry')).status == 200
        await wait_for('ready')
        assert not server.calls
        assert (await client.post(uri + '/authorize', data=b'local-only-token')).status == 200
        assert (await client.post(uri + '/authorize', data=b'local-only-token')).status == 409
        task = await wait_for('done')
        assert len(server.calls) == 8 and task['files'] == ['pdf', 'review']
        assert nodes(task) == ['import', 'extract', 'render', 'knowledge', 'plan', 'refine_plan', 'chapters',
                               *(['writer', 'review'] * 3), 'coverage', 'material'], task
        assert '第 3/3 节 [review]' in task['events']
        assert (await (await client.get(uri + '/files/pdf')).read()).startswith(b'%PDF-')
        assert '未发现问题 3 节' in (await (await client.get(uri + '/files/review')).read()).decode()
        assert (await client.post(uri + '/delete')).status == 200
        assert (await client.get(uri)).status == 404
        print('OK: upload, preview, cancel, retry, confirmation, 8 local requests, PDF, report and cleanup')

        # 新页面明确关闭教学规划时，即使误带旧参数也不再请求规划复核。
        server.calls.clear()
        job = await (await client.post('/api/jobs?teaching=0&refine=1&review=0', data=data)).json()
        uri = '/api/jobs/' + job['id']
        assert job['settings'] == dict(teaching=False, review=False)
        assert (await wait_for('ready'))['maximum'] == 12 and not server.calls
        assert (await client.post(uri + '/cancel')).status == 200
        assert (await client.post(uri + '/delete')).status == 200

        fixtures['deck'](slides.input, [(1, fixtures['shape']('栈的特点是后进先出')), (0, fixtures['shape']('隐藏答案')),
                                        (1, fixtures['shape']('课程学时安排'))])
        with ZipFile(slides.input, 'a') as deck:
            deck.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        def teach(data):
            if 'blocks' in data:
                issue = dict(type='unclear', page=1, block=1, quote='后进先出', problem='缺少顺序',
                             suggestion='解释入栈顺序', replacement=dict(text='最后入栈的元素最先出栈。'))
                return json.dumps(dict(id=data['id'], passed=False, issues=[issue]))
            if 'id' in data:
                return json.dumps(dict(id=data['id'], blocks=[dict(type='paragraph', pages=[1], text='栈有顺序。')]))
            return json.dumps(dict(sections=[dict(title='栈', goal='解释出栈次序', pages=[1])],
                                   omissions=[dict(page=3, reason='课时安排不单独讲解')]))

        server.content = teach
        name = quote(r'C:\private\本地封面标题.pptx')
        job = await (await client.post('/api/jobs?teaching=1&review=1', data=slides.input.read_bytes(),
                                       headers={'X-Renector-Name': name})).json()
        uri = '/api/jobs/' + job['id']
        task = await wait_for('ready')
        assert task['settings'] == dict(teaching=True, review=True)
        assert task['maximum'] == 11 and task['pages'] == 2 and not server.calls
        assert nodes(task) == ['import', 'extract', 'render', 'knowledge', 'overview', 'syllabus'], task
        assert task['events'][-1].endswith('[authorize]') and '第 2 个子步骤 [dedupe]' in task['events']
        assert (await client.post(uri + '/authorize', data=b'local-only-token')).status == 200
        task = await wait_for('done')
        assert nodes(task)[-6:] == ['chapters', 'writer', 'review', 'revision', 'coverage', 'material'], task
        assert '第 1/1 节 [revision]' in task['events']
        assert [line.split('[')[1][:-1] for line in task['events'] if '个子步骤 [' in line] == [
            'dedupe', 'authorize', 'match', 'typeset', 'verify', 'report', 'publish', 'downloads'], task
        calls = [json.loads(body['messages'][1]['content']) for _, body in server.calls]
        assert len(calls) == 3 and list(calls[0]['pages']) == ['1', '3'] and calls[0]['figures'] == []
        assert list(calls[1]['pages']) == list(calls[2]['pages']) == ['1']
        assert calls[1]['goal'] == '解释出栈次序' and calls[2]['blocks'][0]['text'] == '栈有顺序。'
        assert all(word not in str(server.calls) for word in ('本地封面标题', '隐藏答案', 'private'))
        assert task['files'] == ['pdf', 'review']
        report = await (await client.get(uri + '/files/review')).text()
        assert '已修订 1 个内容块' in report and '最后入栈的元素最先出栈' in report
        assert '全章取舍' in report and '课时安排不单独讲解' in report
        pdf = await (await client.get(uri + '/files/pdf')).read()
        assert pdf.startswith(b'%PDF-')
        if shutil.which('pdftotext'):
            raw = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', '-', '-'], input=pdf)
            content = ''.join(raw.decode('utf-8').split())
            assert '本地封面标题' in content and 'private' not in content
            assert '最后入栈的元素最先出栈' in content and '栈有顺序' not in content
        assert (await client.post(uri + '/delete')).status == 200
        assert (await client.get(uri)).status == 404
        print('OK: explicit classic, teaching, local title, 3 local requests, verified revision, PDF and report')

        # 取消发生在服务要求的等待窗口里，后续自动重试不得发出。
        class Busy(server.RequestHandlerClass):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                server.calls.append('busy')
                self.send_response(429)
                self.send_header('Retry-After', '4')
                self.end_headers()

        server.RequestHandlerClass = Busy
        server.calls.clear()
        job = await (await client.post('/api/jobs?teaching=1&review=0', data=slides.input.read_bytes())).json()
        uri = '/api/jobs/' + job['id']
        await wait_for('ready')
        assert not server.calls
        assert (await client.post(uri + '/authorize', data=b'local-only-token')).status == 200
        async with asyncio.timeout(15):
            while True:
                task = await (await client.get(uri)).json()
                assert task['state'] == 'running', task
                if any('第 1/2 次网络重试' in e and '等待 4 秒' in e for e in task['events']):
                    break
                await asyncio.sleep(.1)
        assert (await (await client.post(uri + '/cancel')).json())['state'] == 'canceled'
        await asyncio.sleep(4.6)
        assert server.calls == ['busy']
        assert (await client.post(uri + '/delete')).status == 200
        print('OK: cancel during HTTP 429 backoff, no later request')


if __name__ == '__main__':
    fixture = fixtures['Slides']()
    fixture.setUp()
    try:
        with patch.dict(os.environ):
            asyncio.run(exercise(fixture))
    finally:
        fixture.doCleanups()
