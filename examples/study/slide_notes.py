"""将课件节点的逐页记录整理成两种排版引擎共用的阅读顺序。"""

import json
import re
import unicodedata


def read_pages(note):
    pages = []
    for line in note.split('\n')[1:]:
        if not line:
            continue
        kind, *fields = line.split('\t')
        if kind.startswith('## '):
            page = dict(number=int(kind[3:]), title=fields[0], blocks=[], image=False)
            pages.append(page)
        elif kind == 'P':
            page['blocks'].append(dict(kind='text', level=int(fields[0]), text=fields[1]))
        elif kind == 'T':
            page['blocks'].append(dict(kind='table', header=fields[0] == '1', rows=[]))
        elif kind == 'R':
            page['blocks'][-1]['rows'].append(fields)
        elif kind == 'C':
            page['blocks'].append(dict(kind='shared', text=fields[0]))
        elif kind == 'I':
            page['image'] = True
        else:
            raise ValueError('Unknown slide record')
    return pages


def model_pages(note):
    # 先按真实页码取材。相邻同名页仅在排版时合并，不影响模型引用。
    result = {}
    for page in read_pages(note):
        lines = []
        for block in page['blocks']:
            if block['kind'] == 'table':
                lines.extend(' ｜ '.join(row) for row in block['rows'])
            elif block['kind'] == 'shared':
                lines.append('表中各行共有：' + block['text'])
            else:
                lines.append(block['text'])
        if lines:
            result[page['number']] = [page['title'], *lines]
    return result


NUMBER = re.compile(r'^(?:[（(]\d+[）)]|\d+[．、]|\d+\.(?!\d)|[①-⑳])\s*')
TERM = re.compile(r'^([^，。！？；：]{1,16}：)\s*(.+)$')
CHAPTER = re.compile(r'^第[一二三四五六七八九十百\d]+章')
OUTLINE = re.compile(r'^(\d+\.\d+(?:\.\d+)?)(?![.\d])\s*(.+)$')


def cover(note, stem):
    titles = [line.partition('\t')[2].strip() for line in note.splitlines() if line.startswith('## ')][:12]
    chapter = next((s for s in titles if CHAPTER.match(s) and len(s) <= 28), '')
    course = re.sub(r'^(?:19|20)\d\d[-_ ]+', '', stem)
    course = re.split(r'[-_ ]*第[一二三四五六七八九十百\d]+章', course)[0]
    course = course or next((s for s in titles if s and not CHAPTER.match(s)), stem)
    return (chapter or stem[:32]) + '复习资料', course[:32]


def paragraph(text):
    match = TERM.match(text)
    if match:
        return dict(kind='paragraph', lead=match[1], text=match[2])
    return dict(kind='paragraph', lead='', text=text)


def short_term(value):
    return (len(value) <= 18 and not NUMBER.match(value) and
            not re.search(r'[：。！？!?]|[；，,;]$', value))


def table_blocks(table):
    rows = table['rows']
    width = max(map(len, rows))
    # 单列常用于大纲。超宽表格和超长单元格改为逐行段落，允许跨页。
    if (width == 1 or width > 6 or len(rows) < 2 or
            any(len(row) != width or any(len(s) > 120 for s in row) for row in rows)):
        for row in rows:
            yield dict(kind='item', text=' ｜ '.join(row))
        return
    # 根据各列正文分配宽度，避免短列留白、长列挤成竖条。
    weights = [min(30, max(8, max(map(len, col)))) for col in zip(*rows)]
    widths = [w / sum(weights) for w in weights]
    if width == 2 and not table['header'] and all(len(row[0]) <= 14 for row in rows):
        rows = [['项目', '内容'], *rows]
        header = True
    else:
        header = table['header']
    # 表块长度受限，排不下时可在块之间换页。重复真实表头，保留重复数据行。
    head, body = (rows[:1], rows[1:]) if header else ([], rows)
    chunk, lines = [], 0
    for row in body:
        count = max(1 + int(len(s) / (36 * w)) for s, w in zip(row, widths))
        if chunk and lines + count > 18:
            yield dict(kind='table', rows=head + chunk, widths=widths, header=header)
            chunk, lines = [], 0
        chunk.append(row)
        lines += count
    yield dict(kind='table', rows=head + chunk, widths=widths, header=header)


def body_blocks(page):
    blocks = page['blocks']
    i = 0
    while i < len(blocks):
        block = blocks[i]
        i += 1
        if block['kind'] == 'table':
            yield from table_blocks(block)
            continue
        if block['kind'] == 'shared':
            labels = [block['text']]
            while i < len(blocks) and blocks[i]['kind'] == 'shared':
                labels.append(blocks[i]['text'])
                i += 1
            yield dict(kind='caption', text='各行共同涉及' + '、'.join(labels) + '。')
            continue
        text, level = block['text'], block['level']
        if (re.match(r'^\d+[．.]\s*\D', text) and len(text) <= 18 and i < len(blocks)
                and re.match(r'^[（(]1[）)]', blocks[i].get('text', ''))):
            yield dict(kind='label', text=text)
            continue
        if NUMBER.match(text):
            yield dict(kind='item', text=text)
            continue
        if i < len(blocks) and blocks[i].get('level', 0) > level and len(text) <= 25:
            yield dict(kind='label', text=text)
            continue
        # 一组短词按原顺序连排。完整句子、编号、层级变化均会终止这组。
        if short_term(text):
            terms = [text]
            while i < len(blocks) and blocks[i].get('level') == level and short_term(blocks[i]['text']):
                if i + 1 < len(blocks) and blocks[i + 1].get('level', 0) > level:
                    break
                terms.append(blocks[i]['text'])
                i += 1
            if len(terms) > 1:
                text = '　·　'.join(terms)
        yield paragraph(text)


def grouped_pages(pages):
    groups = []
    for i, page in enumerate(pages):
        title = re.sub(r'(?<=\d\.)\s+(?=\d)', '', page['title'].strip())
        # 某些幻灯片把标题放在正文第一行。相邻页提供相同标题时才提升。
        if not title and page['blocks'] and i + 1 < len(pages):
            first_line = page['blocks'][0].get('text', '')
            if first_line and first_line == pages[i + 1]['title']:
                title = first_line
                page['blocks'].pop(0)
        if (groups and title and title == groups[-1][0]
                and page['number'] == groups[-1][1][-1]['number'] + 1):
            groups[-1][1].append(page)
        else:
            groups.append((title, [page]))

    return groups


# 只拆连续同构的短定义。竖线、普通标点以及孤立的「术语：解释」仍属于正文。
PAIRS = (
    (re.compile(r'^([\w.()（）/ -]{1,18})[―–—]+(.+)$'), 3, ('代号', '含义')),
    (re.compile(r'^([^，。！？；：、]{1,12})：(.+)$'), 3, ('项目', '说明')),
    (re.compile(r'^([A-Z][A-Z0-9/-]{1,11})\s*(是.+)$'), 2, ('名称', '特点')),
    (re.compile(r'^([（(]\d+[)）][^。]{1,10}层)。(该层.+)$'), 3, ('层次', '功能')),
)


def comparisons(parts):
    def text(block):
        return block.get('lead', '') + block['text'] if block['kind'] in ('paragraph', 'item') else ''

    i = 0
    while i < len(parts):
        for pattern, minimum, header in PAIRS:
            rows = []
            while i + len(rows) < len(parts):
                match = pattern.fullmatch(text(parts[i + len(rows)]))
                if not match or len(match[2]) > 120:
                    break
                rows.append(list(match.groups()))
            if len(rows) >= minimum and len({row[0] for row in rows}) >= minimum:
                if all(row[0].endswith('层') for row in rows) and header == ('代号', '含义'):
                    header = ('层次', '数据单元')
                elif all(row[0].endswith('功能') for row in rows):
                    header = ('功能', '说明')
                elif all(row[0].endswith('管理') for row in rows):
                    header = ('管理类别', '管理内容')
                yield from table_blocks(dict(header=True, rows=[list(header), *rows]))
                i += len(rows)
                break
            if len(rows) >= minimum:
                # 同一标签重复出现的记录仍逐条保留，避免对长序列重复扫描。
                yield from parts[i:i + len(rows)]
                i += len(rows)
                break
        else:
            yield parts[i]
            i += 1


def heading(kind, text, ref=''):
    return dict(kind=kind, text=text, ref=ref)


def page_ranges(numbers):
    ranges = []
    for number in sorted(set(numbers)):
        if ranges and ranges[-1][1] + 1 == number:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    return '、'.join(str(a) if a == b else f'{a}–{b}' for a, b in ranges)


def teaching_text(text, label):
    # 只去掉与排版标题匹配、有明确分隔符的标签，保留“定义域”“例题 2 中”等正文。
    names = {'考点': '考点(?:提示)?', '自测题': r'自测题?|练习题?|第\s*\d+\s*题',
             '答案': '(?:参考)?答案(?:与解析)?'}
    name = r'(?:' + names.get(label, label) + r')(?:\s*\d+)?'
    prefix = rf'^\s*(?:【\s*{name}\s*】\s*[：:]?|{name}\s*[：:])\s*'
    return re.sub(prefix, '', text).strip() or text


ANSWER_MARK = re.compile(r'【\s*(?:参考)?答案(?:与解析)?\s*】\s*[：:]?|(?:参考)?答案(?:与解析)?\s*[：:]')


def question_only(question, answer):
    # 必须另有完整解答。题干中的引文、代码或要求填写的“答案：____”不能截掉。
    if (not re.search(r'[^\W_]', ANSWER_MARK.sub('', answer)) or
            re.fullmatch(r'(?:略|同上|见题干|见上文|参考答案|答案)[。：:]*', answer.strip())):
        return question
    for mark in reversed(list(ANSWER_MARK.finditer(question))):
        stem = question[:mark.start()].rstrip()
        tail = question[mark.end():].strip()
        if not stem or not re.search(r'[^\W_]', tail) or re.search(r'[？?]|请(?:判断|说明|分析|解释|评价|指出|纠正|填写)', tail):
            continue
        if re.search(r'(?:格式|给出的答案|下列答案|示例输出|输出示例)[。！!]$', stem):
            continue
        gap = question[len(stem):mark.start()]
        if stem[-1] not in '？?。！!' and '\n' not in gap and not (gap and tail == answer):
            continue
        pairs = {'“': '”', '‘': '’', '「': '」', '『': '』', '（': '）', '(': ')', '《': '》',
                 '【': '】', '[': ']', '{': '}', '"': '"', "'": "'", '`': '`'}
        stack = []
        for char in stem:
            if stack and char == stack[-1]:
                stack.pop()
            elif char in pairs:
                stack.append(pairs[char])
        if not stack:
            return stem
    return question


def select_questions(owners, sections, page_count):
    # 一道题的不同解法作为一组。先覆盖更多小节，同一小节至多选两组。
    budget = max(6, min(12, (page_count + 9) // 10))
    if len(owners) <= 6:
        return set(owners)
    selected, counts, topics = set(), {}, set()
    candidates = {}
    for question, index in owners.items():
        section = sections[index]
        priority = {'core': 2, 'standard': 1, 'brief': 0}.get(section.get('priority'), 1)
        practice = {True: 1, False: -1}.get(section.get('practice'), 0)
        reasoning = bool(re.search(r'为什么|为何|如何|理由|原因|分析|比较|区别|推导|计算|设计|选择|判断|解释', question))
        topic = re.sub(r'\s+', '', section['title']).casefold()
        candidates[question] = index, topic, priority + practice, reasoning

    def rank(question):
        index, topic, weight, reasoning = candidates[question]
        distance = min((abs(index - other) for other in counts), default=0)
        return -counts.get(index, 0), weight, topic not in topics, reasoning, distance

    while len(selected) < budget:
        eligible = (q for q in candidates if q not in selected and counts.get(owners[q], 0) < 2)
        best = max(eligible, key=rank, default=None)
        if best is None:
            break
        selected.add(best)
        index, topic, _, _ = candidates[best]
        topics.add(topic)
        counts[index] = counts.get(index, 0) + 1
    return selected


def teaching_exercises(exercises, sections=(), page_count=0):
    # 同题异解仍分别保留。纯数字开头可能是小数、地址或一组小问。
    grouped, owners = {}, {}
    for question, answer, pages, *owner in exercises:
        question = teaching_text(question, '自测题')
        if not re.search(r'(?:\s|[？?。；;])2[.．、](?!\d)', question):
            stem = re.sub(r'^\d{1,3}[.．、](?![\d.．])\s*', '', question)
            question = teaching_text(stem, '自测题') or question
        answer = teaching_text(answer, '答案')
        question = question_only(question, answer)
        grouped.setdefault((question, answer), set()).update(pages)
        if owner:
            owners.setdefault(question, owner[0])
    keep = select_questions(owners, sections, page_count) if owners else None
    return [(q, a, pages) for (q, a), pages in grouped.items() if keep is None or q in keep]


def reading_lines(text, *, item=False):
    """按完整句子和明确的并列关系换行，不改原稿、引文及审核块号。"""
    pairs = {'“': '”', '‘': '’', '「': '」', '『': '』', '（': '）', '(': ')', '《': '》', '【': '】', '"': '"'}
    stack, sentences, breaks = [], [], []
    start = 0
    for i, char in enumerate(text):
        if stack and char == stack[-1]:
            stack.pop()
        elif char in pairs:
            stack.append(pairs[char])
        elif not stack and char in '；：':
            breaks.append(i + 1 - start)
        elif not stack and char in '。！？':
            sentences.append((text[start:i + 1], breaks))
            start, breaks = i + 1, []
    if start < len(text):
        sentences.append((text[start:], breaks))

    lines = []
    for sentence, marks in sentences:
        stops = [i for i in marks if sentence[i - 1] == '；']
        intro = next((i for i in marks if sentence[i - 1] == '：' and i < stops[0]), 0) if stops else 0
        # 冒号后的短名词可能就是第一项的标签，如“核心层：…；汇聚层：…”。
        if intro and any(i > stops[0] and sentence[i - 1] == '：' for i in marks) and intro <= 12:
            intro = 0
        bounds = [intro, *stops, len(sentence)]
        parts = [sentence[a:b].strip() for a, b in zip(bounds, bounds[1:])]
        if (not item and (len(stops) >= 2 or (intro and stops)) and len(sentence) >= 36
                and all(len(p) >= 5 for p in parts)):
            if intro:
                lines.append((False, sentence[:intro].strip()))
            lines.extend((True, part) for part in parts)
        elif lines and not lines[-1][0] and len(lines[-1][1]) + len(sentence) <= 105:
            lines[-1] = False, lines[-1][1] + sentence
        else:
            lines.append((False, sentence))

    result = []
    for i, (bullet, line) in enumerate(lines):
        line = line.strip()
        if not line:
            continue
        match = re.match(r'^([^，、。！？；：]{1,10}(?:：|——)|其[一二三四五六七八九十]，)(?=.)', line)
        lead = match[0] if match else ''
        result.append(dict(bullet=bullet or (item and i == 0), lead=lead, body=line[len(lead):]))
    return result


def teaching_source(numbers):
    return '〔课件 ' + page_ranges(numbers) + '〕'


def figure_title(text):
    # 忽略大纲编号、空格和连续页的序号，保留协议名中的斜杠等有意义的符号。
    text = unicodedata.normalize('NFKC', text).strip().casefold()
    text = re.sub(r'^\d+(?:\.\d+){1,2}(?![\d.])\s*', '', text)
    return re.sub(r'\(\d+\)$', '', re.sub(r'\s+', '', text))


def teaching_figures(sections, originals, figures):
    # 引用页优先，其次是明确分配的图页。题目与答案集中排版，不能当作正文锚点。
    cited, planned, same_title, section_title = range(4)
    anchors, owners = {}, {}
    for s, section in enumerate(sections):
        local = []
        for i, part in enumerate(section['blocks']):
            if part['type'] == 'exercise':
                continue
            for n in part['pages']:
                if n in originals:
                    local.append((n, (s, i)))
                    anchors.setdefault(n, (s, i))
        for n in section.get('figures', []):
            if local and n in originals:
                owners[n] = min(local, key=lambda a: abs(a[0] - n))[1]

    titles = {n: figure_title(page['title']) for n, page in originals.items()}
    headings = {}
    for s, section in enumerate(sections):
        title = figure_title(section['title'])
        for term in [title, *re.split(r'[、,与及和:]', title)]:
            headings.setdefault(term, set()).add(s)

    def match(n):
        # 未分配的纯图只凭明确标题恢复。相邻、正文提及或模型的取舍理由都不足以单独判定。
        title = titles[n]
        if (not originals[n]['image'] or originals[n]['blocks'] or len(title) < 4 or
                title in {'课程介绍', '教学目标', '课程安排', '本章目录', '本章小结', '参考资料', '练习题目'}):
            return None
        # 同标题原页在附近三页内可配图。只有小节名吻合时，必须紧邻正文原页。
        near = [p for p in range(n - 3, n + 4) if p in anchors]
        same = [p for p in near if titles[p] == title]
        named = headings.get(title)
        candidates = same or [p for p in near if named and abs(p - n) == 1]
        if named:
            candidates = [p for p in candidates if anchors[p][0] in named]
        if len({anchors[p][0] for p in candidates}) != 1:
            return None
        return (same_title if same else section_title, *min((abs(p - n), anchors[p]) for p in candidates))

    # 页号必须属于可见原稿。首图可能被正文略过，但同图的其他页仍有直接引用。
    pending = {n for n, page in originals.items() if page['image'] or n in figures}
    candidates = []
    for n, figure in figures.items():
        if n not in pending or figure.get('partial'):
            continue
        copies = {p for p in figure.get('duplicate_pages', []) if p in pending and p not in figures}
        pages = {n} | copies
        direct = [(cited, 0, anchors[p]) for p in pages if p in anchors]
        assigned = [(planned, 0, owners[p]) for p in pages if p in owners]
        choices = direct or assigned or [hit for p in pages if (hit := match(p))]
        if choices:
            candidates.append((*min(choices), n, copies))

    positions = {}
    supplemented = set()
    for rank, _, pos, n, copies in sorted(candidates):
        # 同标题的图解和正文原图可以互补，每段至多补一张。仅小节名匹配时不追加。
        if rank in (same_title, section_title):
            limit = 2 if rank == same_title else 1
            if pos in supplemented or len(positions.get(pos, {})) >= limit:
                continue
            supplemented.add(pos)
        figure = dict(figures[n])
        figure.pop('duplicate_pages', None)
        if copies:
            figure['text'] += f'（同图见第 {page_ranges(copies)} 页）'
        positions.setdefault(pos, {})[n] = figure
        pending.difference_update({n} | copies)
    return positions, pending


def teaching_index(blocks, sections, originals, pending):
    reasons = {}
    for entry in sections[0].get('omissions', []):
        n = entry['page']
        if n not in originals:
            continue
        status = ''
        if n in pending:
            status = '图示请回查原页 · '
            pending.remove(n)
        elif originals[n]['image']:
            status = '已保留配图，正文取舍理由 · '
        reasons.setdefault(status + entry['reason'], []).append(n)
    if reasons or pending:
        blocks.append(heading('label', '原页索引'))
        for reason, numbers in reasons.items():
            blocks.append(dict(kind='caption', text=f'课件第 {page_ranges(numbers)} 页　{reason}'))
        if pending:
            blocks.append(dict(kind='caption', text=f'图示请回查课件第 {page_ranges(pending)} 页。'))


def lecture_handout(note, sections, figures):
    pages = read_pages(note)
    originals = {p['number']: p for p in pages}
    images = [p['number'] for p in pages if p['image'] and p['number'] not in figures]
    panels = {'definition': ('definition', '定义'), 'knowledge_box': ('focus', '知识点'),
              'exam_box': ('exam', '考点'), 'mistake_box': ('warning', '易错点'), 'example': ('example', '例题')}
    teaching = bool(sections and sections[0].get('teaching'))
    if teaching:
        panels.update(supplement=('focus', '补充讲解'), caveat=('warning', '课件疑点'))
    blocks, exercises = [], []
    if 0 in figures:
        blocks.append(figures.pop(0))
    if teaching:
        positions, pending = teaching_figures(sections, originals, figures)
    for s, section in enumerate(sections):
        blocks.append(heading('section', section['title']))
        previous = None
        for i, part in enumerate(section['blocks']):
            kind, text = part['type'], part['text']
            if kind == 'exercise':
                exercise = text, part['answer'], part['pages']
                exercises.append((*exercise, s) if teaching else exercise)
                continue
            ref = '课件第 ' + page_ranges(part['pages']) + ' 页'
            if not teaching and part['pages'] and ref != previous:
                blocks.append(heading('label', ref))
                previous = ref
            first = len(blocks)
            if kind == 'table':
                blocks.extend(table_blocks(dict(header=True, rows=part['rows'])))
            elif kind in panels:
                box, title = panels[kind]
                if teaching:
                    text = teaching_text(text, title)
                blocks.append(dict(kind=box, lead=title, text=text))
            elif kind == 'item':
                if teaching:
                    text = text.removeprefix('•').lstrip()
                blocks.append(dict(kind='item', text='• ' + text))
            else:
                if teaching and kind == 'formula':
                    text = teaching_text(text, '公式')
                blocks.append(dict(kind='paragraph', lead='公式　' if kind == 'formula' else '', text=text))
            if teaching:
                source = teaching_source(part['pages'])
                if kind not in ('table', 'formula'):
                    blocks[-1]['reading'] = reading_lines(text, item=kind == 'item')
                if kind == 'example' and part.get('answer'):
                    answer = teaching_text(teaching_text(part['answer'], '答案'), '解答')
                    blocks[-1]['text'] += '\n解答：' + answer
                    blocks[-1]['reading'].append(dict(bullet=False, lead='解答：', body=answer))
                # 连续同源的正文或分条只标一次，遇到图、表、独立框则重新标注。
                prior = blocks[first - 1]
                if (kind in ('paragraph', 'item') and prior['kind'] in ('paragraph', 'item')
                        and 'reading' in prior and prior.get('source') == source):
                    del prior['source']
                blocks[-1]['source'] = source
                placed = positions.get((s, i), {})
                blocks.extend(placed[n] for n in sorted(placed))
            else:
                for number in sorted(part['pages']):
                    if number in figures:
                        blocks.append(figures.pop(number))
        extra = section.get('source_pages', [])
        if teaching:
            if extra:
                blocks.append(dict(kind='caption', text=f'正文未引用，请回查课件第 {page_ranges(extra)} 页。'))
            continue
        # 旧版保留原页补录与知识点编号检查。
        for number in extra:
            page = originals[number]
            blocks.append(heading('label', f'原页补录　课件第 {number} 页（正文未引用）'))
            if page['title']:
                blocks.append(heading('caption', page['title']))
            for block in page['blocks']:
                if block['kind'] == 'table':
                    blocks.extend(table_blocks(block))
                else:
                    prefix = '表中各行共有　' if block['kind'] == 'shared' else ''
                    blocks.append(dict(kind='paragraph', lead=prefix, text=block['text']))
            if number in figures:
                blocks.append(figures.pop(number))
        if section.get('review'):
            refs = page_ranges(extra + [n for part in section['blocks'] for n in part['pages']])
            blocks.append(heading('label', f'本节回查范围　课件第 {refs} 页'))
            for point in section['review']:
                blocks.append(dict(kind='warning', lead=f"待核对 · 知识点 {point['id']}",
                                   text=point['text'] + '。未找到对应的讲解编号，请核对是否已讲解。'))
    titles = [p for p in pages if not p['blocks'] and p['title']]
    if teaching:
        teaching_index(blocks, sections, originals, pending)
        exercises = teaching_exercises(exercises, sections, len(pages))
        if not exercises:
            return blocks, len(pages) >= 12
    elif images or titles or figures:
        blocks.append(heading('label', '原页回查'))
        for page in titles:
            blocks.append(dict(kind='caption', text=f"课件第 {page['number']} 页　{page['title']}"))
        blocks.extend(figures.values())
        if images:
            blocks.append(dict(kind='caption', text=f'图示待核对，请参阅课件第 {page_ranges(images)} 页。'))
    exercises = [(q, a, teaching_source(numbers) if teaching else '课件第 ' + page_ranges(numbers) + ' 页')
                 for q, a, numbers in exercises]
    blocks.append(heading('section', '本章自测'))
    for i, (question, _, ref) in enumerate(exercises, 1):
        if teaching:
            blocks.append(dict(kind='item', text=f'{i}. {question}', source=ref))
        else:
            blocks.append(dict(kind='item', text=f'{i}. {question}（{ref}）'))
    blocks.append(heading('section', '参考答案与解析'))
    for i, (_, answer, ref) in enumerate(exercises, 1):
        if teaching:
            blocks.append(dict(kind='answers', lead=f'第 {i} 题', text=answer, reading=reading_lines(answer), source=ref))
        else:
            blocks.append(dict(kind='answers', lead=f'第 {i} 题　{ref}', text=answer))
    return blocks, len(pages) >= 12


def append_topics(blocks, topics):
    for topic in topics:
        if not topic['pages']:
            blocks.append(heading('minor', topic['title'], '来源页码待核对'))
        else:
            ref = '课件第 ' + page_ranges(topic['pages']) + ' 页'
            # 长引用独立成行，避免塞入标题右侧不可断行的页码框。
            if len(ref) > 30:
                blocks.append(heading('minor', topic['title']))
                blocks.append(dict(kind='caption', text=ref))
            else:
                blocks.append(heading('minor', topic['title'], ref))
        blocks.append(paragraph(topic['summary']))


def handout(note, hint, figures=None):
    figures = dict(figures or {})
    # 增强提纲用数组表示主题。整章讲义用具名对象，允许 JSON 格式化时加入空白。
    if hint.lstrip().startswith('{'):
        return lecture_handout(note, json.loads(hint)['lecture'], figures)
    if note.startswith('# 分节复习提纲\n'):
        return section_handout(note, hint, figures)
    pages = read_pages(note)
    groups = grouped_pages(pages)
    topics = json.loads(hint) if hint else []
    blocks = []
    if topics:
        blocks.append(heading('section', '本章主线与考点地图'))
        if len(topics) > 1:
            blocks.append(dict(kind='focus', lead='一条主线', text=' → '.join(t['title'] for t in topics)))
        append_topics(blocks, topics)

    duties = []
    append_pages(blocks, groups, duties, figures=figures)
    append_review(blocks, topics, duties)
    return blocks, len(pages) >= 12


def section_handout(note, hint, figures):
    # S 记录由 C++ 标记，每个小节独立合并同名页。模型结果与小节一一对应。
    sections = note.split('\nS\t')[1:]
    analyses = json.loads(hint) if hint else [[] for _ in sections]
    blocks = []
    total_pages = 0
    for section, topics in zip(sections, analyses, strict=True):
        title = re.sub(r'(?<=\d\.)\s+(?=\d)', '', section.partition('\n')[0])
        pages = read_pages(section)
        total_pages += len(pages)
        # 排版模板自带章节序号。目录去掉课件自带的数字前缀，原页引用保留在正文。
        key = OUTLINE.match(title)
        blocks.append(heading('section', key[2] if key else title))
        append_topics(blocks, topics)
        append_pages(blocks, grouped_pages(pages), None, title, figures)
        if topics:
            for topic in topics:
                blocks.append(dict(kind='warning', lead=topic['title'], text=topic['pitfall']))
            for i, topic in enumerate(topics, 1):
                blocks.append(dict(kind='item', text=f"{i}. {topic['question']}"))
            blocks.append(dict(kind='answers', lead='本节自测参考答案',
                               text='\n'.join(f"{i}. {t['answer']}" for i, t in enumerate(topics, 1))))
    return blocks, total_pages >= 12


def append_pages(blocks, groups, duties, section_title='', figures=None):
    figures = figures or {}
    previous = ''
    numbered = any(OUTLINE.match(title) or CHAPTER.match(title) for title, _ in groups)
    first_key = OUTLINE.match(groups[0][0]) if groups else None
    has_intro = bool(groups and not CHAPTER.match(groups[0][0]) and (not first_key or first_key[1].count('.') > 1))
    chapter_in_intro = has_intro and sum(bool(CHAPTER.match(title)) for title, _ in groups) == 1
    if has_intro and not section_title:
        blocks.append(heading('section', '课程导读' if numbered else '课件原文'))
    for title, group in groups:
        first, last = group[0]['number'], group[-1]['number']
        ref = f'课件第 {first} 页' if first == last else f'课件第 {first}–{last} 页'
        parts = [part for page in group for part in body_blocks(page)]
        for part in parts:
            if duties is not None and part['kind'] == 'paragraph':
                match = re.fullmatch(r'([^，。]{1,12})的(?:主要)?职责是[：:]?(.{3,110})', part['lead'] + part['text'])
                if match:
                    duties.append(list(match.groups()))
        body = list(comparisons(parts))
        body.extend(figures[page['number']] for page in group if page['number'] in figures)
        images = [str(page['number']) for page in group if page['image'] and page['number'] not in figures]
        if images:
            body.append(dict(kind='caption', text=f"图示待核对，请参阅课件第 {'、'.join(images)} 页。"))
        if not body:
            blocks.append(dict(kind='caption', text=f'{title}　（{ref}）'))
            continue
        key = OUTLINE.match(title)
        kind = 'minor' if numbered else 'topic'
        if section_title:
            kind = 'minor'
            if title == section_title:
                title = ''
        elif CHAPTER.match(title):
            kind, previous = ('minor' if chapter_in_intro else 'section'), ''
        elif key:
            if key[1] != previous:
                kind = 'section' if key[1].count('.') == 1 else 'topic'
            previous, title = key[1], key[2]
        blocks.append(heading(kind, title or ref, ref if title else ''))
        # 标题后紧接对照表时，为表格和引言一起预留版面。
        for index, block in enumerate(body[:4]):
            if block['kind'] == 'table':
                blocks[-1]['reserve'] = min(22, 4 + 2 * index + len(block['rows']))
                break
        blocks.extend(body)


def append_review(blocks, topics, duties):
    if topics or len(duties) >= 2:
        label = '综合对比与易错点' if topics and len(duties) >= 2 else '易错点回顾' if topics else '职责对比'
        blocks.append(heading('section', label))
        if len(duties) >= 2:
            if topics:
                blocks.append(dict(kind='label', text='职责对比'))
            blocks.extend(table_blocks(dict(header=True, rows=[['参与方', '主要职责'], *duties])))
        if topics:
            blocks.append(dict(kind='warning', lead='考前特别检查', text='\n'.join(t['pitfall'] for t in topics)))
            blocks.append(heading('section', '考前自测清单'))
            for i, topic in enumerate(topics, 1):
                blocks.append(dict(kind='item', text=f"{i}. {topic['question']}"))
            blocks.append(dict(kind='answers', lead='参考答案 · 请对照原页核实',
                               text='\n'.join(f"{i}. {t['answer']}" for i, t in enumerate(topics, 1))))


def contents_depth(blocks):
    # 目录只收录章节与有编号的小节。条目较多时仅列章节，正文完整保留。
    lines = sum(1.55 if b['kind'] == 'section' else 1 for b in blocks if b['kind'] in ('section', 'topic'))
    return 2 if lines <= 26 else 1
