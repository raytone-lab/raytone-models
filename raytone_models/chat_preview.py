"""Loopback desktop/H5 contract simulator. No connection to a model router."""
import asyncio
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid

from aiohttp import web, WSMsgType


PREFIX = '/api/chat'
MODELS = {'text': ['inkling2-mini', 'DeepSeek-R1-Distill-7B'], 'video': ['pi-h3']}
OPTIONS = {'size': ['480p', '768p'], 'seconds': [5, 10], 'steps': [2, 4]}


class Invalid(Exception):
    def __init__(self, code, status=400):
        self.code = code
        self.status = status


def text(data, field, limit=100):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise Invalid('invalid_' + field)
    return value.strip()


def new_session(mode):
    if mode not in ('text', 'video'):
        raise Invalid('invalid_mode')
    return dict(id=uuid.uuid4().hex, mode=mode, model=MODELS[mode][0], messages=[],
                options={key: values[0] for key, values in OPTIONS.items()} if mode == 'video' else {})


def context(messages):
    history = []
    for index in range(0, len(messages), 2):
        pair = messages[index:index + 2]
        if len(pair) == 1 or pair[-1]['status'] == 'completed':
            history.extend(dict(role=item['role'], content=item['content']) for item in pair)
    return history


async def mock_generate(session, publish, output):
    if session['mode'] == 'text':
        history = context(session['messages'][:-1])
        answer = '联调模拟 · 第 %d 轮：%s' % ((len(history) + 1) // 2, history[-1]['content'][:160])
        if len(history) > 1:
            answer += '。首轮问题：' + history[0]['content'][:80]
        for end in range(2, len(answer) + 2, 2):
            await asyncio.sleep(.09)
            publish(answer[:end])
        return
    for seconds in range(1, 4):
        await asyncio.sleep(1)
        publish(f'正在生成 · {seconds} s')
    options = session['options']
    size = '854x480' if options['size'] == '480p' else '1366x768'
    process = await asyncio.create_subprocess_exec(
        'ffmpeg', '-nostdin', '-loglevel', 'error', '-f', 'lavfi', '-i', f'testsrc2=size={size}:rate=12',
        '-t', str(options['seconds']), '-c:v', 'libx264', '-preset', 'ultrafast', '-movflags', '+faststart', str(output))
    try:
        if await asyncio.wait_for(process.wait(), 30):
            raise RuntimeError('fixture encoder failed')
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


class Workspace:
    def __init__(self, directory, generate=mock_generate):
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.generate = generate
        self.db = sqlite3.connect(self.directory / 'preview.sqlite')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, modified INTEGER, data TEXT);
            CREATE TABLE IF NOT EXISTS workspace(id INTEGER PRIMARY KEY, data TEXT);
            CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, digest TEXT, result TEXT);
            CREATE TABLE IF NOT EXISTS artifacts(id TEXT PRIMARY KEY);
        ''')
        self.worker = None
        self.changed = asyncio.Event()
        self.epoch = uuid.uuid4().hex
        self.seq = 0
        self.drafts = {}
        self.playback = None
        self.live_order = {}
        stored = self.db.execute('SELECT data FROM workspace WHERE id=1').fetchone()
        if stored:
            state = json.loads(stored[0])
            self.version = state['version']
            self.keys = state['keys']
            self.current = self.read(state['active'])
            if self.running:
                self.finish('interrupted')
        else:
            self.version = 0
            self.current = new_session('text')
            self.keys = {'text': self.current['id']}
            with self.db:
                self.save()

    @property
    def running(self):
        messages = self.current['messages']
        return bool(messages and messages[-1]['status'] == 'running')

    def read(self, key):
        row = self.db.execute('SELECT data FROM sessions WHERE id=?', (key,)).fetchone()
        if not row:
            raise Invalid('session_not_found', 404)
        return json.loads(row[0])

    def save(self):
        key = self.current['id']
        self.db.execute('INSERT OR REPLACE INTO sessions VALUES (?,?,?)',
                        (key, int(time.time() * 1000), json.dumps(self.current)))
        state = dict(version=self.version, keys=self.keys, active=key)
        self.db.execute('INSERT OR REPLACE INTO workspace VALUES (1,?)', (json.dumps(state),))

    def notify(self):
        self.seq += 1
        self.changed.set()
        self.changed = asyncio.Event()

    def snapshot(self):
        entries = [dict(id=key, modified=modified, mode=mode, title=title[:100])
                   for key, modified, mode, title in self.db.execute('''
                       SELECT id, modified, json_extract(data,'$.mode'), json_extract(data,'$.messages[0].content')
                       FROM sessions WHERE json_array_length(data,'$.messages')>0 ORDER BY modified DESC''')]
        return dict(epoch=self.epoch, seq=self.seq, version=self.version, current=self.current,
                    draft=self.drafts.get(self.current['id'], ''), playback=self.playback,
                    sessions=entries, models=MODELS, options=OPTIONS, busy=self.running)

    def live(self, data, request_id):
        session = self.current['id']
        if data.get('session_id') != session or data.get('version') != self.version or data.get('epoch') != self.epoch:
            raise Invalid('stale_version', 409)
        writer = text(data, 'writer')
        key = (writer, data['op'])
        order = data.get('order')
        if type(order) is not int or order < 1:
            raise Invalid('invalid_order')
        receipt = dict(request_id=request_id, version=self.version, session_id=session)
        if order <= self.live_order.get(key, 0):
            return receipt
        if data['op'] == 'draft':
            content = data.get('content')
            if not isinstance(content, str) or len(content) > 12000:
                raise Invalid('invalid_content')
            self.drafts[session] = content
        else:
            artifact = text(data, 'artifact_id')
            position = data.get('position_ms')
            if not any(row.get('artifact_id') == artifact for row in self.current['messages']):
                raise Invalid('unknown_artifact', 404)
            if type(position) is not int or not 0 <= position <= 86400000 or type(data.get('playing')) is not bool:
                raise Invalid('invalid_playback')
            self.playback = dict(artifact_id=artifact, position_ms=position, playing=data['playing'],
                                 writer=writer, at_ms=int(time.time()*1000), request_id=request_id)
        self.live_order[key] = order
        self.notify()
        return receipt

    def command(self, data):
        request_id = text(data, 'request_id')
        if data.get('op') in ('draft', 'playback'):
            return self.live(data, request_id)
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        receipt = self.db.execute('SELECT digest,result FROM receipts WHERE id=?', (request_id,)).fetchone()
        if receipt:
            if receipt[0] != digest:
                raise Invalid('request_id_reused', 409)
            return json.loads(receipt[1])
        if data.get('version') != self.version:
            raise Invalid('stale_version', 409)
        operation = data.get('op')
        if self.running and operation != 'stop':
            raise Invalid('busy', 409)
        previous, keys, version = self.current, self.keys.copy(), self.version
        self.current = json.loads(json.dumps(previous))
        try:
            with self.db:
                self.apply(operation, data)
                self.version += 1
                self.save()
                result = dict(session_id=self.current['id'], version=self.version, request_id=request_id)
                if operation in ('send', 'stop'):
                    result['task_id'] = self.current['messages'][-1]['task_id']
                self.db.execute('INSERT INTO receipts VALUES (?,?,?)', (request_id, digest, json.dumps(result)))
        except Exception:
            self.current, self.keys, self.version = previous, keys, version
            raise
        if previous['id'] != self.current['id']:
            self.playback = None
        if operation == 'delete':
            self.drafts.pop(data['session_id'], None)
        if operation == 'send':
            self.drafts.pop(self.current['id'], None)
            self.worker = asyncio.create_task(self.run(self.current))
        elif operation == 'stop':
            self.worker.cancel()
        self.notify()
        return result

    def apply(self, operation, data):
        current = self.current
        messages = current['messages']
        if operation in ('new', 'mode', 'select', 'delete'):
            if operation == 'delete':
                key = text(data, 'session_id')
                mode = self.read(key)['mode']
                self.db.execute('DELETE FROM sessions WHERE id=?', (key,))
                if self.keys.get(mode) == key:
                    self.keys.pop(mode)
                if key != current['id']:
                    return
                self.current = new_session(mode)
            elif operation == 'select':
                self.current = self.read(text(data, 'session_id'))
            else:
                mode = text(data, 'mode')
                key = self.keys.get(mode)
                self.current = self.read(key) if operation == 'mode' and key else new_session(mode)
            mode = self.current['mode']
            self.keys[mode] = self.current['id']
            if not messages and current['mode'] == mode and current['id'] != self.current['id']:
                self.db.execute('DELETE FROM sessions WHERE id=?', (current['id'],))
            return
        if data.get('session_id') != current['id']:
            raise Invalid('not_active', 409)
        if operation == 'stop':
            if not self.running or data.get('task_id') != messages[-1]['task_id']:
                raise Invalid('not_running', 409)
            messages[-1].update(status='cancelled', content='已停止')
        elif operation == 'configure':
            model = data.get('model', current['model'])
            options = data.get('options', current['options'])
            if model not in MODELS[current['mode']]:
                raise Invalid('invalid_model')
            if not isinstance(options, dict) or options.keys() != current['options'].keys() or any(
                    value not in OPTIONS[key] for key, value in options.items()):
                raise Invalid('invalid_options')
            current.update(model=model, options=options)
        elif operation == 'edit':
            message = next((item for item in messages if item['id'] == data.get('message_id')), None)
            if not message or current['mode'] != 'text' or message['status'] != 'completed':
                raise Invalid('not_editable')
            message.update(content=text(data, 'content', 12000), edited=True)
        elif operation == 'send':
            task = uuid.uuid4().hex
            messages.append(dict(id=uuid.uuid4().hex, role='user', content=text(data, 'content', 12000),
                                 task_id=task, status='completed'))
            messages.append(dict(id=uuid.uuid4().hex, role='assistant', content='', status='running',
                                 task_id=task, model=current['model'], options=current['options'].copy()))
        else:
            raise Invalid('invalid_op')

    def finish(self, status):
        last = self.current['messages'][-1]
        last['status'] = status
        self.version += 1
        with self.db:
            if status != 'completed':
                last['content'] = '生成失败' if status == 'failed' else '生成已中断'
            elif self.current['mode'] == 'video':
                self.db.execute('INSERT INTO artifacts VALUES (?)', (last['task_id'],))
                last.update(content='视频已生成', artifact_id=last['task_id'])
            self.save()
        self.notify()

    async def run(self, session):
        message = session['messages'][-1]
        output = self.directory / ('.' + message['task_id'] + '.mp4')

        def publish(content):
            if self.current is session:
                message['content'] = content
                self.notify()

        try:
            await self.generate(session, publish, output)
            if self.current is session:
                if session['mode'] == 'video':
                    output.replace(self.directory / (message['task_id'] + '.mp4'))
                self.finish('completed')
        except Exception:
            if self.current is session:
                self.finish('failed')
        finally:
            output.unlink(missing_ok=True)


def create_app(directory, token, generate=mock_generate):
    if len(token) < 32 or not token.isascii():
        raise ValueError('Set RAYTONE_CHAT_TOKEN to a random ASCII secret (32+ characters)')
    room = Workspace(directory, generate)
    sockets = set()

    def authorized(value):
        return isinstance(value, str) and hmac.compare_digest(value.encode(), token.encode())

    @web.middleware
    async def guard(request, handler):
        if request.host.split(':')[0] not in ('localhost', '127.0.0.1'):
            raise web.HTTPForbidden()
        origin = request.headers.get('Origin')
        if origin and origin != 'http://' + request.host:
            raise web.HTTPForbidden()
        if request.path != '/ws/chat':
            auth = request.headers.get('Authorization', '')
            if not auth.startswith('Bearer ') or not authorized(auth[7:]):
                raise web.HTTPUnauthorized()
        try:
            response = await handler(request)
        except Invalid as error:
            response = web.json_response({'error': error.code}, status=error.status)
        response.headers['Cache-Control'] = 'no-store'
        return response

    async def state(request):
        if request.query.get('after') == f'{room.epoch}:{room.seq}':
            try:
                await asyncio.wait_for(room.changed.wait(), 15)
            except asyncio.TimeoutError:
                pass
        return web.json_response(room.snapshot())

    async def command(request):
        if request.content_type != 'application/json':
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
        except ValueError:
            raise Invalid('invalid_json')
        if not isinstance(data, dict):
            raise Invalid('invalid_json')
        receipt = room.command(data)
        return web.json_response(dict(receipt=receipt, state=room.snapshot()))

    async def events(request):
        socket = web.WebSocketResponse(heartbeat=15, max_msg_size=2048)
        await socket.prepare(request)
        sockets.add(socket)
        try:
            try:
                first = await socket.receive(timeout=5)
                auth = first.json() if first.type == WSMsgType.TEXT else None
            except (ValueError, asyncio.TimeoutError):
                auth = None
            if not isinstance(auth, dict) or not authorized(auth.get('token')):
                await socket.close(code=1008)
                return socket
            reader = asyncio.create_task(socket.receive())
            try:
                while not socket.closed:
                    changed = room.changed
                    await socket.send_json(room.snapshot())
                    waiter = asyncio.create_task(changed.wait())
                    try:
                        await asyncio.wait([reader, waiter], return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        waiter.cancel()
                    if reader.done():
                        break
            finally:
                reader.cancel()
        finally:
            sockets.discard(socket)
        return socket

    async def artifact(request):
        key = request.match_info['key']
        if not room.db.execute('SELECT 1 FROM artifacts WHERE id=?', (key,)).fetchone():
            raise web.HTTPNotFound()
        return web.FileResponse(room.directory / (key + '.mp4'))

    async def shutdown(app):
        for socket in list(sockets):
            await socket.close(code=1001)
        if room.worker:
            room.worker.cancel()
            await asyncio.gather(room.worker, return_exceptions=True)
        room.notify()

    async def cleanup(app):
        room.db.close()

    app = web.Application(middlewares=[guard], client_max_size=128 * 1024)
    app.router.add_get(PREFIX + '/state', state)
    app.router.add_post(PREFIX + '/commands', command)
    app.router.add_get(PREFIX + '/artifacts/{key}', artifact)
    app.router.add_get('/ws/chat', events)
    app.on_shutdown.append(shutdown)
    app.on_cleanup.append(cleanup)
    return app


if __name__ == '__main__':
    os.umask(0o077)
    directory = Path(os.environ.get('RAYTONE_CHAT_DIR', Path.home() / '.local/state/raytone-chat-preview'))
    web.run_app(create_app(directory, os.environ.get('RAYTONE_CHAT_TOKEN', '')),
                host='127.0.0.1', port=18761, access_log=None)
