import RFB from '/novnc/core/rfb.js';
import { $, api, handle } from './common.js';
let rfb;
export function disconnect() {
  if (rfb) {
    rfb.disconnect();
    rfb = null;
  }
}
export async function connect() {
  disconnect();
  const current = new RFB(
    $('screen'),
    (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/desktop',
  );
  rfb = current;
  current.scaleViewport = true;
  current.resizeSession = false;
  current.qualityLevel = 5;
  $('vnc-state').textContent = '正在连接桌面…';
  current.addEventListener('connect', () => {
    if (current === rfb)
      $('vnc-state').textContent = '已连接 · 轻点点击，双指滑动滚屏';
  });
  current.addEventListener('disconnect', () => {
    if (current === rfb) $('vnc-state').textContent = '桌面已断开，可重新连接';
  });
}
$('reconnect').onclick = handle(connect);
$('expand').onclick = handle(async () => {
  if ($('screen').requestFullscreen) await $('screen').requestFullscreen();
  else $('screen').classList.toggle('expanded');
});
for (const button of document.querySelectorAll('[data-key]'))
  button.onclick = () =>
    rfb?.sendKey(
      { Escape: 0xff1b, BackSpace: 0xff08, Return: 0xff0d }[button.dataset.key],
    );
$('keyboard').onsubmit = handle(async (e) => {
  e.preventDefault();
  await api('/api/type', { text: $('type').value });
  $('type').value = '';
});
