"""Exercise the real C++ graph against a loopback Chat Completions fixture."""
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


EXE = Path(sys.argv.pop(1)).resolve()
DEPS = Path(__file__).resolve().parents[2] / '.deps'


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.requests.append((self.path, self.headers.get('Authorization'), body))
        self.send_response(self.server.status)
        self.end_headers()
        self.wfile.write(json.dumps(self.server.payload).encode())


class StudyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='study test ', dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.output = self.folder / 'lesson.pdf'
        self.env = {key: value for key, value in os.environ.items() if not key.startswith('STUDY_LLM_')}
        self.env['NO_PROXY'] = '*'
        self.env['STUDY_PDF_ENGINE'] = 'xelatex'

    def start_model(self, status, payload):
        server = HTTPServer(('127.0.0.1', 0), Model)
        server.status, server.payload, server.requests = status, payload, []
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.env.update(STUDY_LLM_MODEL='test-model', STUDY_LLM_KEY='dummy-test-token',
                        STUDY_LLM_URL=f'http://127.0.0.1:{server.server_port}/v1/chat/completions')
        return server

    def run_graph(self, topic, code, model=False):
        args = [EXE, topic, self.output] + (['--llm'] if model else [])
        proc = subprocess.run(args, env=self.env, timeout=100, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        text = proc.stdout.decode('utf-8', errors='replace')
        self.assertEqual(proc.returncode, code, text)
        self.assertNotIn('dummy-test-token', text)
        self.assertEqual(list(self.folder.glob('workflow-study-*')), [])
        return text

    def test_cli_help(self):
        self.env.update(PATH=str(self.folder), STUDY_LLM_KEY='dummy-test-token')
        for args in (['--help'], ['-h'], ['help'], ['/?'], ['slides', '--help']):
            with self.subTest(args=args):
                result = subprocess.run([EXE, *args], cwd=self.folder, env=self.env, timeout=10,
                                        capture_output=True, encoding='utf-8')
                self.assertEqual(result.returncode, 0)
                for term in ('笔记模式', '课件模式', 'slides', '--llm', '--boost', 'STUDY_PDF_ENGINE',
                             'STUDY_LLM_URL', 'STUDY_LLM_MODEL', 'STUDY_LLM_KEY', 'STUDY_LLM_CREDIT'):
                    self.assertIn(term, result.stdout)
                self.assertNotIn('dummy-test-token', result.stdout + result.stderr)
                self.assertEqual(list(self.folder.iterdir()), [])

    def test_model_footer(self):
        adapter = runpy.run_path(str(DEPS.parent / 'examples/study/adapter.py'))
        logo = 'assets/logos/deepseek.pdf'
        note = '# 递归\n## 定义\n递归调用。'
        for model, label, hint, expected, icon in (
            ('deepseek-flash', '', '提示', 'deepseek-flash', logo),
            ('vendor/DeepSeek-V4-Pro', '', '提示', 'vendor/DeepSeek-V4-Pro', logo),
            ('other', 'deepseek', '提示', 'DeepSeek', logo),
            ('deepseek-flash', '个人助教', '提示', '个人助教', ''),
            ('notdeepseek-flash', '', '提示', 'notdeepseek-flash', ''),
            ('deepseek-flash', '', '', '', ''),
        ):
            with self.subTest(model=model, label=label, hint=hint), \
                    patch.dict(os.environ, STUDY_LLM_MODEL=model, STUDY_LLM_CREDIT=label):
                tex = adapter['typeset'](note, 'recursion', hint)
                self.assertIn(r'\ReviewAI{' + expected + '}', tex)
                self.assertIn(r'\ReviewAILogo{' + icon + '}', tex)
                with tempfile.TemporaryDirectory(dir=self.folder) as work:
                    folder = Path(work)
                    adapter['write_typst'](folder, note, 'recursion', hint)
                    data = json.loads((folder / 'lesson.json').read_text(encoding='utf-8'))
                    self.assertEqual((data['credit'], data['logo']), (expected, bool(icon)))
                    self.assertEqual((folder / 'credit.pdf').is_file(), bool(icon))
                    if icon:
                        self.assertEqual((folder / 'credit.pdf').read_bytes(), (adapter['REVIEW'] / icon).read_bytes())

    def test_missing_or_ambiguous_note(self):
        for topic, reason in (('../unknown', 'No matching'), ('对照答案', 'Multiple notes'), ('   ', 'Empty topic')):
            with self.subTest(topic=topic):
                text = self.run_graph(topic, 2, True)
                self.assertIn(reason, text)
                self.assertIn('llm  skipped after knowledge', text)
                self.assertIn('material  skipped after knowledge', text)
                self.assertFalse(self.output.exists())

    def test_missing_credentials_and_service_failure(self):
        self.assertIn('STUDY_LLM_URL', self.run_graph('recursion', 2, True))
        server = self.start_model(401, {'error': 'private error details'})
        text = self.run_graph('recursion', 2, True)
        self.assertIn('HTTP 401', text)
        self.assertNotIn('private error details', text)
        self.assertIn('material  skipped after llm', text)
        server.status = 200
        self.assertIn('Invalid Chat Completions response', self.run_graph('queue', 2, True))
        self.assertFalse(self.output.exists())

    def test_missing_tex(self):
        self.env['PATH'] = str(self.folder)
        self.assertIn('XeLaTeX not found', self.run_graph('queue', 2))
        self.assertFalse(self.output.exists())

    def test_invalid_engine(self):
        self.env['STUDY_PDF_ENGINE'] = '../other'
        self.assertIn('STUDY_PDF_ENGINE', self.run_graph('queue', 2))
        self.assertFalse(self.output.exists())

    @unittest.skipUnless((DEPS / 'bin/typst.exe').is_file() and os.name == 'nt', 'requires local Typst')
    def test_typst_without_tex(self):
        self.env.pop('STUDY_PDF_ENGINE')
        self.env['PATH'] = str(self.folder)
        self.assertIn('material  OK', self.run_graph('recursion', 0))
        self.assertTrue(self.output.read_bytes().startswith(b'%PDF-'))
        if shutil.which('pdftotext'):
            text = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', self.output, '-'])
            self.assertIn('期末复习资料'.encode(), text)
            self.assertIn('递归返回时'.encode(), text)

    @unittest.skipUnless((DEPS / 'tectonic-cache/ready').is_file() and os.name == 'nt', 'requires warm Tectonic')
    def test_cached_tectonic_without_tex(self):
        self.env.update(PATH=str(self.folder), STUDY_PDF_ENGINE='tectonic', STUDY_LLM_CREDIT='deepseek')
        server = self.start_model(200, {'choices': [{'message': {'content': '先核对当前队尾。'}}]})
        self.assertIn('material  OK', self.run_graph('queue', 0, True))
        self.assertEqual(len(server.requests), 1)
        self.assertTrue(self.output.read_bytes().startswith(b'%PDF-'))
        if shutil.which('pdftotext'):
            text = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', self.output, '-'])
            self.assertIn('循环队列'.encode(), text)
            self.assertIn(b'DeepSeek', text)

    @unittest.skipUnless(shutil.which('xelatex'), 'requires XeLaTeX')
    def test_local_only_and_existing_output(self):
        server = self.start_model(500, {})
        self.assertIn('material  OK', self.run_graph('递归', 0))
        original = self.output.read_bytes()
        self.assertTrue(original.startswith(b'%PDF-'))
        if shutil.which('pdffonts'):
            fonts = subprocess.check_output(['pdffonts', self.output])
            self.assertIn(b'Parisienne', fonts)
        if shutil.which('pdftotext'):
            text = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', self.output, '-'])
            self.assertIn('期末复习资料'.encode(), text)
            self.assertIn(b'recursion', text)
            self.assertNotIn(b'test-model', text)
        self.run_graph('queue', 1, True)
        self.assertEqual(original, self.output.read_bytes())
        self.assertEqual(server.requests, [])

    @unittest.skipUnless(shutil.which('xelatex'), 'requires XeLaTeX')
    def test_llm_round_trip(self):
        hint = r'核对队尾位置。50% & $x$ #1 _ {} \undefinedcommand ^ ~'
        server = self.start_model(200, {'choices': [{'message': {'content': hint}}]})
        self.env['STUDY_LLM_CREDIT'] = 'deepseek'
        self.assertIn('llm  OK', self.run_graph('queue', 0, True))
        self.assertTrue(self.output.read_bytes().startswith(b'%PDF-'))
        self.assertEqual(len(server.requests), 1)
        route, auth, body = server.requests[0]
        self.assertEqual((route, auth), ('/v1/chat/completions', 'Bearer dummy-test-token'))
        self.assertEqual(body['model'], 'test-model')
        self.assertIn('循环队列', body['messages'][1]['content'])
        self.assertNotIn('递归', str(body))
        if shutil.which('pdftotext'):
            pdf_text = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', self.output, '-'])
            self.assertIn(b'undefinedcommand', pdf_text)
            self.assertIn(b'DeepSeek', pdf_text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
