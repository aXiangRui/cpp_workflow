"""仅使用本地合成课件和图片，不依赖网络。"""

import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'examples/study'))
import slide_images as backend

try:
    from PIL import Image
except ImportError:
    Image = None

NS = ' '.join(f'xmlns:{key}="{val[1:-1]}"' for key, val in
              [('p', backend.P), ('a', backend.A), ('r', backend.R), ('mc', backend.MC)])
PIC = ('<p:pic><p:nvPicPr><p:cNvPr hidden="0"/></p:nvPicPr><p:blipFill>'
       '<a:blip r:embed="p"/><a:srcRect l="50000"/></p:blipFill></p:pic>')
LINE = '<p:cxnSp/>'


@unittest.skipUnless(Image, 'requires Pillow')
class Images(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / '示例.pptx'
        self.pdf = self.root / '课件.pdf'
        env = patch.dict(os.environ, STUDY_SLIDES_PDF='', STUDY_SOFFICE='')
        env.start()
        self.addCleanup(env.stop)

    def deck(self, pages, external=False, separate_media=False):
        ids, links = [], []
        with ZipFile(self.source, 'w') as z:
            image = Image.new('RGB', (100, 80), 'blue')
            image.paste('red', (0, 0, 50, 80))
            buf = io.BytesIO()
            image.save(buf, 'PNG')
            z.writestr('ppt/media/test.png', buf.getvalue())
            target = ('Target="https://example.invalid/a" TargetMode="External"' if external
                      else 'Target="../media/test.png"')
            for i, (show, content) in enumerate(pages, 1):
                if separate_media:
                    z.writestr(f'ppt/media/copy{i}.png', buf.getvalue())
                    target = f'Target="../media/copy{i}.png"'
                part = f'slide{len(pages) + 1 - i}.xml'
                ids.append(f'<p:sldId r:id="r{i}"/>')
                links.append(f'<Relationship Id="r{i}" Target="slides/{part}"/>')
                z.writestr('ppt/slides/' + part, f'<p:sld {NS} show="{show}"><p:cSld><p:spTree>{content}'
                           '</p:spTree></p:cSld></p:sld>')
                z.writestr('ppt/slides/_rels/' + part + '.rels',
                           f'<Relationships><Relationship Id="p" {target}/></Relationships>')
            z.writestr('ppt/presentation.xml', f'<p:presentation {NS}><p:sldIdLst>{"".join(ids)}'
                       '</p:sldIdLst><p:sldSz cx="1000" cy="800"/></p:presentation>')
            z.writestr('ppt/_rels/presentation.xml.rels', f'<Relationships>{"".join(links)}</Relationships>')
        return backend.extract(self.root, self.source, list(range(1, len(pages) + 1)))

    def test_order_hidden_and_crop(self):
        hidden = PIC.replace('hidden="0"', 'hidden="1"')
        group = '<p:grpSp><p:nvGrpSpPr><p:cNvPr hidden="true"/></p:nvGrpSpPr>' + PIC + '</p:grpSp>'
        text = '<p:sp><p:spPr><a:prstGeom prst="rect"/></p:spPr><p:txBody><a:t>text</a:t></p:txBody></p:sp>'
        assets = self.deck([(0, PIC), (1, hidden), (1, PIC), (1, group), (1, text)])
        self.assertEqual([x['page'] for x in assets], [3])
        self.assertEqual(assets[0]['file'], 'src-3.png')
        with Image.open(self.root / assets[0]['file']) as image:
            self.assertEqual(image.size, (50, 80))
            self.assertEqual(image.getcolors(), [(4000, (0, 0, 255))])
        self.assertEqual(backend.extract(self.root, self.source, [1, 2]), [])

    def test_complex_and_fallback(self):
        assets = self.deck([(1, '<p:grpSp>' + PIC + LINE + '</p:grpSp>'),
                            (1, '<mc:AlternateContent/>'), (1, LINE)])
        with patch.object(backend.shutil, 'which', return_value=None):
            out = backend.render(self.root, self.source, assets)
        self.assertEqual([a['kind'] for a in out], ['image', 'missing', 'missing'])
        self.assertTrue(all(a['review'] and a['reason'] for a in out))

    @staticmethod
    def positioned(x, y, w, h, rot=0):
        geometry = (f'<p:spPr><a:xfrm rot="{rot}"><a:off x="{x}" y="{y}"/>'
                    f'<a:ext cx="{w}" cy="{h}"/></a:xfrm></p:spPr>')
        return PIC.replace('</p:pic>', geometry + '</p:pic>')

    def test_full_turn_and_duplicated_media(self):
        logo = self.positioned(49, 60, 47, 67, 21600000)
        rule = self.positioned(95, 134, 653, 2, -21600000)
        body = self.positioned(49, 240, 700, 360)
        rotated = self.positioned(49, 60, 47, 67, 5400000)
        middle = self.positioned(95, 400, 653, 2)
        pages = [(1, logo + rule)] * 3 + [(1, logo + rule + body), (1, rotated), (1, middle)]
        assets = self.deck(pages, separate_media=True)
        self.assertEqual([(a['page'], a['render']) for a in assets], [(4, False), (5, False), (6, False)])

    def test_bullets_do_not_preempt_diagrams(self):
        first = self.positioned(110, 300, 21, 46)
        second = self.positioned(110, 400, 21, 46)
        art = self.positioned(260, 100, 500, 350).replace('50000', '0')
        assets = self.deck([(1, first + second), (1, first + second + art), (1, first)])
        self.assertEqual([(a['kind'], a['render']) for a in assets],
                         [('missing', True), ('image', True), ('image', False)])
        with Image.open(self.root / assets[1]['file']) as image:
            self.assertEqual(image.size, (100, 80))

    def test_repeated_page_decorations(self):
        positioned = self.positioned
        banner = positioned(0, 0, 1000, 125)
        logo = positioned(900, 720, 100, 80)
        body = positioned(100, 200, 800, 400)
        art = banner + logo
        assets = self.deck([(1, art), (1, art), (1, art + body), (1, art + LINE),
                            (1, body), (1, body), (1, positioned(0, 100, 1000, 125)),
                            (1, banner.replace('50000', '10000'))])
        self.assertEqual([(a['page'], a['kind']) for a in assets],
                         [(3, 'image'), (4, 'missing'), (5, 'image'), (6, 'image'), (8, 'image')])
        self.assertFalse(assets[0]['render'])
        self.assertTrue(assets[1]['render'])
        self.assertEqual(len(self.deck([(1, banner * 3), (1, banner), (0, banner)])), 2)
        self.deck([(1, banner)] * 4)
        self.assertEqual(len(backend.extract(self.root, self.source, [1, 2])), 2)
        empty = banner.replace('<a:srcRect l="50000"/>', '<a:srcRect/>')
        self.assertEqual(self.deck([(1, empty)] * 2 + [(1, empty.replace('<a:srcRect/>', ''))]), [])

    def test_footer_and_missing_pillow(self):
        frame = '<p:spPr><a:xfrm><a:off x="0" y="720"/><a:ext cx="1000" cy="80"/></a:xfrm></p:spPr>'
        footer = PIC.replace('</p:pic>', frame + '</p:pic>')
        pages = [(1, footer), (1, footer + LINE), (1, footer + PIC)]
        assets = self.deck(pages)
        with patch.object(backend.shutil, 'which', return_value=None):
            out = backend.render(self.root, self.source, assets)
        self.assertEqual([(a['page'], a['file']) for a in out], [(2, ''), (3, 'src-3.png')])
        with patch.dict(sys.modules, {'PIL': None}):
            assets = backend.extract(self.root, self.source, [1, 2, 3])
        self.assertEqual([a['page'] for a in assets], [2, 3])
        self.assertTrue(all(a['kind'] == 'missing' and a['review'] and not a['file'] for a in assets))

    def test_external_link_not_opened(self):
        assets = self.deck([(1, PIC)], external=True)
        with patch.dict(os.environ, STUDY_SOFFICE='dummy'), patch.object(backend, '_run') as run:
            result = backend.render(self.root, self.source, assets)
            run.assert_not_called()
        self.assertEqual(result[0]['kind'], 'missing')
        self.assertEqual(result[0]['file'], '')

    def test_pdf_mapping(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest('requires PyMuPDF for synthetic PDFs')
        assets = self.deck([(0, LINE), (1, LINE), (1, LINE + PIC.replace('hidden="0"', 'hidden="1"'))])
        def save(colors):
            with pymupdf.open() as pdf:
                for color in colors:
                    page = pdf.new_page(width=64, height=48)
                    page.draw_rect(page.rect, color=color, fill=color)
                pdf.save(str(self.pdf))
        save([(1, 0, 0), (0, 0, 1), (0, 1, 0)])
        with patch.dict(os.environ, STUDY_SLIDES_PDF=str(self.pdf)):
            out = backend.render(self.root, self.source, assets)
            self.assertEqual([x['kind'] for x in out], ['slide', 'missing'])
            with Image.open(self.root / out[0]['file']) as img:
                self.assertEqual(img.getpixel((300, 300)), (0, 0, 255))
            save([(0, 1, 0), (0, 0, 1)])
            self.assertIn('mismatch', backend.render(self.root, self.source, assets)[0]['reason'])
        with patch.dict(os.environ, STUDY_SOFFICE='dummy'), patch.object(backend, '_convert', return_value=self.pdf):
            out = backend.render(self.root, self.source, assets)
            with Image.open(self.root / out[0]['file']) as img:
                self.assertEqual(img.getpixel((300, 300)), (0, 255, 0))


if __name__ == '__main__':
    unittest.main()
