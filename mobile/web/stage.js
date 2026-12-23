import { $, watch, renderResult } from './common.js';
const response = await fetch('/api/invite');
if (response.ok) {
  const info = await response.json();
  $('address').textContent =
    info.url + (info.pin ? '　配对码 ' + info.pin : '');
} else $('invite').hidden = true;
watch(
  (s) => {
    $('invite').hidden = !response.ok || !!(s.busy || s.text || s.media);
    $('title').textContent =
      s.busy || s.text || s.media ? s.title || '场景舞台' : '手机遥控';
    $('status').textContent = [
      s.error || s.phase,
      '可用内存 ' + Math.floor(s.memory.available) + ' GiB',
    ]
      .filter(Boolean)
      .join('　·　');
    renderResult($('output'), s.busy && s.media ? {} : s);
  },
  (online) => {
    if (!online) $('status').textContent = '设备重连中…';
  },
);
