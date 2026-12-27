"""Exercise static-only conversion without invoking an Office application."""
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'examples/study'))
import slide_images as images
import slide_render as renderer


class StaticDeck(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.source, self.target = self.root / 'src.pptx', self.root / 'deck.pptx'

    def test_embedded_objects_are_replaced_by_static_previews(self):
        p, a, r = [ns[1:-1] for ns in (images.P, images.A, images.R)]
        slide = f'''<p:sld xmlns:p="{p}" xmlns:a="{a}" xmlns:r="{r}"><p:cSld><p:spTree>
          <p:graphicFrame><p:xfrm><a:off x="42" y="100"/><a:ext cx="90" cy="110"/></p:xfrm>
          <p:oleObj r:id="rId1"><p:pic><p:blipFill><a:blip r:embed="rId2"/></p:blipFill>
          <p:spPr><a:xfrm/></p:spPr></p:pic></p:oleObj></p:graphicFrame>
          </p:spTree></p:cSld></p:sld>'''
        with ZipFile(self.source, 'w') as z:
            z.writestr('ppt/slides/slide1.xml', slide)
            z.writestr('ppt/embeddings/oleObject1.bin', b'object')
            z.writestr('ppt/slides/_rels/slide1.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="test/oleObject"/><Relationship Id="rId2" Type="test/image"/></Relationships>')
            z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="bin" ContentType="application/vnd.openxmlformats-officedocument.oleObject"/></Types>')
        before = self.source.read_bytes()
        renderer.static_copy(self.source, self.target, images._xml)
        self.assertEqual(before, self.source.read_bytes())
        with ZipFile(self.target) as deck:
            self.assertFalse(any('/embeddings/' in n for n in deck.namelist()))
            for n in deck.namelist():
                self.assertNotIn(b'oleObj', deck.read(n))
                self.assertNotIn(b'ns0:', deck.read(n))
            root = images._xml(deck, 'ppt/slides/slide1.xml')
            self.assertEqual(root.find('.//' + images.A + 'off').get('x'), '42')
            self.assertEqual(root.find('.//' + images.A + 'blip').get(images.R+'embed'), 'rId2')

    def test_unsafe_or_missing_previews_never_reach_converter(self):
        for name, data in [('ppt/vbaProject.bin', 'macro'), ('ppt/media/test.svg', '<svg/>'),
                           ('ppt/_rels/a.rels', '<Relationships><Relationship TargetMode="External" Target="other"/></Relationships>'),
                           ('ppt/slides/slide.xml', f'<p:sld xmlns:p="{images.P[1:-1]}"><p:graphicFrame><p:oleObj/></p:graphicFrame></p:sld>')]:
            with self.subTest(name=name), tempfile.TemporaryDirectory(dir=self.root) as out:
                with ZipFile(self.source, 'w') as z:
                    z.writestr(name, data)
                with self.assertRaises(ValueError):
                    renderer.static_copy(self.source, Path(out)/'deck.pptx', images._xml)

    def test_long_label_fit_keeps_original_text(self):
        p, a = [ns[1:-1] for ns in (images.P, images.A)]
        label = '我的 IP 地址'
        root = images.ET.fromstring(f'''<p:sld xmlns:p="{p}" xmlns:a="{a}"><p:cSld><p:spTree><p:grpSp/>
        <p:sp><p:spPr><a:xfrm><a:ext cx="1200000" cy="700000"/></a:xfrm></p:spPr>
        <p:txBody><a:bodyPr wrap="none"><a:spAutoFit/></a:bodyPr>
        <a:p><a:r><a:rPr sz="1800"/><a:t>{label}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>''')
        # 过窄时不强行缩成不可读的小字。扩大到可容纳的尺寸后，应保持原文并适度缩小。
        self.assertFalse(renderer._fit_labels(root))
        root.find('.//' + images.A + 'ext').set('cx', '1400000')
        self.assertTrue(renderer._fit_labels(root))
        self.assertEqual(root.find('.//' + images.A + 't').text, label)
        self.assertLess(int(root.find('.//' + images.A + 'rPr').get('sz')), 1800)


if __name__ == '__main__':
    unittest.main()
