"""只将静态副本交给本机转换器，绝不执行嵌入的应用程序。"""
import math
import os
from pathlib import Path
import shutil
import unicodedata
from urllib.parse import unquote
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED


KIT = Path(__file__).resolve().parents[2] / '.deps/renector-renderer/node_modules/@deepseek-ai/libreoffice-kit/lib/cli.js'
P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def converter():
    exe = os.getenv('STUDY_SOFFICE') or shutil.which('soffice')
    if exe:
        return [exe]
    node = shutil.which('node') if KIT.is_file() else None
    return [node, str(KIT), 'convert'] if node else []


def _fit_labels(root):
    # 字体替换后，允许自动扩大形状的旧版文本框可能压住下方图示。
    # 只在静态副本中等比缩小有明确字号、尺寸和换行规则的溢出文本，保留所有文字。
    if root.tag != P + 'sld' or root.find('.//' + P + 'grpSp') is None:
        return False
    changed = False
    for shape in root.findall(f'{P}cSld/{P}spTree/{P}sp'):
        body = shape.find(P + 'txBody')
        box = shape.find(f'{P}spPr/{A}xfrm/{A}ext')
        if body is None or box is None:
            continue
        props = body.find(A + 'bodyPr')
        if (props is None or props.find(A + 'spAutoFit') is None
                or props.get('vert', 'horz') != 'horz'):
            continue
        runs = list(body.iter(A + 'r'))
        sizes = [r.find(A + 'rPr') for r in runs]
        if not sizes or any(s is None or not s.get('sz', '').isdigit() for s in sizes):
            continue
        size = int(sizes[0].get('sz'))
        if any(int(s.get('sz')) != size for s in sizes) or not 1000 <= size <= 2400:
            continue
        width = (int(box.get('cx', '0')) - int(props.get('lIns','91440')) - int(props.get('rIns','91440'))) / 12700
        height = (int(box.get('cy', '0')) - int(props.get('tIns','45720')) - int(props.get('bIns','45720'))) / 12700
        if width <= 0 or height <= 0:
            continue
        lines = []
        for para in body.findall(A + 'p'):
            lines.append('')
            for part in para:
                if part.tag == A + 'br':
                    lines.append('')
                elif part.tag == A + 'r':
                    lines[-1] += part.findtext(A + 't', '')
        units = [sum(1 if unicodedata.east_asian_width(c) in 'WF' else .57 for c in line) for line in lines]
        def fits(pt):
            # 某些转换器仍会对 wrap=none 的气泡标签强制换行。
            if props.get('wrap') == 'none' and any(length * pt * 1.20 > width for length in units):
                return False
            rows = sum(max(1, math.ceil(length * pt * 1.09 / width)) for length in units)
            return rows * pt * 1.26 <= height
        if fits(size / 100):
            continue
        new_size = next((s for s in range(size - 50, int(size * .65), -50) if fits(s / 100)), None)
        if new_size:
            for s in sizes:
                s.set('sz', str(new_size))
            changed = True
    return changed


def _flatten(root):
    changed = False
    for parent in root.iter():
        for i, child in enumerate(parent):
            if child.tag != P + 'graphicFrame' or child.find('.//' + P + 'oleObj') is None:
                continue
            pic = child.find(f'.//{P}oleObj/{P}pic')
            blip = pic.find(f'{P}blipFill/{A}blip') if pic is not None else None
            if blip is None or not blip.get(R + 'embed') or blip.get(R + 'link'):
                raise ValueError('Missing static object preview')
            # 使用外层对象的放置框。旧版 Visio 的预览图可能使用对象内部坐标。
            frame = child.find(P + 'xfrm')
            shape = pic.find(P + 'spPr')
            if frame is not None and shape is not None:
                old = shape.find(A + 'xfrm')
                if old is not None:
                    shape.remove(old)
                frame.tag = A + 'xfrm'
                shape.insert(0, frame)
            parent[i] = pic
            changed = True
    if root.find('.//' + P + 'oleObj') is not None:
        raise ValueError('Unsupported embedded object')
    return changed


def static_copy(source, output, read_xml):
    # LibreOffice 读取内容类型和关系表时要求默认命名空间，不能使用自动生成的 ns0 前缀。
    for prefix, uri in [('p', P), ('a', A), ('r', R)]:
        ET.register_namespace(prefix, uri[1:-1])
    ET.register_namespace('mc', 'http://schemas.openxmlformats.org/markup-compatibility/2006')
    with ZipFile(source) as deck, ZipFile(output, 'x', ZIP_DEFLATED) as clean:
        for info in deck.infolist():
            if info.is_dir():
                continue
            name = info.filename
            lower = name.lower()
            if name.startswith('/') or any(c in name for c in ':\\') or '..' in name.split('/'):
                raise ValueError('Invalid archive path')
            if lower.startswith('ppt/embeddings/') or lower.endswith(('.vml', '.vml.rels')):
                continue
            if lower.endswith(('.bin', '.svg', '.svgz', '.vml')) or '/activex/' in lower:
                raise ValueError('Unsupported active content')
            changed = False
            if lower.endswith('.rels'):
                root = read_xml(deck, name)
                for rel in list(root):
                    target = unquote(rel.get('Target', '')).strip()
                    if (rel.get('TargetMode', 'Internal') != 'Internal' or target.startswith('//')
                            or ':' in target or '\\' in target):
                        raise ValueError('Unsupported external relationship')
                    if rel.get('Type', '').rsplit('/', 1)[-1] in ('oleObject', 'vmlDrawing', 'package'):
                        root.remove(rel)
                        changed = True
            elif lower == '[content_types].xml':
                root = read_xml(deck, name)
                for item in list(root):
                    content = item.get('ContentType', '').lower()
                    if 'macroenabled' in content or 'vbaproject' in content:
                        raise ValueError('Unsupported macro content')
                    if 'oleobject' in content or 'vmldrawing' in content:
                        root.remove(item)
                        changed = True
            elif lower.startswith('ppt/') and lower.endswith('.xml'):
                root = read_xml(deck, name)
                changed = _flatten(root)
                changed = _fit_labels(root) or changed
            if changed and (lower.endswith('.rels') or lower == '[content_types].xml') and root.tag.startswith('{'):
                ET.register_namespace('', root.tag[1:].split('}')[0])
            clean.writestr(name, ET.tostring(root, encoding='utf-8', xml_declaration=True) if changed else deck.read(info))


def convert(source, work, run, read_xml):
    cmd = converter()
    if not cmd:
        raise RuntimeError('No local converter')
    work = work.resolve()
    pptx, pdf = work / 'deck.pptx', work / 'deck.pdf'
    static_copy(source, pptx, read_xml)
    if len(cmd) > 1:
        run([*cmd, '--input', str(pptx), '--output', str(pdf)], work, 130)
    else:
        profile = (work / 'profile').as_uri()
        run([*cmd, '-env:UserInstallation=' + profile, '--headless', '--norestore', '--nodefault',
             '--convert-to', 'pdf:impress_pdf_Export', '--outdir', str(work), str(pptx)], work, 120)
    return pdf
