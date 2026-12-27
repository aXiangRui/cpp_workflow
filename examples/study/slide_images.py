"""本地课件图像。只导出可见像素，原始压缩包和中间 PDF 不交给模型。"""

from collections import Counter
import hashlib
import io
import math
import os
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

import slide_render
from slide_progress import progress


P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
MC = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'
MIB = 1024 * 1024
MAX_SIDE = 1600
MAX_TOTAL = 128 * MIB
TRUE = ('1', 'true', 'on')


def _part(deck, name, limit=8 * MIB):
    info = deck.getinfo(name)
    if info.file_size > limit:
        raise ValueError('PowerPoint part exceeds image processing limit')
    return deck.read(info)


def _xml(deck, name):
    data = _part(deck, name)
    if b'<!DOCTYPE' in data.replace(b'\x00', b'').upper():
        raise ValueError('Unsupported PowerPoint XML declaration')
    return ET.fromstring(data)


def _relationships(deck, part):
    directory, name = posixpath.split(part)
    path = posixpath.join(directory, '_rels', name + '.rels')
    if path not in deck.NameToInfo:
        return {}
    result = {}
    for rel in _xml(deck, path):
        target = unquote(rel.get('Target', ''))
        if (rel.get('TargetMode', 'Internal') != 'Internal' or not target or target.startswith('//')
                or any(c in target for c in ':\\?#\0')):
            continue
        target = posixpath.normpath(posixpath.join(directory, target)).lstrip('/')
        if not target.startswith('../'):
            result[rel.get('Id')] = target
    return result


def _slides(deck):
    if (len(deck.infolist()) > 10000 or len(deck.infolist()) != len(deck.NameToInfo)
            or sum(f.file_size for f in deck.infolist()) > 512 * MIB):
        raise ValueError('PowerPoint archive exceeds image processing limit or contains duplicates')
    part = 'ppt/presentation.xml'
    presentation = _xml(deck, part)
    rels = _relationships(deck, part)
    ids = presentation.findall(f'{P}sldIdLst/{P}sldId')
    if not 1 <= len(ids) <= 1000:
        raise ValueError('Invalid slide count')
    size = presentation.find(P + 'sldSz')
    bounds = (int(size.get('cx')), int(size.get('cy'))) if size is not None else None
    for number, slide_id in enumerate(ids, 1):
        name = rels[slide_id.get(R + 'id')]
        if not name.startswith('ppt/slides/'):
            raise ValueError('Invalid slide relationship')
        root = _xml(deck, name)
        if root.get('show', '1').lower() not in ('0', 'false', 'off'):
            yield number, len(ids), name, root, bounds


def _hidden(shape):
    return any(n.get('hidden', '').lower() in TRUE for n in shape.findall(f'*/{P}cNvPr'))


def _placement(shape, bounds):
    if not bounds or min(bounds) <= 0:
        return None
    if shape.tag == P + 'graphicFrame':
        transform = shape.find(P + 'xfrm')
    elif shape.tag == P + 'grpSp':
        transform = shape.find(f'{P}grpSpPr/{A}xfrm')
    else:
        transform = shape.find(f'{P}spPr/{A}xfrm')
    if transform is None:
        return None
    off, ext = transform.find(A + 'off'), transform.find(A + 'ext')
    if off is None or ext is None:
        return None
    try:
        # Office 以 1/60000 度为单位，有些导出器把零旋转写成 360 度。
        if int(transform.get('rot', '0')) % 21600000:
            return None
        x, y = (int(off.get(k)) / limit for k, limit in zip('xy', bounds))
        w, h = (int(ext.get('c' + k)) / limit for k, limit in zip('xy', bounds))
    except (ValueError, TypeError, OverflowError):
        return None
    return x, y, w, h


def _decoration_key(deck, pic, rels, bounds, margin, cache):
    # 只对有页面绝对坐标的顶层图片判定。相同媒体在正文区放大使用时仍是插图。
    blip = pic.find(f'{P}blipFill/{A}blip')
    pos = _placement(pic, bounds)
    if blip is None or blip.get(R + 'link') or pos is None:
        return None
    name = rels.get(blip.get(R + 'embed'), '')
    if not name.startswith('ppt/media/'):
        return None
    x, y, w, h = pos
    if not 0 < h <= .22 or not 0 < w <= 1.05:
        return None
    edge = min(abs(y), abs(1 - y - h))
    if w >= .8 and abs(x) <= .06 and edge <= margin:
        role = 'banner'
    elif w >= .45 and h <= .012 and edge <= .20:
        role = 'separator'
    elif w <= .15 and h <= .15 and min(abs(x), abs(1 - x - w)) <= .06 and edge <= .09:
        role = 'logo'
    else:
        return None
    crop = pic.find(f'{P}blipFill/{A}srcRect')
    region = tuple(crop.get(side, '0') if crop is not None else '0' for side in 'ltrb')
    # 同一模板可能每页另存。仅对小角标容忍轻微重采样，正文不做相似去重。
    key = name, region, role
    if key not in cache:
        identity = name
        try:
            identity = hashlib.sha256(_part(deck, name, 24 * MIB)).digest()
            if role == 'logo':
                from PIL import Image
                try:
                    img = _picture(deck, rels, pic, bounds)
                except Image.DecompressionBombError:
                    img = None
                if img is not None:
                    pixels = img.convert('L').resize((8, 8)).tobytes()
                    mask = bytes(v >= 128 for v in pixels)
                    if 8 <= sum(mask) <= 56:
                        identity = (img.size, mask)
        except (ImportError, KeyError, OSError, TypeError, ValueError, OverflowError, BadZipFile):
            pass
        cache[key] = identity
    return cache[key], region, role


def _decorations(deck, allowed, cache):
    counts = Counter()
    visible = 0
    for number, _, part, root, bounds in _slides(deck):
        if number not in allowed:
            continue
        visible += 1
        pics = root.findall(f'{P}cSld/{P}spTree/{P}pic')
        if not pics:
            continue
        rels = _relationships(deck, part)
        # 同一页上的重复图标只计一次。仅边缘位置作为识别模板的证据。
        keys = {_decoration_key(deck, pic, rels, bounds, .05, cache) for pic in pics if not _hidden(pic)}
        counts.update(keys - {None})
    return {key for key, count in counts.items() if count >= max(3, math.ceil(visible / 10))}


def _visuals(tree):
    for shape in tree:
        if _hidden(shape):
            continue
        if shape.tag == P + 'grpSp':
            children = list(_visuals(shape))
            if children:
                yield None
                yield from children
        elif shape.tag == P + 'pic':
            yield shape
        elif shape.tag in (P + 'cxnSp', MC + 'AlternateContent', P + 'contentPart'):
            # 不把备用图和主图同时导出，交由整页渲染器选择。
            yield None
        elif shape.tag == P + 'graphicFrame' and shape.find(f'.//{A}tbl') is None:
            yield None
            # 老版 Visio/OLE 对象常附带一张可显示的预览图。绝不打开对象本身。
            for pic in shape.findall(f'.//{MC}Fallback/{P}oleObj/{P}pic'):
                if not _hidden(pic):
                    yield pic
        elif shape.tag == P + 'sp':
            geom = shape.find(f'{P}spPr/{A}prstGeom')
            invisible = (shape.find(f'{P}spPr/{A}noFill') is not None and
                         shape.find(f'{P}spPr/{A}ln/{A}noFill') is not None)
            if (shape.find(f'{P}spPr/{A}custGeom') is not None or shape.find(f'{P}spPr/{A}blipFill') is not None or
                    geom is not None and not invisible and (geom.get('prst') != 'rect' or shape.find(f'.//{A}t') is None)):
                yield None


def _figure_region(root, bounds):
    # 顶层组合框用页面坐标。组内的主机、连线等使用局部坐标，不能直接与页坐标合并。
    tree = root.find(f'{P}cSld/{P}spTree')
    if tree is None or not bounds or min(bounds) <= 0:
        return None
    drawings, labels = [], []
    for shape in tree:
        if shape.tag in (P + 'nvGrpSpPr', P + 'grpSpPr', P + 'extLst'):
            continue
        text = ''
        if shape.tag == P + 'sp':
            placeholder = shape.find(f'{P}nvSpPr/{P}nvPr/{P}ph')
            if placeholder is not None and placeholder.get('type') in ('title', 'ctrTitle', 'dt', 'ftr', 'sldNum'):
                continue
            text = ''.join(t.text or '' for t in shape.iter(A + 't')).strip()
            if not text and not list(_visuals((shape,))):
                continue
        box = _placement(shape, bounds)
        if not box:
            return None
        x, y, w, h = box
        if w < 0 or h < 0 or (w == 0 and h == 0) or min(x, y) < -.03 or max(x + w, y + h) > 1.03:
            return None
        if text:
            labels.append((x, y, w, h, len(text)))
        else:
            drawings.append((x, y, x + w, y + h))
    if not drawings:
        return None
    # 只省略在图形上方的宽标题和长正文，保留图中的短标注、图例及下方说明。
    top = min(rect[1] for rect in drawings)
    for x, y, w, h, length in labels:
        if w >= .55 and y + h <= top + .002 and (y + h <= .2 or length >= 50):
            continue
        drawings.append((x, y, x + w, y + h))
    left, top, right, bottom = zip(*drawings)
    region = min(left), min(top), max(right), max(bottom)
    if region[2] - region[0] < .2 or region[3] - region[1] < .12:
        return None
    return region


def _crop_box(image, region, bounds):
    if not region or not bounds:
        return None
    w, h = image.size
    if not math.isclose(w / h, bounds[0] / bounds[1], rel_tol=.015):
        return None
    # 文字、线宽、箭头可能伸出对象框。向外取整并留白，接近整页时不裁。
    left, top, right, bottom = region
    x0, y0 = max(0, math.floor((left - .025) * w)), max(0, math.floor((top - .025) * h))
    x1, y1 = min(w, math.ceil((right + .025) * w)), min(h, math.ceil((bottom + .025) * h))
    if min(x1 - x0, y1 - y0) < 32:
        return None

    def clear(strip):
        return all(lo > 145 for lo, _ in image.crop(strip).getextrema())

    # 转换器替换字体后，标题可能换行越过文本框。只在上留白内找空行，绝不缩进图形框。
    if y0 and not clear((x0, y0 - 1, x1, y0 + 2)):
        for y in range(y0 + 3, int(top * h) - 3):
            if clear((x0, y - 3, x1, y + 3)):
                y0 = y
                break
        else:
            return None
    # 其余边界如果落在笔画上就扩展至页边。
    if y1 < h and not clear((x0, y1 - 2, x1, y1 + 1)):
        y1 = h
    if x0 and not clear((x0 - 1, y0, x0 + 2, y1)):
        x0 = 0
    if x1 < w and not clear((x1 - 2, y0, x1 + 1, y1)):
        x1 = w
    if (x1 - x0) * (y1 - y0) > .9 * w * h:
        return None
    return [x0, y0, x1, y1]


def _picture(deck, rels, pic, bounds):
    from PIL import Image
    fill = pic.find(P + 'blipFill')
    if fill is None:
        return None
    blip = fill.find(A + 'blip')
    if blip is None or blip.get(R + 'link'):
        return None
    name = rels.get(blip.get(R + 'embed'), '')
    if not name.startswith('ppt/media/'):
        return None
    transform = pic.find(f'{P}spPr/{A}xfrm')
    if transform is not None and bounds:
        off, ext = transform.find(A + 'off'), transform.find(A + 'ext')
        if off is not None and ext is not None:
            for axis, limit in zip('xy', bounds):
                start, length = int(off.get(axis)), int(ext.get('c' + axis))
                if start < 0 or length <= 0 or start + length > limit:
                    return None
    geom = pic.find(f'{P}spPr/{A}prstGeom')
    if (geom is not None and geom.get('prst') != 'rect') or pic.find(f'.//{A}custGeom') is not None:
        return None
    with Image.open(io.BytesIO(_part(deck, name, 24 * MIB)), formats=('PNG', 'JPEG', 'GIF', 'BMP', 'TIFF', 'WMF')) as raw:
        if raw.width * raw.height > 24000000 or max(raw.size) > 32768:
            return None
        # 朝可见区域内取整，缩放必须在裁剪之后。负边距只会扩大画布。
        rect = fill.find(A + 'srcRect')
        def margin(side, length):
            value = rect.get(side, '0') if rect is not None else '0'
            units = float(value[:-1]) * 1000 if value.endswith('%') else int(value)
            return max(0, math.ceil(units * length / 100000))
        box = (margin('l', raw.width), margin('t', raw.height),
               raw.width - margin('r', raw.width), raw.height - margin('b', raw.height))
        if box[0] >= box[2] or box[1] >= box[3]:
            return None
        image = raw.crop(box).convert('RGBA')
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        if transform is not None:
            if transform.get('flipH', '').lower() in TRUE:
                image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            if transform.get('flipV', '').lower() in TRUE:
                image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            rotation = (int(transform.get('rot', '0')) % 21600000) / 60000
            if rotation:
                image = image.rotate(-rotation, expand=True, resample=Image.Resampling.BICUBIC)
                image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        # 丢弃文件附带的元数据及完全透明区域内的隐藏 RGB。
        clean = Image.new('RGB', image.size, 'white')
        clean.paste(image, mask=image.getchannel('A'))
        return clean


def _save(folder, number, image, remaining):
    path = folder / f'src-{number}.png'
    buf = io.BytesIO()
    image.save(buf, format='PNG')
    if buf.tell() > remaining:
        return ''
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
        tmp = Path(out.name)
        out.write(buf.getbuffer())
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path.name


def _annotated(tree, picture, bounds):
    # 单张底图也可能叠有独立文字标签，需要先还原标注再判重。
    box = _placement(picture, bounds)
    if not box:
        return False
    x, y, w, h = box
    for shape in tree.findall(P + 'sp'):
        if _hidden(shape) or not any((t.text or '').strip() for t in shape.iter(A + 't')):
            continue
        label = _placement(shape, bounds)
        if not label:
            continue
        u, v, width, height = label
        if (height <= .18 and u < x + w and u + width > x and
                v < y + h + .04 and v + height > y - .04):
            return True
    return False


def _fallback_picture(deck, rels, tree, shapes, bullets, bounds):
    # 多图或小图配连线通常只是一张组合图的零件。等整页渲染，失败时回查原页。
    pictures = [s for s in shapes if s is not None and s not in bullets]
    if len(pictures) != 1:
        return None
    pic = pictures[0]
    owner = next((s for s in tree if pic in s.iter(P + 'pic')), None)
    pos = _placement(owner, bounds) if owner is not None else None
    if len(shapes) > 1 and pos and pos[2] * pos[3] < .08:
        return None
    try:
        from PIL import Image
        try:
            image = _picture(deck, rels, pic, bounds)
        except Image.DecompressionBombError:
            return None
    except (ImportError, KeyError, ValueError, TypeError, OverflowError, OSError, BadZipFile):
        return None
    # 极小碎片（例如引号）仅保留整页渲染机会。
    if image is not None and max(image.size) <= 24 and pic in tree and pos and pos[2] * pos[3] < .0005:
        return None
    return image


def extract(folder: Path, source: Path, visible: list[int]) -> list[dict]:
    allowed = set(visible)
    assets, remaining = [], MAX_TOTAL
    if source.stat().st_size > MAX_TOTAL:
        raise ValueError('PowerPoint exceeds 128 MiB')
    with ZipFile(source) as deck:
        cache = {}
        decorations = _decorations(deck, allowed, cache)
        for number, _, part, root, bounds in _slides(deck):
            if number not in allowed:
                continue
            tree = root.find(f'{P}cSld/{P}spTree')
            if tree is None:
                continue
            rels = _relationships(deck, part)
            # 旧课件中少数标题条向下移位，已识别的同一素材允许位置偏移。
            markers = {}
            for pic in tree.findall(P + 'pic'):
                if _hidden(pic):
                    continue
                if _decoration_key(deck, pic, rels, bounds, .22, cache) in decorations:
                    tree.remove(pic)
                    continue
                pos = _placement(pic, bounds)
                if pos is not None:
                    x, y, w, h = pos
                    if 0 < w <= .032 and 0 < h <= .08 and 0 <= x <= .25:
                        markers.setdefault((round(x, 2), round(w, 2)), []).append((pic, y))
            # 同列的小项目符号可随整页显示，不能作为独立插图放大。
            bullets = {p for col in markers.values() if max(y for _, y in col) - min(y for _, y in col) >= .06
                       for p, _ in col}
            shapes = list(_visuals(tree))
            if not shapes:
                continue
            image = _fallback_picture(deck, rels, tree, shapes, bullets, bounds) if remaining > 0 else None
            file = _save(folder, number, image, remaining) if image is not None else ''
            if file:
                remaining -= (folder / file).stat().st_size
            complex_page = not file or len(shapes) != 1 or _annotated(tree, shapes[0], bounds)
            assets.append(dict(page=number, file=file, kind='image' if file else 'missing',
                               render=complex_page, review=complex_page))
    return assets


def _run(args, work, timeout=45):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('STUDY_', 'RENECTOR_'))}
    env.update(TMP=str(work), TEMP=str(work), TMPDIR=str(work))
    subprocess.run(args, cwd=work, env=env, check=True, timeout=timeout, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _convert(source, work):
    return slide_render.convert(source, work, _run, _xml)


def _pdf_reader(pdf, work):
    from PIL import Image
    if not pdf.is_file() or pdf.stat().st_size > 256 * MIB:
        raise RuntimeError('Invalid slide PDF')
    try:
        import pymupdf
    except ImportError:
        info, ppm = shutil.which('pdfinfo'), shutil.which('pdftoppm')
        if not info or not ppm:
            raise RuntimeError('No PDF renderer')
        with (work / 'info').open('wb') as output:
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith('STUDY_')}
            subprocess.run([info, str(pdf)], cwd=work, timeout=25, check=True, stdin=subprocess.DEVNULL,
                           stdout=output, stderr=subprocess.DEVNULL, env=dict(env, LC_ALL='C'))
        match = re.search(rb'^Pages:\s+(\d+)', (work / 'info').read_bytes(), re.M)
        if not match:
            raise RuntimeError('Cannot count PDF pages')

        def raster(i):
            _run([ppm, '-png', '-singlefile', '-scale-to', str(MAX_SIDE), '-f', str(i), '-l', str(i),
                  str(pdf), 'page'], work)
            with Image.open(work / 'page.png') as image:
                return image.convert('RGB')
        return int(match[1]), raster, lambda: None

    document = pymupdf.open(str(pdf), filetype='pdf')

    def raster(i):
        page = document[i - 1]
        scale = MAX_SIDE / max(page.rect.width, page.rect.height)
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False, annots=False)
        return Image.frombytes('RGB', (pixmap.width, pixmap.height), pixmap.samples)
    return len(document), raster, document.close


def _render_pages(folder, source, result):
    pending = {a['page']: a for a in result if a.get('render', a['kind'] == 'missing')}
    if not pending:
        return result
    for item in pending.values():
        item.update(review=True, reason='Full slide unavailable; check the original page')
    supplied = os.getenv('STUDY_SLIDES_PDF', '').strip()
    if not supplied and not slide_render.converter():
        return result
    try:
        pages, regions = {}, {}
        with ZipFile(source) as deck:
            for index, (number, total, _, root, bounds) in enumerate(_slides(deck), 1):
                # 隐藏对象在各转换器中可见性不同，这种页面仅使用已筛选的原图。
                hidden = any(el.get('hidden', '').lower() in TRUE for el in root.iter(P + 'cNvPr'))
                pages[number] = None if hidden else index
                if not hidden and number in pending:
                    regions[number] = _figure_region(root, bounds)
        if not pages or supplied.startswith(('//', '\\\\')):
            return result
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            work = Path(tmp).resolve()
            pdf = Path(supplied).resolve() if supplied else _convert(source, work)
            count, raster, close = _pdf_reader(pdf, work)
            try:
                # 用户提供的完整 PDF 必须与原稿总页数相等。自动转换可能省略隐藏页。
                if count != total and (supplied or count != len(pages)):
                    for item in pending.values():
                        item['reason'] = 'Slide PDF page count mismatch'
                    return result
                remaining = MAX_TOTAL - sum(p.stat().st_size for p in folder.glob('src-*.png'))
                cropping = False
                for number, item in pending.items():
                    if not pages.get(number) or remaining <= 0:
                        continue
                    try:
                        image = raster(number if count == total else pages[number])
                        if not cropping:
                            progress('crop')
                            cropping = True
                        box = _crop_box(image, regions[number], bounds)
                        if box:
                            image = image.crop(box)
                        file = _save(folder, number, image, remaining)
                        if file:
                            remaining -= (folder / file).stat().st_size
                            item.update(kind='slide', file=file, review=False, render=False)
                            if box:
                                item['crop'] = box
                            item.pop('reason', None)
                    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
                        continue
            finally:
                close()
    except (ImportError, OSError, RuntimeError, ValueError, subprocess.SubprocessError, BadZipFile, ET.ParseError):
        pass
    return result


def render(folder: Path, source: Path, assets: list[dict]) -> list[dict]:
    result = _render_pages(folder, source, [dict(asset) for asset in assets])
    progress('dedupe')
    # 只合并最终完整图的相同 PNG。不能根据媒体名或相似图判重，箭头或标注有一处不同就保留。
    seen = {}
    for item in result:
        if item.get('review') or item.get('render') or item['file'] != f"src-{item['page']}.png":
            continue
        digest = hashlib.sha256((folder / item['file']).read_bytes()).digest()
        if digest in seen:
            item.update(file='', duplicate_of=seen[digest])
        else:
            seen[digest] = item['page']
    return result
