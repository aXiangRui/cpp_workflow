"""图文工作流集成测试。只访问本机的模拟视觉和生图服务。"""

import base64
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_slides import EXE, TYPST, deck, shape

try:
    from PIL import Image
    import pymupdf
except ImportError:
    Image = None

SPEC = {'type': 'topology', 'title': '设备连接', 'nodes': [{'id': 'a', 'label': '交换机'},
        {'id': 'b', 'label': '服务器'}], 'edges': [{'from': 'a', 'to': 'b'}]}
PIC = '<p:pic><p:blipFill><a:blip r:embed="im"/><a:srcRect l="50000"/></p:blipFill></p:pic>'


@unittest.skipUnless(Image, 'requires Pillow and PyMuPDF')
class ImagePipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / '测试课件.pptx'
        im = Image.new('RGB', (120, 64), 'white')
        im.paste('red', (0, 0, 60, 64))
        buf = io.BytesIO()
        im.save(buf, 'PNG')
        self.png = buf.getvalue()
        self.make_ppt([(0, PIC + shape('隐藏')), (1, PIC + shape('交换机连接服务器'))])
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('STUDY_')}
        self.engines = [e for e in ['typst', 'xelatex'] if shutil.which(e) or e == 'typst' and TYPST.exists()]
        self.calls = []
        case = self

        class Service(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                case.calls.append((self.path, self.headers.get('Authorization'), data))
                payload = case.response(data)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode('utf-8'))

        service = HTTPServer(('127.0.0.1', 0), Service)
        thread = threading.Thread(target=service.serve_forever, args=(0.03,), daemon=True)
        thread.start()
        self.addCleanup(service.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(service.shutdown)
        for name in ('VISION', 'IMAGE', 'LLM'):
            self.env[f'STUDY_{name}_URL'] = f'http://127.0.0.1:{service.server_port}/{name}'
            self.env[f'STUDY_{name}_MODEL'] = name
            self.env[f'STUDY_{name}_KEY'] = 'test-token-' + name
        self.env['NO_PROXY'] = '*'
        self.spec = SPEC
        self.response = self.reply

    def make_ppt(self, pages):
        deck(self.src, pages)
        with ZipFile(self.src, 'a') as z:
            for i in range(1, len(pages) + 1):
                z.writestr(f'ppt/slides/_rels/slide{i}.xml.rels', '<Relationships><Relationship Id="im" '
                           'Target="../media/image.png"/></Relationships>')
            z.writestr('ppt/media/image.png', self.png)

    def reply(self, data):
        if data['model'] == 'IMAGE':
            return {'data': [{'b64_json': base64.b64encode(self.png).decode()}]}
        if data['model'] == 'VISION':
            obj = {'description': '设备直接相连。', 'diagram': self.spec}
        elif 'id' not in json.loads(data['messages'][1]['content']):
            obj = {'sections': [{'title': '连接', 'goal': '理解连接', 'points': ['连接'], 'pages': [2]}]}
        else:
            obj = {'id': 1, 'blocks': [dict(type='paragraph', text='讲解连接', pages=[2], points=[1]),
                                       dict(type='exercise', text='如何连接', pages=[2], answer='直接连接')]}
        return {'choices': [{'message': {'content': json.dumps(obj)}}]}

    def invoke(self, *args, status=0, stdin=b''):
        p = subprocess.run([EXE, *args], env=self.env, cwd=self.root, input=stdin, capture_output=True, timeout=120)
        log = (p.stdout + p.stderr).decode('utf-8', 'replace')
        self.assertEqual(p.returncode, status, log)
        self.assertNotIn('test-token-', log)
        self.assertFalse(list(self.root.glob('workflow-study-*')))
        return log

    def test_standalone(self):
        spec = self.root / '示例.json'
        spec.write_text(json.dumps(SPEC), encoding='utf-8')
        self.invoke('diagram', spec, 'out.svg')
        self.assertIn('<path', (self.root / 'out.svg').read_text(encoding='utf-8'))
        self.invoke('diagram', spec, 'out.pdf')
        self.assertFalse(self.calls)
        self.invoke('image', '课堂示意图', 'image.png')
        self.invoke('image', '禁止覆盖', 'image.png', status=1)
        self.assertEqual(len(self.calls), 1)
        path, auth, data = self.calls[0]
        self.assertEqual((path, auth, data['prompt']), ('/IMAGE', 'Bearer test-token-IMAGE', '课堂示意图'))
        with Image.open(self.root / 'image.png') as result:
            self.assertEqual(result.size, (120, 64))
        self.response = lambda data: {'data': [{'url': 'https://example.invalid/ignored'}]}
        self.invoke('image', '失败', 'no.png', status=2)
        self.assertFalse((self.root / 'no.png').exists())

    def test_offline_and_redraw(self):
        if not self.engines:
            self.skipTest('requires a PDF engine')
        self.invoke('slides', self.src, 'bad.pdf', '--redraw', status=1)
        for engine in self.engines:
            self.env['STUDY_PDF_ENGINE'] = engine
            self.calls.clear()
            out = self.root / (engine + '.pdf')
            self.invoke('slides', self.src, out, '--images', '--sections')
            self.assertFalse(self.calls)
            with pymupdf.open(out) as pdf:
                self.assertTrue(any(p.get_images() for p in pdf))
            out = self.root / ('redraw-' + engine + '.pdf')
            self.assertIn('矢量重绘 1', self.invoke('slides', self.src, out, '--vision', '--redraw'))
            with pymupdf.open(out) as pdf:
                text = ''.join(''.join(p.get_text() for p in pdf).split())
                self.assertIn('设备直接相连', text)
                self.assertIn('识别后重绘', text)
            self.assertEqual(len(self.calls), 1)
            path, auth, data = self.calls[0]
            self.assertEqual((path, auth), ('/VISION', 'Bearer test-token-VISION'))
            self.assertNotIn(self.src.name, str(data))
            url = data['messages'][1]['content'][1]['image_url']['url']
            with Image.open(io.BytesIO(base64.b64decode(url.split(',')[1]))) as image:
                self.assertEqual(image.getcolors(), [(60 * 64, (255, 255, 255))])

    def test_fallback_and_invalid_response(self):
        if not self.engines:
            self.skipTest('requires a PDF engine')
        self.env['STUDY_PDF_ENGINE'] = self.engines[0]
        self.spec = dict(SPEC, edges=[{'from': 'a', 'to': 'unknown'}])
        self.assertIn('矢量重绘 0', self.invoke('slides', self.src, 'fallback.pdf', '--vision', '--redraw'))
        with pymupdf.open(self.root / 'fallback.pdf') as pdf:
            self.assertTrue(any(p.get_images() for p in pdf))
        self.make_ppt([(1, PIC), (1, PIC)])
        self.calls.clear()
        self.response = lambda data: {'choices': [{'message': {'content': 'private-body'}}]}
        log = self.invoke('slides', self.src, 'failed.pdf', '--vision', status=2)
        self.assertNotIn('private-body', log)
        self.assertIn('Slide 1', log)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse((self.root / 'failed.pdf').exists())

    def test_image_only_and_offline_pdf_boundary(self):
        if not self.engines:
            self.skipTest('requires a PDF engine')
        self.env['STUDY_PDF_ENGINE'] = self.engines[0]
        self.make_ppt([(1, PIC)])
        self.invoke('slides', self.src, 'plain.pdf', status=2)
        self.invoke('slides', self.src, 'pictures.pdf', '--images')
        with pymupdf.open(self.root / 'pictures.pdf') as pdf:
            self.assertTrue(any(p.get_images() for p in pdf))
        self.env['STUDY_SLIDES_PDF'] = str(self.root / 'pictures.pdf')
        self.invoke('slides', self.src, 'no.pdf', '--vision', status=2)
        self.assertFalse(self.calls)
        self.assertFalse((self.root / 'no.pdf').exists())

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture')
    def test_interactive_optional_nodes(self):
        if not self.engines:
            self.skipTest('requires a PDF engine')
        self.env['LOCALAPPDATA' if os.name == 'nt' else 'XDG_CACHE_HOME'] = str(self.root)
        self.env['STUDY_PDF_ENGINE'] = self.engines[0]
        self.invoke(self.src, '--redraw', status=1)
        image_url = self.env.pop('STUDY_IMAGE_URL')
        self.assertIn('STUDY_IMAGE_URL', self.invoke(self.src, '--vision', '--illustrate', status=1))
        self.env['STUDY_IMAGE_URL'] = image_url
        self.assertFalse(self.calls)
        log = self.invoke(self.src, stdin=b'local-session\n')
        self.assertEqual([c[0] for c in self.calls], ['/LLM', '/LLM'])
        self.assertIn('可用插图 1', log)
        with pymupdf.open(self.root / '测试课件-复习资料.pdf') as pdf:
            self.assertTrue(any(p.get_images() for p in pdf))
        self.calls.clear()
        log = self.invoke(self.src, '--vision', '--redraw', '--illustrate', stdin=b'local-session\n')
        self.assertNotIn('local-session', log)
        for node in ['vision', 'redraw', 'generate', 'coverage', 'material']:
            self.assertIn(node + '  OK', log)
        self.assertEqual([(c[0], c[1]) for c in self.calls], [('/VISION', 'Bearer test-token-VISION'),
                         ('/LLM', 'Bearer local-session'), ('/LLM', 'Bearer local-session'),
                         ('/IMAGE', 'Bearer test-token-IMAGE')])
        self.assertIn('设备直接相连', self.calls[2][2]['messages'][1]['content'])
        self.assertNotIn('交换机连接服务器', self.calls[-1][2]['prompt'])
        with pymupdf.open(self.root / '测试课件-复习资料 (2).pdf') as pdf:
            text = ''.join(''.join(p.get_text() for p in pdf).split())
            for part in ('导读插画', '识别后重绘', '讲解连接', '直接连接'):
                self.assertIn(part, text)

    @unittest.skipUnless(os.getenv('STUDY_TEST_LECTURE'), 'requires lecture')
    def test_lecture_includes_descriptions(self):
        if not self.engines:
            self.skipTest('requires a PDF engine')
        self.env['STUDY_PDF_ENGINE'] = self.engines[0]
        self.invoke('slides', self.src, 'lecture.pdf', '--vision', '--lecture')
        self.assertEqual([c[0] for c in self.calls], ['/VISION', '/LLM', '/LLM'])
        self.assertIn('设备直接相连', self.calls[-1][2]['messages'][1]['content'])
        with pymupdf.open(self.root / 'lecture.pdf') as pdf:
            self.assertTrue(any(p.get_images() for p in pdf))


if __name__ == '__main__':
    unittest.main()
