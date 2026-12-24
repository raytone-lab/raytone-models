const assert = require('node:assert/strict');
const {resolve} = require('node:path');
const {test} = require('node:test');
const {chromium} = require('playwright');

test('Quick start mirrors shutdown without a percentage or timer', async context => {
  const {mapBox} = await import('../../mobile/dev/map-box.mjs');
  const routes = mapBox({device:'test', models:[], recipes:[], instances:[], nativeScenes:[
    {id:'daily',parts:[['qwen4-35b-a3b','chat','sglang',88.9]]},
    {id:'media',parts:[['z-image-turbo','image','comfyui',24],['pi-h3','video','comfyui',65]]}],
    memory:{available:64,total:120}}, 'localhost');
  const state = {...routes['/api/state'], desktopLinked:true, sceneLoad:null,scenePreview:null};
  const commands=[];
  const web = resolve(__dirname, '../../mobile/web');
  const browser = await chromium.launch();
  context.after(() => browser.close());
  const page = await browser.newPage({viewport:{width:360,height:780}, isMobile:true});
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => {
    const path = new URL(route.request().url()).pathname;
    if(path==='/api/desktop'){
      commands.push(route.request().postDataJSON());
      return route.fulfill({json:{}});
    }
    if (path === '/remote') return route.fulfill({path:resolve(web,'remote.html')});
    if (path.startsWith('/assets/')) return route.fulfill({path:resolve(web,decodeURIComponent(path.slice(8)))});
    if (path === '/api/state') return route.fulfill({json:state});
    if (routes[path]) return route.fulfill({json:routes[path]});
    return route.abort();
  });
  let socket;
  await page.routeWebSocket('**/ws/state', connection => { socket = connection; });
  await page.goto('http://localhost/remote#recipes');
  await page.locator('#connected.online').waitFor();
  const daily=page.locator('[data-group="daily"]');
  const banner=await page.locator('#profile-name').innerText();
  await daily.locator('.scene-inspect').click();
  await page.locator('#scene-parts .parts-row').waitFor();
  assert.match(await page.locator('#scene-parts').innerText(),/sglang/);
  assert.equal(await daily.getByRole('switch').getAttribute('aria-checked'),'false');
  assert.equal(await page.locator('#profile-name').innerText(),banner);
  assert.deepEqual(commands.at(-1),{op:'page',page:'recipes',scenePreview:'daily'});
  socket.send(JSON.stringify({...state,scenePreview:'media'}));
  await page.locator('#scene-parts .parts-row').nth(1).waitFor();
  assert.match(await page.locator('#scene-parts').innerText(),/pi-h3/);
  const meters=page.locator('#scene-parts .parts-meter');
  assert.equal(await meters.first().getAttribute('aria-label'),'占预计内存 27.0%');
  assert.equal(await meters.last().getAttribute('aria-label'),'占预计内存 73.0%');
  const colors=await meters.evaluateAll(items=>items.map(item=>getComputedStyle(item,'::before').backgroundImage));
  assert.notEqual(colors[0],colors[1]);
  assert.equal(commands.some(command=>command.op==='scene'),false);
  const send = sceneLoad => socket.send(JSON.stringify({...state, sceneLoad}));
  const load = {id:'all', elapsed:21, progress:0.875};
  const output = page.locator('.load-line output');
  const status = page.locator('[data-group="all"] .scene-stopping');
  send({...load,stop:true});
  await status.waitFor();
  assert.equal(await status.innerText(), '关闭中');
  assert.equal(await output.innerText(), '关闭中');
  assert.equal(await page.locator('.scene-clock, .pending .toggle-track:visible').count(), 0);
  assert.equal(await page.locator('#scene-list .scene-stopping').count(), 1);
  send({...load,stop:false});
  await page.locator('.scene-clock').waitFor();
  assert.equal(await output.innerText(), '87%');
  assert.equal(await status.count(), 0);
  send({...load,stopping:true});
  await status.waitFor();
  assert.equal(await output.innerText(), '关闭中');
  send(null);
  await status.waitFor({state:'detached'});
  assert.equal(await page.locator('.pending, .load-line, .scene-clock').count(), 0);
  assert.equal(await page.locator('#scene-list .toggle-track:visible').count(), 5);
  assert.deepEqual(errors, []);
});
