import { $, el, notice } from './common.js';
import { icon } from './mobile-ui.js';

const input = $('question');
const sheet = $('chat-sheet');
const list = $('history-items');
// LAN HTTP can expose getRandomValues without the secure-context UUID helper.
function requestId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  return Array.from(bytes, (byte, i) => ([4,6,8,10].includes(i) ? '-' : '') + byte.toString(16).padStart(2,'0')).join('');
}
const writer = requestId();
let order = 0, draftTimer, draftPending = 0, composing = false;
let snapshot, lastSelection, pending = false;

function selection() {
  return `${input.selectionStart}:${input.selectionEnd}:${input.selectionDirection}`;
}

function draftFields() {
  lastSelection = selection();
  return {content:input.value, selectionStart:input.selectionStart, selectionEnd:input.selectionEnd,
    selectionDirection:input.selectionDirection};
}

async function live(op, fields) {
  const number = ++order;
  const source = snapshot;
  if (op === 'draft') draftPending = number;
  const body = JSON.stringify({op, writer, order:number, request_id:`${writer}-${number}`,
    session_id:source.current.id, epoch:source.epoch, version:source.version, ...fields});
  try {
    const response = await fetch('/api/chat/commands',{method:'POST', headers:{'Content-Type':'application/json'},body});
    if (response.status === 409) return false;
    if (!response.ok) throw Error();
    return true;
  } catch { notice('实时同步中断，请检查连接'); }
  finally { if (draftPending === number) draftPending = 0; }
}

function bindPlayback(player, artifact) {
  let applied, expectedPlay, expectedSeek;
  function publish() {
    if (!player.isConnected || !snapshot.current.messages.some(row => row.artifact_id === artifact)) return;
    if (snapshot.native && !Object.hasOwn(snapshot, 'playback')) return;
    live('playback',{artifact_id:artifact, playing:!player.paused, position_ms:Math.round(player.currentTime*1000)});
  }
  player.onplay = player.onpause = () => {
    if (expectedPlay !== !player.paused && !player.ended) publish();
    expectedPlay = undefined;
  };
  player.onseeked = () => {
    if (expectedSeek === undefined || Math.abs(expectedSeek-player.currentTime) > .35) publish();
    expectedSeek = undefined;
  };
  player.syncPlayback = () => {
    const remote = snapshot.playback;
    if (!remote || !player.readyState || applied === remote.request_id) return;
    applied = remote.request_id;
    if (remote.artifact_id !== artifact) {
      if (!player.paused) { expectedPlay = false; player.pause(); }
      return;
    }
    if (remote.writer === writer) return;
    const elapsed = remote.playing ? Math.max(0,Date.now()-remote.at_ms) : 0;
    const target = Math.min(player.duration,(remote.position_ms+elapsed)/1000);
    if (Math.abs(player.currentTime-target) > .05) {
      expectedSeek = target;
      player.currentTime = target;
    }
    const play = remote.playing && target < player.duration;
    if (play === !player.paused) return;
    expectedPlay = play;
    if (play) player.play().catch(() => {
      expectedPlay = undefined;
      notice('浏览器限制自动播放，请轻触视频继续');
    });
    else player.pause();
  };
  player.onloadedmetadata = player.syncPlayback;
}

function button(label, action) {
  const control = el('button', label);
  control.type = 'button';
  control.onclick = action;
  return control;
}

function controls() {
  const {busy, current} = snapshot;
  input.readOnly = pending;
  for (const control of document.querySelectorAll('#conversation-actions button,#composer button'))
    control.disabled = pending || busy;
  const send = $('chat-submit');
  send.disabled = pending || (!busy && !input.value.trim());
  const video = current.mode === 'video';
  if(snapshot.native)$('choose-model').disabled=busy||pending||!snapshot.models[current.mode].length;
  $('fresh').textContent = video ? '＋ 新视频对话' : '＋ 新文本对话';
  $('fresh').disabled = pending || busy || (!current.messages.length && !input.value);
  send.setAttribute('aria-label', busy ? '停止生成' : video ? '生成' : '发送');
  send.textContent = video ? (busy ? '停止' : '生成') : (busy ? '■' : '↑');
  $('composer').classList.toggle('video-mode',video);
  send.classList.toggle('stopping', busy);
  for (const mode of ['text','video']) $('chat-' + mode).setAttribute('aria-pressed', current.mode === mode);
}

async function command(op, fields = {}, source = snapshot) {
  if (pending || !source || composing || (snapshot.busy && op !== 'stop')) return;
  const session_id = source.current.id;
  const body = JSON.stringify({op, epoch:source.epoch, version:source.version, session_id, request_id:(op==='send'?'h5-send-':'')+requestId(), ...fields});
  pending = true;
  controls();
  try {
    // A mode change increments the version, invalidating any late draft writes.
    if (op !== 'send' && op !== 'stop' && (draftTimer || draftPending || input.value !== (snapshot.draft || ''))) {
      clearTimeout(draftTimer);
      draftTimer = undefined;
      if (!await live('draft',draftFields())) throw Error('草稿未同步，请重试');
    }
    if (source.epoch !== snapshot.epoch || source.version !== snapshot.version) {
      sheet.close();
      throw Error('会话已发生变化，请核对后再操作');
    }
    const response = await fetch('/api/chat/commands', {method:'POST', headers:{'Content-Type':'application/json'}, body});
    if (!response.ok) {
      if (response.status === 409) {
        const latest = await (await fetch('/api/state',{cache:'no-store'})).json();
        if (!$('composer').hidden && latest.chat?.current && source.epoch === snapshot.epoch) showConversation(latest.chat);
        throw Error('会话已发生变化，请核对后再操作');
      }
      throw Error(source.native ? await response.text() : '操作未完成，请检查输入和连接');
    }
    const result = await response.json();
    sheet.close();
    if (!$('composer').hidden && source.epoch === snapshot.epoch) showConversation(result.state);
  } catch (error) { notice(error); }
  finally { pending = false; controls(); }
}

function panel(title, ...rows) {
  $('sheet-title').textContent = title;
  $('sheet-body').replaceChildren(...rows);
  if (!sheet.open) sheet.showModal();
}

function choices(title, values, selected, select) {
  const source = snapshot;
  panel(title, ...values.map(value => button(`${value}${value === selected ? '   ✓' : ''}`, () =>
    command('configure', select(value), source))));
}

function switchSession(op, fields, source, mode) {
  const proceed = () => command(op,fields,source);
  // A draft-only conversation has no history entry to return to.
  if (!source.current.messages.length && input.value && source.current.mode === mode) {
    panel('放弃未发送的草稿？',button('继续编辑',()=>sheet.close()),button('放弃草稿并继续',proceed));
  } else proceed();
}

$('chat-sessions').onclick = () => {
  const source = snapshot;
  const rows = source.sessions.map(entry => {
    const row = el('div');
    const key = {session_id:entry.id};
    const active = entry.id === source.current.id;
    row.append(button(`${active ? '当前 · ' : ''}${entry.mode === 'text' ? '文本' : '视频'} · ${entry.title}`, () => active ? sheet.close() : switchSession('select',key,source,entry.mode)),
      button('删除', () => panel('删除这段对话？', el('p',entry.title), button('确认删除', () => command('delete',key,source)))));
    if(source.native)row.lastElementChild.remove();
    return row;
  });
  panel('历史对话', ...(rows.length ? rows : [el('p','暂无历史对话')]));
};
$('fresh').onclick = () => switchSession('new',{mode:snapshot.current.mode},snapshot,snapshot.current.mode);
for (const mode of ['text','video']) $('chat-' + mode).onclick = () => {
  if (mode !== snapshot.current.mode) command('mode',{mode});
};
$('choose-model').onclick = () => choices('选择模型',snapshot.models[snapshot.current.mode],snapshot.current.model,model => ({model}));
input.addEventListener('compositionstart', () => {
  composing = true;
  clearTimeout(draftTimer);
  draftTimer = undefined;
});
input.addEventListener('compositionend', () => {
  composing = false;
  queueDraft();
  controls();
});
function queueDraft() {
  if (composing || pending || !snapshot || draftTimer || $('composer').hidden) return;
  const source = snapshot;
  draftTimer = setTimeout(() => {
    draftTimer = undefined;
    if (source.epoch !== snapshot.epoch || source.version !== snapshot.version || source.current.id !== snapshot.current.id) return;
    live('draft',draftFields());
  },65);
}
input.oninput = () => {
  queueDraft();
  controls();
};
function selectionChanged() {
  if (snapshot?.native && !snapshot.busy && document.activeElement === input && lastSelection !== selection()) queueDraft();
}
input.addEventListener('selectionchange', selectionChanged);
document.addEventListener('selectionchange', selectionChanged);
$('composer').onsubmit = event => {
  event.preventDefault();
  if (composing) return;
  if (snapshot.busy) command('stop',{task_id:snapshot.current.messages.at(-1).task_id});
  else if (input.value.trim()) {
    clearTimeout(draftTimer);
    draftTimer = undefined;
    draftPending = 0;
    command('send',{content:input.value.trim()});
  }
};

function edit(message) {
  const source = snapshot;
  const field = el('textarea');
  field.value = message.content;
  field.maxLength = 12000;
  panel('编辑消息',field,button('保存', () => {
    if (field.value.trim()) command('edit',{message_id:message.id,content:field.value.trim()},source);
  }));
  field.focus();
}

function messageRow(message, video) {
  const user = message.role === 'user';
  const row = el('article',undefined,user ? 'outgoing' : 'incoming');
  if (!user) {
    const header = el('small',video ? `${message.model} · ${message.options.size} · ${message.options.seconds} 秒` : message.model);
    header.prepend(icon(video ? 'video' : 'dialogue'));
    row.append(header);
  }
  const content = el('p',message.content || '正在生成…');
  if (message.content) content.translate = false;
  row.append(content);
  if (message.artifact_id) {
    const player = el('video');
    player.src = '/media/' + encodeURIComponent(message.artifact_id);
    player.controls = player.playsInline = true;
    bindPlayback(player,message.artifact_id);
    row.append(player);
  }
  if (message.status === 'completed' && (!video || user)) {
    row.append(button('复制',async () => {
      try { await navigator.clipboard.writeText(message.content); notice('已复制'); }
      catch { notice('复制失败，请长按消息复制'); }
    }));
    if (!video && !snapshot.native) row.append(button('编辑',() => edit(message)));
    for (const control of row.querySelectorAll('button')) {
      control.setAttribute('aria-label',control.textContent);
      control.dataset.action = control.textContent === '复制' ? 'copy' : 'edit';
      control.replaceChildren(icon(control.dataset.action));
    }
  }
  return row;
}

export function hideConversation() {
  sheet.close();
  $('composer').hidden = $('conversation-actions').hidden = true;
}

export function showConversation(state) {
  if (snapshot?.epoch === state.epoch && state.seq < snapshot.seq) state = snapshot;
  const {current} = state;
  const changed = current.id !== snapshot?.current.id || current.mode !== snapshot?.current.mode || state.epoch !== snapshot?.epoch;
  const follow = changed || list.scrollHeight - list.scrollTop - list.clientHeight < 64;
  if (changed || state.busy || state.version !== snapshot?.version) sheet.close();
  if (changed) {
    clearTimeout(draftTimer);
    draftTimer = undefined;
    draftPending = 0;
    composing = false;
  }
  if (!draftPending && !draftTimer && !composing && input.value !== (state.draft || '')) {
    input.value = state.draft || '';
    lastSelection = selection();
  }
  if (changed) lastSelection = selection();
  snapshot = state;
  const video = current.mode === 'video';
  $('composer').hidden = $('conversation-actions').hidden = false;
  input.placeholder = video ? '描述场景、镜头和运镜，再写下对白、音效和音乐。' : '输入问题，或描述你想完成的任务…';
  $('choose-model').querySelector('span').textContent = current.model;
  const options = $('movie-options');
  options.hidden = !video;
  options.replaceChildren();
  if (video) for (const [key,label,suffix] of [['size','分辨率',''],['seconds','时长',' 秒']]) {
    const option = button(current.options[key] + suffix, () => choices(label,state.options[key],current.options[key],
      value => ({options:{...current.options,[key]:value}})));
    option.prepend(icon(key === 'size' ? 'resolution' : 'duration'));
    options.append(option);
  }
  controls();
  if (changed || !current.messages.length) list.replaceChildren();
  if (!current.messages.length) list.append(el('p',video ? '想生成什么样的视频？' : '今天想聊些什么？','chat-empty'));
  else {
    list.querySelector('.chat-empty')?.remove();
    while (list.children.length > current.messages.length) list.lastElementChild.remove();
    current.messages.forEach((message,index) => {
      const previous = list.children[index];
      const stamp = JSON.stringify(message);
      if (previous?.stamp === stamp) return;
      const row = messageRow(message,video);
      row.stamp = stamp;
      if (previous) previous.replaceWith(row);
      else list.append(row);
    });
  }
  for (const control of list.querySelectorAll('button[data-action="edit"]')) control.disabled = state.busy;
  for (const player of list.querySelectorAll('video')) player.syncPlayback();
  if (follow) list.scrollTop = list.scrollHeight;
}
