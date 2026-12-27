"""只使用本地合成课件及内存栅格，不运行外部转换器。"""

from contextlib import ExitStack
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_slide_images as fixtures
import slide_images as backend


def transform(x, y, w, h, tag='a:xfrm'):
    return f'<{tag}><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></{tag}>'


def label(x, y, w, h, text):
    return (f'<p:sp><p:spPr>{transform(x, y, w, h)}</p:spPr>'
            f'<p:txBody><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>')


def computer(x):
    return (f'<p:grpSp><p:grpSpPr>{transform(x, 300, 90, 90)}</p:grpSpPr>'
            f'{fixtures.Images.positioned(0, 0, 80, 80)}</p:grpSp>')


FRAME = f'<p:graphicFrame>{transform(100, 220, 800, 500, "p:xfrm")}</p:graphicFrame>'
WIRE = f'<p:cxnSp><p:spPr>{transform(140, 340, 720, 0)}</p:spPr></p:cxnSp>'
NETWORK = (label(0, 20, 980, 90, '协议说明') + label(50, 120, 900, 100, '正文' * 40) +
           computer(100) + computer(800) + WIRE + label(100, 250, 300, 45, '10.1.0.5') +
           label(220, 650, 320, 90, 'MAC = 0800.0020.2C0A'))


@unittest.skipUnless(fixtures.Image, 'requires Pillow')
class SlideCrops(unittest.TestCase):
    def setUp(self):
        case = fixtures.Images()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.root, self.source, self.deck = case.root, case.source, case.deck
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(backend.slide_render, 'converter', return_value=[]))
        self.run_command = stack.enter_context(patch.object(backend, '_run', side_effect=AssertionError))
        self.progress = stack.enter_context(patch.object(backend, 'progress'))

    def render(self, assets, frames):
        def raster(n):
            if frames[n - 1] is None:
                raise RuntimeError('page unavailable')
            return frames[n - 1]

        with patch.dict(os.environ, STUDY_SLIDES_PDF=str(self.root / 'test.pdf')), \
                patch.object(backend, '_pdf_reader', return_value=(len(frames), raster, lambda: None)):
            return backend.render(self.root, self.source, assets)

    def test_grouped_hosts_wire_and_address_labels(self):
        assets = self.deck([(1, NETWORK)])
        self.assertFalse(assets[0]['file'])
        page = fixtures.Image.new('RGB', (1000, 800), 'white')
        page.paste('red', (100, 40, 900, 70))
        points = [(100, 300), (889, 389), (500, 340), (100, 250), (539, 739)]
        for point in points:
            page.putpixel(point, (0, 0, 255))
        item, = self.render(assets, [page])
        self.assertEqual(item['kind'], 'slide')
        self.assertFalse(item['render'] or item['review'])
        x, y, right, bottom = item['crop']
        self.assertTrue(220 < y < 250 and 739 < bottom <= 800)
        with fixtures.Image.open(self.root / item['file']) as image:
            self.assertEqual(image.size, (right - x, bottom - y))
            for u, v in points:
                self.assertEqual(image.getpixel((u - x, v - y)), (0, 0, 255))
            self.assertNotIn((255, 0, 0), [color for _, color in image.getcolors()])
        self.assertEqual(self.progress.call_args_list, [call('crop'), call('dedupe')])

    def test_only_identical_final_pixels_are_merged(self):
        assets = self.deck([(1, NETWORK)] * 4)
        page = fixtures.Image.new('RGB', (1000, 800), 'white')
        page.paste('navy', (140, 340, 860, 342))
        arrow, text = page.copy(), page.copy()
        arrow.putpixel((859, 339), (0, 0, 128))
        text.putpixel((500, 730), (1, 2, 3))
        done = self.render(assets, [page, arrow, text, page])
        self.assertEqual([a['file'] for a in done], ['src-1.png', 'src-2.png', 'src-3.png', ''])
        self.assertEqual(done[-1]['duplicate_of'], 1)
        self.assertFalse(done[-1]['review'] or done[-1]['render'])
        self.assertTrue(all('duplicate_of' not in item and not item['file'] for item in assets))

    def test_duplicate_single_pictures_and_annotated_fallback(self):
        picture = fixtures.Images.positioned(100, 250, 750, 450)
        assets = self.deck([(1, picture), (1, picture), (1, picture + label(240, 350, 120, 50, 'A')),
                            (1, picture + label(240, 350, 120, 50, 'B'))])
        done = backend.render(self.root, self.source, assets)
        self.assertEqual(done[1]['duplicate_of'], 1)
        self.assertEqual(done[1]['file'], '')
        self.assertTrue(all(a['file'] and a['review'] and a['render'] and 'duplicate_of' not in a for a in done[2:]))
        self.progress.assert_called_once_with('dedupe')

    def test_missing_or_unsafe_geometry_keeps_whole_page(self):
        assets = self.deck([(1, fixtures.LINE), (1, FRAME.replace('<p:xfrm>', '<p:xfrm rot="60000">')),
                            (1, FRAME), (1, FRAME), (1, FRAME)])
        page = fixtures.Image.new('RGB', (1000, 800), 'white')
        overflow = page.copy()
        overflow.paste('black', (100, 150, 400, 240))
        done = self.render(assets, [page, page, page.resize((1200, 700)), overflow, page])
        self.assertTrue(all('crop' not in a and a['kind'] == 'slide' for a in done[:4]))
        x, y, right, bottom = done[-1]['crop']
        self.assertTrue(x < 100 and y < 220 and right > 900 and bottom > 720)

    def test_unavailable_composite_does_not_publish_isolated_icons(self):
        assets = self.deck([(1, NETWORK), (1, computer(430) + WIRE), (1, FRAME)])
        page = fixtures.Image.new('RGB', (1000, 800), 'white')
        done = self.render(assets, [None, None, page])
        for item in done[:2]:
            self.assertEqual((item['file'], item['kind'], item['review'], item['render']), ('', 'missing', True, True))
            self.assertNotIn('duplicate_of', item)
        self.assertEqual(done[2]['file'], 'src-3.png')
        self.assertEqual([p.name for p in self.root.glob('src-*.png')], ['src-3.png'])

    def test_header_overflow_can_only_consume_padding(self):
        assets = self.deck([(1, FRAME), (1, FRAME)])
        page = fixtures.Image.new('RGB', (1000, 800), 'white')
        page.paste('red', (100, 190, 400, 205))
        page.paste('blue', (100, 220, 900, 720))
        page.paste('black', (250, 705, 300, 775))
        with patch.object(backend, 'MAX_TOTAL', 1):
            failed = self.render(assets, [page, page])
            self.assertTrue(all(not a['file'] and a['review'] and 'crop' not in a for a in failed))
            self.assertFalse(list(self.root.glob('src-*.png')))
        done = self.render(assets, [page, page])
        _, top, _, bottom = done[0]['crop']
        self.assertTrue(205 < top < 220)
        self.assertEqual(bottom, 800)
        self.assertEqual(done[1]['duplicate_of'], 1)

    def test_hidden_objects_and_page_count_still_block_rendering(self):
        hidden = fixtures.PIC.replace('hidden="0"', 'hidden="1"')
        assets = self.deck([(0, NETWORK), (1, NETWORK + hidden), (1, FRAME)])
        page = fixtures.Image.new('RGB', (1000, 800), 'white')
        mismatch = self.render(assets, [page, page])
        self.assertTrue(all('mismatch' in item['reason'] and not item['file'] for item in mismatch))
        self.progress.assert_called_once_with('dedupe')
        done = self.render(assets, [page, page, page])
        self.assertEqual([(a['page'], a['file']) for a in done], [(2, ''), (3, 'src-3.png')])
        self.run_command.assert_not_called()


if __name__ == '__main__':
    unittest.main()
