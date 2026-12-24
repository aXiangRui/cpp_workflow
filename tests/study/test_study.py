"""Exercise the real C++ graph against a loopback Chat Completions fixture."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest


EXE = Path(sys.argv.pop(1)).resolve()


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
