"""将有限的教学图描述直接绘制为 PDF 和 SVG。所有标签均按文字绘制。"""

from collections import deque
from math import hypot
from pathlib import Path
import re
import unicodedata


def _rgb(value):
    return tuple(c / 255 for c in bytes.fromhex(value))


BLUE, TEAL, RED = map(_rgb, ('0E5384', '167C78', 'B71C1C'))
WHITE, INK = _rgb('FFFFFF'), _rgb('000000')
STYLES = {
    # 边框、底色、文字。图形和讲义使用相同的语义配色。
    'normal': (BLUE, _rgb('F3F6F9'), INK),
    'primary': (BLUE, BLUE, WHITE),
    'focus': (TEAL, _rgb('EDF7F6'), TEAL),
    'error': (RED, _rgb('FCEEEE'), RED),
}
WIDTH, PAD, TOP = 450, 9, 32
TYPES = {'hierarchy', 'topology', 'flowchart', 'sequence', 'packet'}


def _check(condition, error='Invalid diagram specification'):
    if not condition:
        raise ValueError(error)


def _text(value, limit):
    _check(isinstance(value, str) and value.strip() and len(value) <= limit)
    _check(all(not unicodedata.category(ch).startswith('C') and ch not in '\u2028\u2029' for ch in value))
    return value.strip()


def _parse(spec):
    _check(isinstance(spec, dict) and spec.keys() <= {'type', 'title', 'nodes', 'edges'})
    kind = _text(spec.get('type'), 16)
    _check(kind in TYPES)
    title = _text(spec.get('title'), 60)
    raw = spec.get('nodes')
    _check(isinstance(raw, list) and 1 <= len(raw) <= 12)
    nodes = {}
    for record in raw:
        _check(isinstance(record, dict) and record.keys() <= {'id', 'label', 'role'})
        key = _text(record.get('id'), 48)
        role = _text(record.get('role', 'normal'), 12)
        _check(key not in nodes and role in STYLES, 'Invalid diagram node ID or role')
        nodes[key] = (_text(record.get('label'), 36), role)
    raw = spec.get('edges', [])
    _check(isinstance(raw, list) and len(raw) <= 18)
    if kind == 'packet':
        _check(not raw, 'Packet fields must be ordered without edges')
    else:
        _check(raw or (len(nodes) == 1 and kind not in ('sequence', 'topology')))
    edges, seen = [], set()
    for record in raw:
        _check(isinstance(record, dict) and record.keys() <= {'from', 'to', 'label', 'directed'})
        a, b = _text(record.get('from'), 48), _text(record.get('to'), 48)
        _check(a != b and a in nodes and b in nodes, 'Invalid diagram edge endpoints')
        directed = record.get('directed', kind != 'topology')
        _check(type(directed) is bool)
        label = record.get('label', '')
        if label != '':
            label = _text(label, 48)
        if kind != 'sequence':
            pair = frozenset((a, b))
            _check(pair not in seen, 'Overlapping diagram edges')
            seen.add(pair)
        edges.append((a, b, label, directed))
    if kind != 'packet':
        _check(set(nodes) == {key for edge in edges for key in edge[:2]} or len(nodes) == 1,
               'Isolated diagram node')
    return kind, title, nodes, edges


def _layers(kind, nodes, edges):
    # 层次和流程按依赖顺序分层，拓扑按与中心设备的跳数分层。
    links = {n: [] for n in nodes}
    parents = {n: set() for n in nodes}
    for a, b, _, _ in edges:
        links[a].append(b)
        links[b].append(a)
        parents[b].add(a)
    root = max(nodes, key=lambda n: (nodes[n][1] == 'primary', len(links[n])))
    distance, queue = {root: 0}, deque([root])
    while queue:
        n = queue.popleft()
        for other in links[n]:
            if other not in distance:
                distance[other] = distance[n] + 1
                queue.append(other)
    _check(len(distance) == len(nodes), 'Disconnected diagram')
    if kind == 'topology':
        return [[n for n in nodes if distance[n] == i] for i in range(max(distance.values()) + 1)]
    rows, done = [], set()
    while len(done) < len(nodes):
        row = [n for n in nodes if n not in done and parents[n] <= done]
        _check(row, 'Cyclic hierarchy or flowchart')
        rows.append(row)
        done.update(row)
    return rows


def _wrap(font, text, size, width):
    _check(all(font.has_glyph(ord(c)) for c in text), 'Missing diagram glyph')
    if font.text_length(text, fontsize=size) <= width:
        return [text]
    # 在可用宽度内均分成两行，优先保留英文单词。
    cuts = sorted(range(1, len(text)), key=lambda i: (
        text[i - 1:i + 1].isascii() and text[i - 1:i + 1].isalnum(), abs(len(text) / 2 - i)))
    for i in cuts:
        pair = [text[:i].strip(), text[i:].strip()]
        if all(s and font.text_length(s, fontsize=size) <= width for s in pair):
            return pair
    raise ValueError('Diagram label too wide')


def _label(page, font, x, y, text, size, color=INK):
    _check(all(font.has_glyph(ord(c)) for c in text), 'Missing diagram glyph')
    width = font.text_length(text, fontsize=size)
    _check(width / 2 + 2 <= x <= WIDTH - width / 2 - 2, 'Diagram label outside page')
    page.insert_text((x - width / 2, y + size * .35), text, fontsize=size, color=color, fontname='ReviewCJK')


def _node(page, font, rect, node, packet=False):
    label, role = node
    border, fill, color = STYLES[role]
    page.draw_rect(rect, color=border, fill=fill, width=.75, radius=None if packet else .075)
    lines = _wrap(font, label, 9.5, rect.width - 8)
    for i, line in enumerate(lines):
        _label(page, font, (rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2 + (i * 2 - len(lines) + 1) * 6,
               line, 9.5, color)


def _arrow(page, start, end, directed):
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = hypot(dx, dy)
    _check(length >= 10, 'Diagram edge too short')
    page.draw_line(start, end, color=BLUE, width=.75)
    if directed:
        dx, dy = dx / length, dy / length
        x, y = end[0] - dx * 5.7, end[1] - dy * 5.7
        page.draw_polyline([end, (x + 2.2 * dy, y - 2.2 * dx), (x - 2.2 * dy, y + 2.2 * dx)],
                           color=BLUE, fill=BLUE, closePath=True, width=.4)


def _strip(page, font, nodes, edges, sequence):
    from pymupdf import Rect

    size = (WIDTH - 2 * PAD) / len(nodes)
    _check(size >= (65 if sequence else 34), 'Too many diagram columns')
    for i, node in enumerate(nodes.values()):
        center = PAD + size * (i + .5)
        half = min(63, size / 2 - 5) if sequence else size / 2
        rect = Rect(center - half, TOP, center + half, TOP + 34)
        _node(page, font, rect, node, packet=not sequence)
        if sequence:
            page.draw_line((center, rect.y1), (center, page.rect.height - PAD), width=.6,
                           color=_rgb('757C84'), dashes='[3 3] 0')
    centers = {n: PAD + size * (i + .5) for i, n in enumerate(nodes)}
    for i, (a, b, label, directed) in enumerate(edges):
        x1, x2 = centers[a], centers[b]
        y = TOP + 60 + i * 29
        _arrow(page, (x1, y), (x2, y), directed)
        if label:
            x = (x1 + x2) / 2
            width = font.text_length(label, fontsize=9)
            _check(width <= abs(x2 - x1) + size - 16, 'Message label too wide')
            page.draw_rect((x - width / 2 - 2, y - 15, x + width / 2 + 2, y - 3), color=None, fill=WHITE)
            _label(page, font, x, y - 9, label, 9)


def _graph(page, font, rows, nodes, edges):
    from pymupdf import Rect

    rects, centers, levels = {}, {}, {}
    for level, row in enumerate(rows):
        step = min(145, (WIDTH - 2 * PAD) / len(row))
        _check(step >= 55, 'Too many nodes on one level')
        for i, n in enumerate(row):
            x = WIDTH / 2 + (i - (len(row) - 1) / 2) * step
            y = TOP + level * 68
            half = (step - 18) / 2
            rects[n] = Rect(x - half, y, x + half, y + 34)
            centers[n], levels[n] = x, level
    labels = []
    for a, b, label, directed in edges:
        x1, x2 = centers[a], centers[b]
        first, last = rects[a], rects[b]
        if levels[a] == levels[b]:
            row = rows[levels[a]]
            _check(abs(row.index(a) - row.index(b)) == 1 and not label, 'Ambiguous horizontal edge')
            _arrow(page, (first.x1 if x2 > x1 else first.x0, first.y0 + 17),
                   (last.x0 if x2 > x1 else last.x1, last.y0 + 17), directed)
            continue
        _check(abs(levels[a] - levels[b]) == 1, 'Edge would cross another layer')
        start = (x1, first.y1 if levels[a] < levels[b] else first.y0)
        end = (x2, last.y0 if levels[a] < levels[b] else last.y1)
        _arrow(page, start, end, directed)
        if label:
            x, y = (x1 + x2) / 2, (start[1] + end[1]) / 2
            half = font.text_length(label, fontsize=9) / 2 + 2
            _check(all(y != ly or abs(x - lx) > half + lw for lx, ly, lw, _ in labels), 'Edge labels overlap')
            labels.append((x, y, half, label))
    for x, y, half, text in labels:
        page.draw_rect((x - half, y - 6, x + half, y + 6), fill=WHITE, color=None)
        _label(page, font, x, y, text, 9, BLUE)
    for key, rect in rects.items():
        _node(page, font, rect, nodes[key])


def render(folder: Path, stem: str, spec: dict) -> str:
    """生成同名 PDF 和路径化 SVG。无效或无法安全排版的描述抛出 ValueError。"""
    _check(isinstance(stem, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,96}', stem), 'Invalid diagram filename')
    kind, title, nodes, edges = _parse(spec)
    rows = [] if kind in ('sequence', 'packet') else _layers(kind, nodes, edges)
    height = TOP + 34 + PAD + (len(edges) * 29 if kind == 'sequence' else max(0, len(rows) - 1) * 68)
    _check(height <= 560, 'Diagram too tall')
    try:
        import pymupdf
    except ImportError as exc:
        raise ValueError('Diagram rendering requires PyMuPDF') from exc
    with pymupdf.open() as doc:
        page = doc.new_page(width=WIDTH, height=height)
        font = pymupdf.Font('cjk')
        page.insert_font(fontname='ReviewCJK', fontbuffer=font.buffer)
        _label(page, font, WIDTH / 2, 14, title, 11, BLUE)
        if rows:
            _graph(page, font, rows, nodes, edges)
        else:
            _strip(page, font, nodes, edges, kind == 'sequence')
        # SVG 中的字形转为路径，PDF 只嵌入实际使用的字形并保留检索能力。
        svg = page.get_svg_image(text_as_path=True).encode('utf-8')
        doc.subset_fonts()
        pdf = doc.tobytes(garbage=4, deflate=True)
    created = []
    try:
        for suffix, data in [('.svg', svg), ('.pdf', pdf)]:
            path = Path(folder) / (stem + suffix)
            with path.open('xb') as output:
                created.append(path)
                output.write(data)
    except OSError:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return stem + '.pdf'
