"""将图像与排版子步骤写入工作台已有的 UTF-8 行事件流。"""
import os
from pathlib import Path
import sys


def progress(node):
    cache = Path(os.getenv('STUDY_CACHE_DIR', ''))
    if not cache.parent.name.startswith('renector-web-') or sys.stdout is None:
        return
    steps = {'crop': 1, 'dedupe': 2, 'match': 1, 'typeset': 2, 'verify': 3}
    sys.stdout.buffer.write(f'第 {steps[node]} 个子步骤 [{node}]\n'.encode('utf-8'))
    sys.stdout.buffer.flush()
