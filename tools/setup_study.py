"""Fetch pinned study dependencies into .deps without changing the system PATH."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import platform
import shutil
import sys
import tarfile
import tempfile
from urllib.request import urlopen
import zipfile


ROOT = Path(__file__).resolve().parents[1] / '.deps'
NATIVE = [
    ('sqlite', 'https://www.sqlite.org/2026/sqlite-amalgamation-3550000.zip',
     'sha3_256', 'd1ae05ff834bde94ce8d795034d3727ea12fae09711b96703539ba580b824214'),
    ('curl', 'https://curl.se/download/curl-8.24.0.tar.xz',
     'sha256', 'fc2186817a3966cc99567da5d7284bcd5ed0538d654a634f666ebeeeebe4b174'),
    ('json', 'https://raw.githubusercontent.com/nlohmann/json/v3.12.0/single_include/nlohmann/json.hpp',
     'sha256', 'aaf127c04cb31c406e5b04a63f1ae89369fccde6d8fa7cdda1ed4f32dfc5de63'),
]
SLIDES = [
    ('slides', 'https://codeload.github.com/aspose-slides-foss/Aspose.Slides-FOSS-for-Cpp/zip/refs/tags/v26.9.0',
     'sha256', 'bc620824e3ca2b81f65eb1b00e50f57e0dc77bc4eb9fcd0e1c16d222623e2d2b'),
    ('miniz', 'https://github.com/richgel999/miniz/releases/download/3.1.2/miniz-3.1.2.zip',
     'sha256', 'f0446d863f9c19926ad9483c523fdc42e42b8d4a6a431d27e09d49c79a140d9a'),
    ('pugixml', 'https://github.com/zeux/pugixml/releases/download/v1.16/pugixml-1.16.zip',
     'sha256', '42e324b50d53aff0cf259a7f26cd04d00f90a1d436b356dd52b0f4d4dcf3b769'),
]
TOOLS = [
    ('tectonic', 'https://github.com/tectonic-typesetting/tectonic/releases/download/'
     'tectonic%400.17.0/tectonic-0.17.0-x86_64-pc-windows-msvc.zip',
     'sha256', 'f61ce51f0b0ade1015b7de7ef368541c5424e9756ecbd0d7af97d6d48030845f'),
    ('typst', 'https://github.com/typst/typst/releases/download/v0.15.1/typst-x86_64-pc-windows-msvc.zip',
     'sha256', '19ce3551153c2fe7ee9fa2f95208310c8f4d3209fedb699e0333faf8913f6736'),
]


def install(item):
    name, url, algorithm, expected = item
    filename = 'Aspose.Slides-FOSS-for-Cpp-26.9.0.zip' if name == 'slides' else url.rsplit('/', 1)[1]
    archive = ROOT / 'downloads' / filename

    def verified(path):
        return path.is_file() and hashlib.new(algorithm, path.read_bytes()).hexdigest() == expected

    # 先校验再解压，下载中断不会覆盖已安装的版本。
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        work = Path(temp)
        if not verified(archive):
            print('Downloading', name, flush=True)
            with urlopen(url, timeout=120) as response, (work / 'download').open('wb') as output:
                shutil.copyfileobj(response, output)
            if not verified(work / 'download'):
                raise ValueError(f'Checksum mismatch for {name}')
            (work / 'download').replace(archive)

        if name == 'json':
            dest = ROOT / 'json-3.12.0' / 'nlohmann'
            dest.mkdir(parents=True, exist_ok=True)
            if not verified(dest / 'json.hpp'):
                shutil.copyfile(archive, dest / 'json.hpp')
        elif name in ('typst', 'tectonic'):
            dest = ROOT / 'bin'
            dest.mkdir(exist_ok=True)
            with zipfile.ZipFile(archive) as z:
                exe, = [f for f in z.namelist() if Path(f).name == name + '.exe']
                data = z.read(exe)
                target = dest / Path(exe).name
                if not target.exists() or target.read_bytes() != data:
                    (work / target.name).write_bytes(data)
                    (work / target.name).replace(target)
        else:
            dest = ROOT / archive.name.split('.tar.xz')[0].removesuffix('.zip')
            stamp = dest / '.extracted'
            if not stamp.exists() or stamp.read_text(encoding='ascii') != expected:
                if archive.suffix == '.zip':
                    with zipfile.ZipFile(archive) as z:
                        z.extractall(dest if name == 'miniz' else ROOT)
                else:
                    with tarfile.open(archive) as t:
                        t.extractall(ROOT, filter='data')
                stamp.write_text(expected, encoding='ascii')
        print(f'{name}: verified {archive.name} -> {dest}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('group', choices=['native', 'slides', 'tools', 'all'], default='all', nargs='?')
    parser.add_argument('--warm-tectonic', action='store_true', help='Download TeX resources for the sample lessons')
    args = parser.parse_args()
    group = args.group
    if args.warm_tectonic and group in ('native', 'slides'):
        parser.error('Choose tools or all to prepare Tectonic')
    if group in ('tools', 'all') and (sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64')):
        parser.error('Bundled PDF tools require Windows x64. Use the native group on other systems.')
    if group in ('native', 'all') and not hasattr(tarfile, 'data_filter'):
        parser.error('Use Python 3.12+ or a maintained Python with tarfile extraction filters.')
    (ROOT / 'downloads').mkdir(parents=True, exist_ok=True)
    items = {'native': NATIVE + SLIDES, 'slides': SLIDES, 'tools': TOOLS, 'all': NATIVE + SLIDES + TOOLS}[group]
    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        list(pool.map(install, items))
    if args.warm_tectonic:
        study = ROOT.parent / 'examples/study'
        sys.path.insert(0, str(study))
        import adapter
        os.environ.update(STUDY_PDF_ENGINE='tectonic', STUDY_LLM_CREDIT='deepseek', STUDY_LLM_MODEL='')
        for topic, hint in [('recursion', ''), ('queue', '本地署名排版测试')]:
            with tempfile.TemporaryDirectory(dir=ROOT) as temp:
                note = (study / 'knowledge' / (topic + '.md')).read_text(encoding='utf-8')
                adapter.render_pdf(Path(temp), note, topic, hint, warm=True)
        (ROOT / 'tectonic-cache/ready').write_text('0.17.0', encoding='ascii')
        print('Tectonic cache ready')
