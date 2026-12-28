"""Loopback-only fault injection for interactive lecture recovery and billing limits."""
import json
from pathlib import Path
import runpy
import sys
import time
import unittest


slides = runpy.run_path(str(Path(__file__).with_name('test_slides.py')))
adapter = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'examples/study/adapter.py'))


def plan(count=1):
    return dict(sections=[dict(title=f'主题{i}', goal='理解机制', pages=[i]) for i in range(1, count + 1)], omissions=[])


def draft(n=1):
    return dict(id=n, blocks=[dict(type='paragraph', pages=[n], text='本节讲解')])


class Recovery(unittest.TestCase):
    def setUp(self):
        self.fixture = slides['Slides']()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.server, self.config = self.fixture.model()
        self.queue, self.requests = [], []
        self.config['STUDY_CACHE_DIR'] = str(self.fixture.input.parent / 'cache')
        queue, history = self.queue, self.requests

        class Handler(self.server.RequestHandlerClass):
            def do_POST(self):
                messages = json.loads(self.rfile.read(int(self.headers['Content-Length'])))['messages']
                history.append((messages[0]['content'], json.loads(messages[1]['content']), time.monotonic()))
                answer = queue.pop(0) if queue else 400
                status = 429 if answer == 'quota' else answer if isinstance(answer, int) else 200
                self.send_response(status)
                if status == 429:
                    self.send_header('Retry-After', '2')
                self.end_headers()
                if answer == 'quota':
                    self.wfile.write(b'{"error":{"type":"insufficient_quota","message":"malformed-private-response"}}')
                    return
                reason = 'length' if answer == 'cut' else 'stop'
                text = json.dumps(answer) if isinstance(answer, dict) else 'malformed-private-response'
                self.wfile.write(json.dumps(dict(choices=[dict(message=dict(content=text), finish_reason=reason)])).encode())

        self.server.RequestHandlerClass = Handler
        self.deck(1)

    def deck(self, count):
        slides['deck'](self.fixture.input, [(1, slides['shape'](f'合成材料{i}')) for i in range(1, count + 1)])

    def generate(self, responses, expected=0, review=False):
        self.queue.extend(responses)
        before = len(self.requests)
        args = ['--auto-repair'] + (['--review'] if review else [])
        log = self.fixture.quick(expected, 'private-quick-token\n', self.fixture.input, *args, book=True, **self.config)
        self.assertEqual(len(self.requests) - before, len(responses), log)
        self.assertNotIn('malformed-private-response', log + str(self.requests))
        return log

    def test_local_normalization_without_resending(self):
        body = draft()
        body['id'] = '1'
        body['blocks'][0]['pages'] = ['1', 1, 1]
        log = self.generate([plan(), body, dict(id='1', passed=True, issues=[])], review=True)
        self.assertIn('blocks[0].pages 去重', log)
        self.assertIn('2 次本地修复、0 次网络重试、0 次模型纠错', log)

    def test_bad_plan_wrong_id_then_rate_limit(self):
        self.deck(2)
        bad = plan(2)
        bad['sections'][1]['pages'] = [1]
        log = self.generate([bad, plan(2), draft(), draft(), 429, draft(2)])
        self.assertIn('Unknown or repeated slide 1', self.requests[1][0])
        self.assertEqual([data.get('id') for _, data, _ in self.requests], [None, None, 1, 2, 2, 2])
        self.assertIn('需要小节 id=2', self.requests[-1][0])
        self.assertEqual(self.requests[-2][:2], self.requests[-1][:2])
        self.assertGreaterEqual(self.requests[-1][2] - self.requests[-2][2], 2)
        self.assertIn('1 次网络重试、2 次模型纠错', log)

    def test_mixed_failures_stop_then_resume_valid_progress(self):
        bad = draft()
        bad['blocks'][0]['pages'] = [8]
        log = self.generate([plan(), 503, 'invalid', bad], 2)
        self.assertIn('本步已重试 2 次', log)
        self.assertIn('Unassigned slide 8', log)
        self.assertIn('语法错误', self.requests[-1][0])
        self.assertFalse(list(self.fixture.input.parent.glob('*.pdf')))
        log = self.generate([draft()])
        self.assertIn('已恢复本地进度', log)
        self.assertNotIn('上次回复未通过校验', self.requests[-1][0])

    def test_global_limit(self):
        self.deck(3)
        log = self.generate(['invalid', 'invalid', plan(3), 'invalid', 'invalid', draft(),
                             'invalid', 'invalid', draft(2), 'invalid'], 2)
        self.assertIn('合计最多 10 次', log)
        self.assertIn('本次自动恢复额度已用完', log)

    def test_review_incomplete_and_auth_fatal(self):
        log = self.generate([plan(), draft(), 401], 2, review=True)
        self.assertIn('HTTP 401', log)
        self.assertNotIn('保留初稿', log)
        log = self.generate(['cut', 'cut', 'cut'], review=True)
        self.assertIn('明显缩短回复', self.requests[-1][0])
        self.assertIn('1 节审核不完整', log)
        report = next(self.fixture.input.parent.glob('*.review.txt')).read_text(encoding='utf-8')
        self.assertIn('未完成审核 1 节，未发现问题 0 节', report)
        self.assertIn('回复被截断', report)

    def test_hard_failures_and_server_wait_bounds(self):
        self.assertIn('模型服务额度不足', self.generate(['quota'], 2))
        for code in (400, 402, 403, 404):
            self.assertIn(f'HTTP {code}', self.generate([code], 2))
        for value, expected in [('90', 61), ('1', 1), (None, 0), ('bad', 0),
                                ('Sun, 06 Nov 1994 08:49:37 GMT', 0), ('Sun, 06 Nov 2094 08:49:37 GMT', 61)]:
            self.assertEqual(adapter['retry_delay'](value), expected)


if __name__ == '__main__':
    unittest.main()
