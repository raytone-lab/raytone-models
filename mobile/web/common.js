export const $ = (id) => document.getElementById(id);
export async function api(path, data) {
  const response = await fetch(
    path,
    data === undefined
      ? {}
      : data instanceof Blob
        ? { method: 'POST', body: data, redirect: 'error' }
        : {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
          },
  );
  if (!response.ok) {
    if (response.status === 401)
      window.dispatchEvent(new Event('session-check'));
    throw new Error((await response.text()) || '请求失败 ' + response.status);
  }
  return response.json();
}
let noticeTimer;
export function notice(error) {
  clearTimeout(noticeTimer);
  $('notice').textContent = error?.message || error || '';
  const length = $('notice').textContent.length;
  if (length) noticeTimer = setTimeout(() => notice(''), Math.min(9000, Math.max(3000, length * 120)));
}
export const handle = (work) => async (event) => {
  try {
    notice('');
    await work(event);
  } catch (error) {
    notice(error);
  }
};
export function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
export function row(label, sub, handler) {
  const button = el('button', undefined, 'menu'),
    span = el('span');
  span.append(el('b', label), el('small', sub));
  button.append(span, el('i', '›'));
  button.onclick = handle(handler);
  return button;
}
export function spec(dl, entries) {
  dl.replaceChildren(
    ...entries.flatMap(([label, value]) => [el('dt', label), el('dd', value)]),
  );
}
export function copyField(label, value, multiline = false) {
  const group = el('div', undefined, 'copy-field');
  const input = el(multiline ? 'textarea' : 'input');
  input.readOnly = true;
  input.value = value;
  input.setAttribute('aria-label', label);
  input.onclick = () => input.select();
  if (multiline) input.rows = 4;
  const copy = el('button', '复制');
  copy.type = 'button';
  copy.setAttribute('aria-label', '复制' + label);
  copy.onclick = handle(async () => {
    try {
      await navigator.clipboard.writeText(value);
      notice('已复制' + label);
    } catch {
      input.focus();
      input.select();
      notice('已选中内容，请长按复制。');
    }
  });
  group.append(el('b', label), input, copy);
  return group;
}
export function renderResult(container, state) {
  if (container.dataset.media !== (state.media || '')) {
    container.replaceChildren();
    container.dataset.media = state.media || '';
    if (state.media) {
      const tag = /\.png$/.test(state.media)
        ? 'img'
        : /\.(wav|mp3|ogg|flac)$/.test(state.media)
          ? 'audio'
          : 'video';
      const media = el(tag);
      media.src = state.media;
      if (tag === 'img') media.alt = '本机生成的图片';
      else {
        media.controls = true;
        media.playsInline = true;
        if (document.body.classList.contains('stage')) media.autoplay = true;
      }
      if (state.text) container.append(el('div', state.text));
      container.append(media);
      if (document.body.classList.contains('stage')) {
        const link = el('a', '下载成品');
        link.href = state.media;
        link.download = '';
        container.append(link);
      } else if (tag !== 'img') {
        media.setAttribute('controlslist', 'nodownload');
      }
    }
  }
  if (!state.media && container.textContent !== (state.text || ''))
    container.textContent = state.text || '';
}
export function watch(update, connection, staleMs=30000) {
  let ws, timer, watchdog, lastMessage, stopped=false;
  function connect(){
    if(stopped)return;
    const socket=ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws/state');
    lastMessage=Date.now();
    socket.onopen=()=>connection(true);
    socket.onmessage=e=>{lastMessage=Date.now();update(JSON.parse(e.data))};
    socket.onclose=retry;
  }
  function retry(){
    if(stopped)return;
    clearTimeout(timer);
    if(ws){
      ws.onclose=ws.onmessage=ws.onopen=null;
      ws.close();ws=null;
      connection(false);
    }
    timer=setTimeout(connect,1500);
  }
  function resume(event){
    if(document.hidden || stopped)return;
    if(ws && (event?.type==='online' || Date.now()-lastMessage>staleMs/2))retry();
    if(!ws){clearTimeout(timer);connect()}
  }
  connect();
  watchdog=setInterval(()=>{if(ws && Date.now()-lastMessage>staleMs)retry()},Math.min(5000,staleMs/6));
  window.addEventListener('online',resume);
  window.addEventListener('pageshow',resume);
  document.addEventListener('visibilitychange',resume);
  return ()=>{
    stopped=true;
    clearTimeout(timer);clearInterval(watchdog);
    window.removeEventListener('online',resume);
    window.removeEventListener('pageshow',resume);
    document.removeEventListener('visibilitychange',resume);
    ws?.close();
  };
}

export function askConfirmation(message) {
  const dialog=$('decision');
  if(dialog.open)return Promise.resolve(false);
  $('decision-text').textContent=message;
  dialog.returnValue='cancel';
  return new Promise(resolve=>{
    dialog.onclose=()=>resolve(dialog.returnValue==='yes');
    dialog.showModal();
  });
}
