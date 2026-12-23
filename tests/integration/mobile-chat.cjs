const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const {execFileSync} = require('node:child_process');
const {chromium} = require('playwright');
const {test} = require('node:test');

const web = resolve(__dirname, '../../mobile/web');

test('native H5 draft selection and video control round trip', async context => {
  const browser = await chromium.launch();
  context.after(() => browser.close());
  const page = await browser.newPage({viewport:{width:390, height:844}, isMobile:true});
  page.setDefaultTimeout(5000);
  const commands = [];
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const video = execFileSync('ffmpeg', ['-loglevel','error','-f','lavfi','-i','color=size=160x90:duration=8',
    '-c:v','libvpx','-f','webm','pipe:1']);
  await page.route('**/*', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/') {
      const html = readFileSync(resolve(web, 'remote.html'), 'utf8').replace(/<script .*?<\/script>/g, '');
      return route.fulfill({contentType:'text/html', body:html});
    }
    if (path === '/api/chat/commands') {
      commands.push(route.request().postDataJSON());
      return route.fulfill({json:{}});
    }
    if (path === '/media/clip') return route.fulfill({contentType:'video/webm', body:video});
    if (path.startsWith('/assets/')) return route.fulfill({path:resolve(web, decodeURIComponent(path.slice(8)))});
    return route.abort();
  });
  await page.goto('http://localhost/');
  await page.evaluate(async () => {
    const {showConversation} = await import('/assets/conversation.js');
    document.body.append(document.querySelector('#composer'), document.querySelector('#history-items'));
    const snapshot = {epoch:'device', seq:1, version:1, native:true, busy:false, playback:null,
      current:{id:'test', mode:'text', messages:[], options:{}}, models:{text:[],video:[]}};
    window.refresh = update => showConversation({...snapshot, seq:++snapshot.seq, ...update});
    window.refresh();
  });
  const field = page.locator('#question');
  await field.fill('你好大屏');
  await field.evaluate(input => input.setSelectionRange(1,3,'backward'));
  await page.waitForTimeout(200);
  assert.equal(commands.at(-1).content, '你好大屏');
  assert.equal(commands.at(-1).selectionStart, 1);
  assert.equal(commands.at(-1).selectionEnd, 3);
  assert.equal(commands.at(-1).selectionDirection, 'backward');
  await field.evaluate(input => input.setSelectionRange(2,2));
  await page.waitForTimeout(180);
  assert.equal(commands.at(-1).selectionStart, 2);
  const before = commands.length;
  await field.evaluate(input => {
    input.dispatchEvent(new CompositionEvent('compositionstart'));
    input.value = '正在输入';
    input.dispatchEvent(new InputEvent('input', {isComposing:true}));
  });
  await page.waitForTimeout(140);
  assert.equal(commands.length, before);
  await field.evaluate(input => input.dispatchEvent(new CompositionEvent('compositionend')));
  await page.waitForTimeout(180);
  assert.equal(commands.at(-1).content, '正在输入');
  await page.evaluate(() => {
    const current = {id:'video',mode:'video',options:{size:'480p',seconds:5},messages:[
      {role:'assistant',status:'completed',artifact_id:'clip',options:{size:'480p',seconds:5}}]};
    window.playback = playback => window.refresh({current,playback});
    window.playback(null);
  });
  const player = page.locator('#history-items video');
  await player.evaluate(media => media.play());
  await page.waitForTimeout(180);
  assert.equal(commands.at(-1).op, 'playback');
  assert.equal(commands.at(-1).artifact_id, 'clip');
  assert.equal(commands.at(-1).playing, true);
  await player.evaluate(media => media.pause());
  await page.waitForTimeout(180);
  assert.equal(commands.at(-1).playing, false);
  const count = commands.length;
  await page.evaluate(() => window.playback({writer:'desktop',request_id:'remote-1',artifact_id:'clip',playing:false,position_ms:1500,at_ms:Date.now()}));
  await page.waitForTimeout(300);
  assert.ok(Math.abs(await player.evaluate(media => media.currentTime) - 1.5) < .1);
  assert.equal(commands.length, count);
  assert.deepEqual(errors, []);
});
