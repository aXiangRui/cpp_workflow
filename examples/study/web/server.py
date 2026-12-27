"""Local browser bridge for the interactive lecture generator. Python 3.11+, aiohttp 3.9+."""
import argparse
import asyncio
import codecs
import contextlib
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import shutil
import signal
import subprocess
import tempfile
import time
from urllib.parse import quote, unquote, urlsplit
import webbrowser
import zipfile

from aiohttp import web


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EXE = ROOT / ('build-study/Release/workflow_study.exe' if os.name == 'nt' else 'build-study/workflow_study')
LIMIT = 100 * 1024 * 1024
TERMINAL = {'done', 'failed', 'canceled'}
EXPIRY = 2 * 60 * 60
PROMPT = 'API Key（仅输入一次，留空取消）>'


def service():
    url = os.getenv('STUDY_LLM_URL', '').strip()
    model = os.getenv('STUDY_LLM_MODEL', '').strip()
    if not url and not model:
        return 'https://api.deepseek.com/chat/completions', 'deepseek-flash'
    target = urlsplit(url)
    local = target.hostname in {'localhost', '127.0.0.1', '::1'}
    if (not model or not model.isprintable() or not url.isprintable() or not target.hostname
            or target.username is not None or target.query or target.fragment
            or not (target.scheme == 'https' or (local and target.scheme == 'http'))):
        raise ValueError('请核对 STUDY_LLM_URL 和 STUDY_LLM_MODEL，或同时取消这两项设置。')
    return url, model


def check_deck(path):
    try:
        with zipfile.ZipFile(path) as deck:
            parts = deck.infolist()
            if 'ppt/presentation.xml' not in deck.namelist() or '[Content_Types].xml' not in deck.namelist():
                raise ValueError('没有找到演示文稿，请先另存为 PPTX。')
            if len(parts) > 20000 or sum(p.file_size for p in parts) > 600 * 1024 * 1024:
                raise ValueError('课件解压后过大，请分章上传。')
            if any(p.flag_bits & 1 for p in parts):
                raise ValueError('请先移除课件的打开密码。')
    except (zipfile.BadZipFile, NotImplementedError, UnicodeError) as error:
        raise ValueError('无法读取课件，请确认文件完整且未加密。') from error


def course_title(header):
    # 原文件名只用于本地封面，上传路径和下载路径始终由服务端生成。
    if not header or len(header) > 4096:
        return ''
    try:
        name = PureWindowsPath(unquote(header, errors='strict')).name
    except UnicodeError:
        return ''
    if not name.lower().endswith('.pptx'):
        return ''
    title = ''.join(c for c in name[:-5] if c.isprintable() and c not in '<>:"|?*')
    return title.strip(' .')[:120].rstrip()


def generator_flags(settings):
    flags = ['--teaching' if settings.get('teaching') else '--classic']
    if 'teaching' not in settings and settings.get('refine'):
        flags.append('--refine-plan')
    if settings['review']:
        flags.append('--review')
    return flags


class Job:
    def __init__(self, settings, title=''):
        self.id = secrets.token_urlsafe(24)
        # 与本机构建共享可写目录，避免生成器子进程无法写入系统临时目录。
        self.root = Path(tempfile.mkdtemp(prefix='renector-web-', dir=ROOT / 'build-study'))
        self.source = self.root / 'course.pptx'
        self.settings = settings
        self.title = title
        self.state = 'uploading'
        self.proc = self.task = None
        self.touched = time.monotonic()
        self.downloads = {}
        self.events = []
        self.stage = 0
        self.detail = '正在接收课件'
        self.error = ''
        self.pages = self.maximum = 0

    def snapshot(self):
        self.touched = time.monotonic()
        return {k: getattr(self, k) for k in ('id', 'settings', 'state', 'stage', 'detail', 'error',
                                               'pages', 'maximum', 'events')} | {'files': list(self.downloads)}

    def start(self):
        self.state, self.stage, self.detail = 'preparing', 0, '本机正在提取文字和图片'
        self.error, self.events = '', []
        self.pages = self.maximum = 0
        self.task = asyncio.create_task(self.run())

    def progress(self, line):
        line = line.strip().replace(PROMPT, '').strip()
        if not line:
            return
        preflight = re.search(r'将发送 (\d+) 页.*合计最多 (\d+) 次文字请求', line)
        if preflight:
            self.pages, self.maximum = map(int, preflight.groups())
        if 'failed:' in line and not self.error:
            self.error = line.split('failed:', 1)[1].strip().replace(str(self.root), '临时目录')[:360]
        if line.startswith(('规划第 ', '规划复核', '规划完成', '复核结束')):
            self.stage = 1
        elif line.startswith(('编写第 ', '审核第 ')):
            self.stage = 2
        elif line.startswith(('正在排版', '页码与知识点编号检查通过')):
            self.stage = 3
        elif not line.startswith(('已恢复本地进度', '复核方案', '复核输入', '已校验的规划', '第 ', '有 ', '覆盖检查发现')):
            return
        self.detail = line[:180]
        self.events.append(self.detail)
        self.events = self.events[-50:]

    async def run(self):
        result = 'failed'
        try:
            flags = generator_flags(self.settings)
            env = {k: v for k, v in os.environ.items() if k not in {
                'STUDY_LLM_KEY', 'STUDY_VISION_KEY', 'STUDY_IMAGE_KEY', 'RENECTOR_SESSION_KEY', 'STUDY_SLIDES_PDF',
                'STUDY_COURSE_TITLE'}}
            if self.title:
                env['STUDY_COURSE_TITLE'] = self.title
            env['STUDY_CACHE_DIR'] = str(self.root / 'progress')
            kwargs = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {'start_new_session': True}
            self.proc = await asyncio.create_subprocess_exec(
                str(EXE), str(self.source), *flags, cwd=self.root, env=env, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, **kwargs)
            decoder = codecs.getincrementaldecoder('utf-8')('replace')
            pending = ''
            while chunk := await self.proc.stdout.read(4096):
                pending += decoder.decode(chunk)
                *lines, pending = pending.split('\n')
                for line in lines:
                    self.progress(line)
                # 控制台提示没有换行，必须等模型服务真正需要密钥时才允许发送。
                if self.state == 'preparing' and PROMPT in pending:
                    if not self.maximum:
                        self.error = '没有读到文字请求上限，本次已停止。请更新精研版生成器。'
                        self.proc.stdin.close()
                    else:
                        self.state, self.detail = 'ready', '课件已解析，等待确认'
                        self.touched = time.monotonic()
                if len(pending) > 8192:
                    pending = pending[-4096:]
            self.progress(pending + decoder.decode(b'', final=True))
            if await self.proc.wait() == 0:
                pdf = next(self.root.glob('course-*.pdf'))
                report = pdf.with_suffix('.review.txt')
                if not pdf.stat().st_size or (self.settings['review'] and not report.is_file()):
                    raise OSError('Missing output')
                self.downloads = {'pdf': pdf}
                if self.settings['review']:
                    self.downloads['review'] = report
                self.detail, self.stage, result = '讲义已生成', 4, 'done'
        except (OSError, StopIteration, ValueError):
            self.error = '无法启动生成器或读取输出，请检查 Release 版本和本地文件权限。'
        finally:
            if self.proc and self.proc.stdin:
                self.proc.stdin.close()
            if self.state == 'canceling':
                result, self.detail, self.error = 'canceled', '已取消生成', ''
            elif result == 'failed':
                self.error = self.error or '生成失败，请检查课件格式、模型配置及 PDF 排版环境。'
            self.state, self.touched = result, time.monotonic()

    async def stop(self):
        if self.state in TERMINAL or not self.task:
            return
        self.state = 'canceling'
        while not self.proc and not self.task.done():
            await asyncio.sleep(.05)
        if self.proc and self.proc.returncode is None:
            if os.name == 'nt':
                await asyncio.to_thread(subprocess.run, ['taskkill.exe', '/T', '/F', '/PID', str(self.proc.pid)],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(self.proc.pid, signal.SIGKILL)
        await self.task

    async def clean(self):
        await self.stop()
        await asyncio.to_thread(shutil.rmtree, self.root, ignore_errors=True)


def make_app(port):
    endpoint, model = service()
    host = f'127.0.0.1:{port}'
    origin = 'http://' + host
    jobs = {}

    @web.middleware
    async def guard(request, handler):
        if request.host != host or request.headers.get('Origin', origin) != origin:
            raise web.HTTPForbidden()
        if request.path.startswith('/api/') and request.headers.get('X-Renector') != '1':
            raise web.HTTPForbidden()
        try:
            response = await handler(request)
        except web.HTTPException as exc:
            response = web.json_response({'error': exc.text}, status=exc.status)
        response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                                 'Referrer-Policy': 'no-referrer', 'Cross-Origin-Resource-Policy': 'same-origin',
                                 'Content-Security-Policy': "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
                                                            "base-uri 'none'; form-action 'none'; img-src 'self' data:"})
        return response

    app = web.Application(middlewares=[guard], client_max_size=LIMIT + 1)
    routes = web.RouteTableDef()

    @routes.get('/')
    @routes.get('/{file:app.js|style.css|books.svg|logo.svg}')
    async def static(request):
        return web.FileResponse(HERE / request.match_info.get('file', 'index.html'))

    @routes.get('/api/config')
    async def config(request):
        return web.json_response({'endpoint': endpoint, 'model': model, 'installed': EXE.is_file(), 'teaching': True})

    def current(request):
        job = jobs.get(request.match_info['id'])
        if not job:
            raise web.HTTPNotFound(text='任务已过期，请重新选择课件。')
        return job

    def ensure_free():
        if any(j.state not in TERMINAL for j in jobs.values()):
            raise web.HTTPConflict(text='已有课件正在处理，请在原标签页查看或取消。')

    @routes.post('/api/jobs')
    async def upload(request):
        if not EXE.is_file():
            raise web.HTTPServiceUnavailable(text='未找到精研版生成器，请先编译 Release。')
        if not request.content_length or request.content_length > LIMIT or request.headers.get('Content-Encoding'):
            raise web.HTTPBadRequest(text='仅支持 100 MB 以内的非空 PPTX 文件。')
        ensure_free()
        # 旧标签页仍可能仅提交 refine，重试时沿用创建任务时的模式。
        mode = 'teaching' if 'teaching' in request.query else 'refine'
        settings = {k: request.query.get(k) == '1' for k in (mode, 'review')}
        job = Job(settings, course_title(request.headers.get('X-Renector-Name')))
        jobs[job.id] = job
        try:
            async with asyncio.timeout(120):
                with job.source.open('xb') as out:
                    async for chunk in request.content.iter_chunked(256 * 1024):
                        out.write(chunk)
            await asyncio.to_thread(check_deck, job.source)
        except (ValueError, OSError, asyncio.TimeoutError, asyncio.CancelledError) as exc:
            jobs.pop(job.id, None)
            await job.clean()
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise web.HTTPBadRequest(text=str(exc) if isinstance(exc, ValueError) else '接收课件失败，请重试。')
        job.start()
        return web.json_response(job.snapshot())

    @routes.get('/api/jobs/{id}')
    async def status(request):
        return web.json_response(current(request).snapshot())

    @routes.post('/api/jobs/{id}/{action:authorize|cancel|retry|delete}')
    async def action(request):
        job, name = current(request), request.match_info['action']
        if name == 'authorize':
            if not request.content_length or request.content_length > 4096 or request.headers.get('Content-Encoding'):
                raise web.HTTPBadRequest(text='请输入有效的 API Key。')
            key = await request.read()
            if not re.fullmatch(rb'[!-~]{1,4096}', key):
                raise web.HTTPBadRequest(text='密钥格式不正确，请检查空格或换行。')
            if job.state != 'ready' or job.proc.returncode is not None:
                raise web.HTTPConflict(text='当前任务不需要密钥。')
            job.state, job.detail = 'running', '正在请求文字模型'
            job.proc.stdin.write(key + b'\n')
            del key
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                await job.proc.stdin.drain()
            job.proc.stdin.close()
        elif name == 'retry':
            if job.state not in ('failed', 'canceled'):
                raise web.HTTPConflict(text='当前任务无法重试。')
            ensure_free()
            job.proc = None
            job.start()
        elif name == 'delete':
            if job.state not in TERMINAL:
                raise web.HTTPConflict(text='请先取消当前任务。')
            jobs.pop(job.id, None)
            await job.clean()
            return web.json_response({})
        else:
            await job.stop()
        return web.json_response(job.snapshot())

    @routes.get('/api/jobs/{id}/files/{kind:pdf|review}')
    async def download(request):
        job = current(request)
        path = job.downloads.get(request.match_info['kind'])
        if job.state != 'done' or not path or not path.is_file():
            raise web.HTTPNotFound(text='结果暂不可用。')
        job.touched = time.monotonic()
        return web.FileResponse(path, headers={'Content-Disposition': "attachment; filename*=UTF-8''" + quote(path.name)})

    async def cleanup(app):
        async def expire():
            while True:
                await asyncio.sleep(30)
                for job in list(jobs.values()):
                    age = time.monotonic() - job.touched
                    if job.state == 'ready' and age > 600:
                        await job.stop()
                    if job.state in TERMINAL and age > EXPIRY:
                        jobs.pop(job.id, None)
                        await job.clean()
        timer = asyncio.create_task(expire())
        yield
        timer.cancel()
        await asyncio.gather(timer, return_exceptions=True)
        await asyncio.gather(*(j.clean() for j in jobs.values()))

    app.cleanup_ctx.append(cleanup)
    app.add_routes(routes)
    return app


def running_config(port):
    connection = HTTPConnection('127.0.0.1', port, timeout=1)
    try:
        connection.request('GET', '/api/config', headers={'X-Renector': '1'})
        response = connection.getresponse()
        if response.status == 200:
            data = json.loads(response.read(4096))
            if isinstance(data, dict) and {'endpoint', 'model', 'installed'} <= data.keys():
                return data
    except (OSError, ValueError, HTTPException, TypeError):
        return None
    finally:
        connection.close()
    return None


def launch_target(port):
    # 旧服务仍持有内存任务，升级期间保留原下载链接。
    current = running_config(port)
    if port == 8765 and current and not current.get('teaching'):
        port = 8766
        current = running_config(port)
    return port, bool(current and current.get('teaching'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Renéctor 本地精研工作台')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--open', action='store_true')
    args = parser.parse_args()
    if args.open:
        args.port, reuse = launch_target(args.port)
    url = f'http://127.0.0.1:{args.port}/'
    if args.open and reuse:
        webbrowser.open(url)
        raise SystemExit(0)

    def started(message):
        print(f'Renector: {url}  (Ctrl+C to stop)', flush=True)
        if args.open:
            webbrowser.open(url)
    web.run_app(make_app(args.port), host='127.0.0.1', port=args.port, access_log=None, print=started)
