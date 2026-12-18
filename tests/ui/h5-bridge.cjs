const { chromium } = require('playwright');
const { createInterface } = require('node:readline');
const { once } = require('node:events');
const assert = require('node:assert/strict');

const box = 'http://127.0.0.1:18761/api/chat';
const mobile = 'http://127.0.0.1:4180';
const token = process.env.RAYTONE_CHAT_TOKEN;
const headers = { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' };
const commands = createInterface({ input: process.stdin });
const sockets = new Set();

function project(state, fixture) {
  const current = state.current;
  const reply = current.messages.at(-1);
  return {
    ...fixture, busy: state.busy, scene: current.mode === 'text' ? 'chat' : 'video',
    prompt: current.messages.at(-2)?.content || '', text: reply?.content || '',
    phase: state.busy ? '正在生成' : '',
    media: reply?.artifact_id ? `/media/${reply.artifact_id}` : '',
  };
}

async function run(browser) {
  const fixture = await (await fetch(mobile + '/api/state', {redirect:'error'})).json();
  assert.equal(fixture.offlinePreview, true);
  const page = await browser.newPage({viewport:{width:390,height:844}, isMobile:true, serviceWorkers:'block'});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  let state = await (await fetch(box + '/state', {headers})).json();
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== mobile) return route.abort();
    if (url.pathname === '/api/action') {
      const action = route.request().postDataJSON();
      assert.equal(action.action, 'scene');
      assert.equal(action.scene, project(state, fixture).scene);
      const response = await fetch(box + '/commands', {method:'POST', headers, body:JSON.stringify({
        op:'send', session_id:state.current.id, version:state.version,
        request_id:crypto.randomUUID(), content:action.prompt,
      })});
      assert.equal(response.status, 200);
      const result = await response.json();
      if (result.state.seq >= state.seq) state = result.state;
      return route.fulfill({json:{}});
    }
    if (url.pathname === '/api/state') return route.fulfill({json:project(state, fixture)});
    if (url.pathname.startsWith('/api/result/')) {
      const result = project(state, fixture);
      return route.fulfill({json:url.pathname.endsWith('/' + result.scene) ? result : {}});
    }
    if (/^\/media\/[a-f0-9]{32}$/.test(url.pathname)) {
      const response = await route.fetch({url:box + '/artifacts/' + url.pathname.split('/').pop(), headers});
      return route.fulfill({response});
    }
    return route.continue();
  });
  await page.routeWebSocket('**/*', socket => {
    assert.equal(socket.url(), 'ws://127.0.0.1:4180/ws/state');
    const upstream = new WebSocket('ws://127.0.0.1:18761/ws/chat');
    sockets.add(upstream);
    upstream.onclose = () => sockets.delete(upstream);
    upstream.onopen = () => upstream.send(JSON.stringify({token}));
    upstream.onmessage = event => {
      state = JSON.parse(event.data);
      socket.send(JSON.stringify(project(state, fixture)));
    };
    socket.onClose(() => upstream.close());
  });
  page.setDefaultTimeout(8000);
  await page.goto(mobile + '/remote#play/chat');
  await page.locator('#prompt').waitFor();
  console.log('ready');
  await once(commands, 'line');
  await page.locator('#result').getByText(/桌面提问/).first().waitFor();
  await page.locator('#prompt').fill('手机追问');
  await page.locator('#send').click();
  await page.locator('#result').getByText(/第 2 轮.*手机追问.*桌面提问/).first().waitFor();
  console.log('context');
  await page.locator('#prompt').fill('测试跨端停止'.repeat(10));
  await page.locator('#send').click();
  await page.locator('#result').getByText(/第 3 轮/).first().waitFor();
  console.log('stream');
  await page.locator('#result').getByText('已停止').first().waitFor();
  console.log('stopped');
  await once(commands, 'line');
  await page.goto(mobile + '/remote#play/video');
  await page.locator('#prompt').fill('海边日出');
  await page.locator('#send').click();
  await page.locator('#result video').waitFor({timeout:18000});
  await page.waitForFunction(() => document.querySelector('#result video')?.readyState >= 1);
  assert.deepEqual(errors, []);
  const source = await page.locator('#result video').evaluate(video => video.currentSrc);
  assert.equal(source, mobile + '/media/' + state.current.messages.at(-1).artifact_id);
  console.log('video');
}

(async () => {
  const browser = await chromium.launch();
  try { await run(browser); } finally {
    for (const socket of sockets) socket.close();
    commands.close();
    process.stdin.destroy();
    await browser.close();
  }
})().catch(error => {console.error(error);process.exitCode = 1;});
