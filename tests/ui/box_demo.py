"""Loopback-only bridge for the Box project's offline console."""
import os
import uuid

from aiohttp import ClientSession, WSMsgType, web


ORIGIN = 'http://127.0.0.1:4181'
BOX = 'http://127.0.0.1:4180'
CHAT = 'http://127.0.0.1:18761'
TOKEN = os.environ['RAYTONE_CHAT_TOKEN']
AUTH = {'Authorization': 'Bearer ' + TOKEN}


def project(fixture, state):
    current = state['current']
    messages = current['messages']
    reply = messages[-1] if messages else {}
    scene = 'chat' if current['mode'] == 'text' else 'video'
    return dict(fixture, chat=state, chatCommands=True, busy=state['busy'], scene=scene,
                prompt=messages[-2]['content'] if messages else '', text=reply.get('content', ''),
                phase='正在生成' if state['busy'] else '',
                media='/media/' + reply['artifact_id'] if 'artifact_id' in reply else '')


async def handle(request):
    if 'http://' + request.host != ORIGIN or request.headers.get('Origin', ORIGIN) != ORIGIN:
        raise web.HTTPForbidden()
    path = request.path
    client = request.app[CLIENT]
    fixture = request.app[FIXTURE]
    if path == '/api/chat/commands':
        if request.method != 'POST' or request.headers.get('Origin') != ORIGIN:
            raise web.HTTPForbidden()
        async with client.post(CHAT + path, headers=AUTH, json=await request.json()) as result:
            return web.Response(status=result.status, body=await result.read(), content_type='application/json',
                                headers={'Cache-Control': 'no-store'})
    if path == '/ws/state':
        socket = web.WebSocketResponse(heartbeat=15)
        async with client.ws_connect(CHAT + '/ws/chat') as upstream:
            await upstream.send_json({'token': TOKEN})
            await socket.prepare(request)
            async def forward():
                async for event in upstream:
                    if event.type == WSMsgType.TEXT:
                        await socket.send_json(project(fixture, event.json()))
                await socket.close()
            task = asyncio.create_task(forward())
            try:
                async for message in socket:
                    break
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            return socket
    if path in ('/api/state', '/api/action', '/api/result/chat', '/api/result/video'):
        async with client.get(CHAT + '/api/chat/state', headers=AUTH) as response:
            state = await response.json()
        data = project(fixture, state)
        if path != '/api/action':
            return web.json_response(data if path == '/api/state' or path.endswith('/' + data['scene']) else {},
                                     headers={'Cache-Control': 'no-store'})
        if request.method != 'POST' or request.headers.get('Origin') != ORIGIN:
            raise web.HTTPForbidden()
        action = await request.json()
        if action.get('action') != 'scene' or action.get('scene') not in ('chat', 'video'):
            raise web.HTTPBadRequest(text='离线联调仅支持问答和视频生成')
        if action['scene'] != data['scene']:
            raise web.HTTPConflict(text='请先在桌面切换到对应的对话模式')
        command = dict(op='send', version=state['version'], session_id=state['current']['id'],
                       content=action.get('prompt'), request_id=uuid.uuid4().hex)
        async with client.post(CHAT + '/api/chat/commands', headers=AUTH, json=command) as result:
            if result.status != 200:
                raise web.HTTPConflict(text='请确认生成已完成并刷新会话')
            return web.json_response({})
    if path.startswith('/media/'):
        key = uuid.UUID(hex=path[7:]).hex
        headers = AUTH.copy()
        if 'Range' in request.headers:
            headers['Range'] = request.headers['Range']
        async with client.get(CHAT + '/api/chat/artifacts/' + key, headers=headers) as result:
            return web.Response(status=result.status, body=await result.read(), headers={
                name: result.headers[name] for name in ('Content-Type', 'Accept-Ranges', 'Content-Range', 'Cache-Control')
                if name in result.headers})
    if not (path.startswith('/assets/') or path in ('/', '/remote', '/api/account', '/api/models', '/api/history', '/api/plans')):
        raise web.HTTPNotFound()
    async with client.get(BOX + request.raw_path, allow_redirects=False) as result:
        return web.Response(status=result.status, body=await result.read(), headers={
            'Content-Type': result.headers.get('Content-Type', 'text/plain'),
            'Content-Security-Policy': "default-src 'self'; connect-src 'self' ws://127.0.0.1:4181; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"})


CLIENT = web.AppKey('client', ClientSession)
FIXTURE = web.AppKey('fixture', dict)


async def connect(app):
    async with ClientSession() as client:
        async with client.get(BOX + '/api/state', allow_redirects=False) as response:
            fixture = await response.json()
            if fixture.get('offlinePreview') is not True:
                raise RuntimeError('Offline Box console required')
        app[CLIENT] = client
        app[FIXTURE] = fixture
        yield


if __name__ == '__main__':
    import asyncio
    app = web.Application(client_max_size=65536)
    app.cleanup_ctx.append(connect)
    app.router.add_route('*', '/{path:.*}', handle)
    web.run_app(app, host='127.0.0.1', port=4181, access_log=None)
