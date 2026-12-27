"""离线验证五类教材矢量图、输入边界与失败清理。"""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'examples/study'))
import diagram

try:
    import pymupdf
except ImportError:
    pymupdf = None


def sample(kind):
    return dict(type=kind, title='网络结构与请求', nodes=[
        dict(id='a', label='客户端', role='primary'),
        dict(id='b', label='服务器', role='focus'),
        dict(id='c', label='代理', role='error')],
        edges=[] if kind == 'packet' else [
            {'from': 'a', 'to': 'b', 'label': '请求'},
            {'from': 'a', 'to': 'c', 'label': '转发'}])


class Diagrams(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    @unittest.skipUnless(pymupdf, 'requires PyMuPDF')
    def test_vector_output(self):
        for kind in ('hierarchy', 'topology', 'packet', 'sequence', 'flowchart'):
            with self.subTest(kind=kind):
                filename = diagram.render(self.folder, kind, sample(kind))
                self.assertEqual(filename, kind + '.pdf')
                with pymupdf.open(self.folder / filename) as doc:
                    self.assertEqual(len(doc), 1)
                    page = doc[0]
                    text = page.get_text()
                    for word in ['网络结构与请求', '客户端', '服务器', '代理']:
                        self.assertIn(word, text)
                    self.assertFalse(page.get_images())
                    self.assertTrue(page.get_drawings())
                    for span in page.get_text('words'):
                        self.assertTrue(page.rect.contains(pymupdf.Rect(span[:4])))
                root = ElementTree.parse(self.folder / (kind + '.svg'))
                self.assertTrue(root.findall('.//{*}path'))
                self.assertFalse(root.findall('.//{*}image'))

    @unittest.skipUnless(pymupdf, 'requires PyMuPDF')
    def test_sequence_direction_and_literal_text(self):
        spec = sample('sequence')
        spec['nodes'].pop()
        spec['nodes'][0]['label'] = '<script> & {x}'
        spec['edges'][1] = {'from': 'b', 'to': 'a', 'label': '响应'}
        name = diagram.render(self.folder, 'seq', spec)
        with pymupdf.open(self.folder / name) as doc:
            self.assertIn('<script> & {x}', doc[0].get_text())
            arrows = [p['items'][0] for p in doc[0].get_drawings() if p['fill'] and p['rect'].width < 8]
            self.assertEqual(len(arrows), 2)
            self.assertGreater(arrows[0][1].x, arrows[0][2].x)
            self.assertLess(arrows[1][1].x, arrows[1][2].x)
        self.assertFalse(ElementTree.parse(self.folder / 'seq.svg').findall('.//{*}script'))

    def test_bad_inputs_do_not_publish(self):
        spec = sample('hierarchy')
        for change in [dict(type='shell'), dict(nodes=[]), dict(title='\n'), dict(edges=[]),
                       dict(nodes=spec['nodes'] * 2), dict(edges=spec['edges'] * 2),
                       dict(edges=[{'from': 'a', 'to': 'unknown'}]),
                       dict(edges=[{'from': 'a', 'to': 'a'}]),
                       dict(edges=[{'from': 'a', 'to': 'b', 'directed': 'false'}]),
                       dict(edges=[{'from': 'a', 'to': 'b'}, {'from': 'b', 'to': 'c'}, {'from': 'c', 'to': 'a'}]),
                       dict(nodes=[dict(id='x', role='custom', label='测试')]), dict(nodes=[None]),
                       dict(type='packet'), dict(nodes=spec['nodes'] + [dict(id='d', label='孤立')])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                diagram.render(self.folder, 'bad', spec | change)
        with self.assertRaises(ValueError):
            diagram.render(self.folder, '../escape', spec)
        self.assertFalse(list(self.folder.iterdir()))

    @unittest.skipUnless(pymupdf, 'requires PyMuPDF')
    def test_layout_overflow_and_write_failure(self):
        spec = sample('packet')
        spec['nodes'][0]['label'] = '很长' * 18
        with self.assertRaises(ValueError):
            diagram.render(self.folder, 'too-wide', spec)
        existing = self.folder / 'old.pdf'
        existing.write_bytes(b'keep')
        with self.assertRaises(FileExistsError):
            diagram.render(self.folder, 'old', sample('packet'))
        self.assertEqual(existing.read_bytes(), b'keep')
        self.assertEqual(list(self.folder.iterdir()), [existing])


if __name__ == '__main__':
    unittest.main()
