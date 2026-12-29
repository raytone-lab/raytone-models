import {finishTransfer} from './handoff.js';
import {bluetoothPage} from './bluetooth.js';
import { askConfirmation } from './common.js';
import {
  $,
  api,
  notice,
  handle,
  el,
  spec,
  renderResult,
  watch,
} from './common.js';
import { openNetwork, wifiReady, showWifiStatus } from './wifi.js';
import { showGuide } from './scanner.js';
import { standardPlans } from './v3.js';
import { loadCatalog, renderCatalog, setModelLayout } from './catalog.js';
import { renderAcceleration, renderAvatarStats } from './acceleration.js';
import { renderPerformance } from './performance.js';
import {
  authenticate,
  clearSecrets,
  openAccess,
  openTeam,
  owner,
  verifySession,
} from './account.js';
import { openMaintenance } from './maintenance.js';
import { askPicture, clearPicture, hasPicture, preparePicture, recognize } from './ocr.js';
import {
  hasProfiles,
  openPlans,
  profileById,
  renderProfiles,
  warmNames,
} from './profiles.js';

import { previewModel, beginRecipe, togglePreview, initMobile, updateMobile, startSwitch, endSwitch, sceneGroups, sceneStatus, icon } from './mobile-ui.js';
import { connectGuide } from './connect-ui.js';
initMobile();
const panels = [
  'home',
  'detail',
  'profiles',
  'profile',
  'plans',
  'catalog',
  'playground',
  'bluetooth',
  'net',
  'system',
  'desktop',
  'history',
  'team',
  'api',
  'access',
  'maintenance',
];
const recent = new Map();
const codeModes = {
  quick: {
    title: '快速回答',
    help: '直接回答，适合写短函数、解释报错。',
  },
  deep: {
    title: '深度思考',
    help: '适合多步推理，只显示答案。生成可能需要 4 分钟。',
    example: '一共 35 个头、94 条腿，鸡和兔各有多少只？请给出答案并验算。',
    cta: '开始思考',
  },
  edit: {
    title: '精确代码编辑',
    help: '每次只改一处。可预览并复制完整代码，不会执行代码或改写文件。',
    example: '只把 Hello 改为 Hi，保留其余字符。',
    source: "def greet(name):\n    return 'Hello, ' + name\n",
    cta: '预览修改',
  },
};
const codeMode = (item) =>
  (item.id === 'code' && item.recipe === 'qwen38-27b-coder') ||
  (item.id === 'qwen4' && item.recipe === 'qwen4-35b-a3b')
    ? $('play-modes').querySelector(':checked').value
    : '';
const promptKey = (item) =>
  codeMode(item) === 'edit'
    ? 'spark-draft-' + item.id + '-edit'
    : 'spark-draft-' + item.id;
const sourceKey = (item) => 'spark-draft-' + item.id + '-source';
let state, desktop, cancelWatch;
let view = 'home',
  selected = '',
  optionsKey = '',
  visibleText = '',
  followUpKey = '',
  posting = false;

const current = () => state?.scenes.find((item) => item.id === selected);
const locked = () => posting || state.busy;
const sceneById = (id) => state.scenes.find((scene) => scene.id === id);
const availableToMember = (item) =>
  item.ready &&
  !item.release?.some((r) => ['chat', 'embedding'].includes(r.slot));
const textModel = (scene) =>
  scene.slot === 'chat' && scene.ready && !scene.pipeline;
function preferredChat() {
  const choices = state.scenes.filter(textModel);
  return (
    choices.find(
      (s) => state.published_model && s.model === state.published_model,
    ) ||
    choices.find((s) => s.running) ||
    choices.find((s) => s.recipe === state.resident) ||
    choices.find((s) => s.id === 'chat') ||
    choices[0]
  );
}

function navigate(next) {
  const previous = view;
  if (next === 'history' && previous !== 'history') {
    $('history').querySelector('.back').href = {catalog:'#models',system:'#system'}[previous] || '#recipes';
  }
  const oldTab=document.querySelector('nav [aria-current]');
  if (view === 'desktop' && next !== view) desktop?.disconnect();
  if (view === 'playground' && next !== view)
    clearPicture();
  clearSecrets();
  if (
    !owner() &&
    ['bluetooth', 'net', 'desktop', 'maintenance', 'access', 'team'].includes(next)
  )
    next = 'system';
  if (next === 'team' && $('team-link').hidden) next = 'system';
  view = next;
  const pageBar = $(next).querySelector(':scope > .page-bar');
  if (pageBar) pageBar.after($('job-banner'));
  else $('controls').prepend($('job-banner'));
  $('selection').close();
  if($('decision').open)$('decision').close('cancel');
  panels.forEach((key) => {
    $(key).hidden = key !== next;
  });
  const section =
    {
      category: 'home',
      detail: $('detail').querySelector('.back').hash === '#models' ? 'catalog' : 'home',
      profiles: 'home',
      profile: 'home',
      plans: 'home',
      desktop: 'system',
      bluetooth: 'system',
      net: 'system',
      team: 'system',
      access: 'system',
      maintenance: 'system',
      api: 'system',
      playground: $('playground').querySelector('.back').hash==='#models'?'catalog':'home',
    }[next] || next;
  for (const link of document.querySelectorAll('[data-view]')) {
    if (link.dataset.view === section)
      link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  const tabs=[...document.querySelectorAll('nav [data-view]')];
  const current=tabs.findIndex(link=>link.dataset.view===section);
  const prior=tabs.indexOf(oldTab);
  document.querySelector('nav').style.setProperty('--index',current);
  const goingBack=$(previous).classList.contains('subpage') &&
    (!$(next).classList.contains('subpage') || ['category','profiles','playground'].includes(next) && ['profile','detail','plans','playground'].includes(previous));
  $(next).style.setProperty('--enter', (current!==prior ? (current<prior?-18:18) : goingBack?-32:32)+'px');
  const heading = $(next).querySelector('h1');
  document.title = 'Raytone · ' + (heading?.textContent || '快速启动');
  notice('');
  window.scrollTo(0, 0);
  if (next === 'plans') openPlans(previous).catch(notice);
  bluetoothPage(owner()?next:'');
  if (next === 'net') openNetwork(true).catch(notice);
  if (next === 'system' && owner()) refreshNetworkLabel();
  if (next === 'team') openTeam(state.scenes).catch(notice);
  if (next === 'access') openAccess().catch(notice);
  if (next === 'maintenance') openMaintenance(state.recipes).catch(notice);
  if (next === 'history') syncChat();
  else chatRequest?.abort();
  if (next === 'catalog') {
    renderCatalog(state, action, posting, joint(state)?desktopState:undefined);
    loadCatalog(renderModels).catch(notice);
  }
  renderPerformance(state, view);
  if (next === 'desktop')
    import('./desktop.js')
      .then((module) => {
        desktop = module;
        if (view === 'desktop') return module.connect();
      })
      .catch(notice);
}

async function refreshNetworkLabel() {
  const label = $('wifi-caption');
  const badge = $('device-wifi-status');
  showWifiStatus(badge);
  try {
    const network = await api('/api/network/status', {scan:false});
    showWifiStatus(badge, network);
    label.translate = Boolean(network.pending || !network.ssid);
    label.textContent = network.pending ? '正在切换网络' : network.ssid || '未连接 Wi-Fi';
    $('device-link').textContent = network.offlinePreview ? '离线预览' : network.ip || $('connected').textContent;
  } catch {
    label.translate = true;
    label.textContent = '无法读取，点此重试';
  }
}

function renderModels() {
  renderCatalog(state, action, posting, joint(state)?desktopState:undefined);
  renderPerformance(state, view);
}

let lastRoute = '#recipes';
function route() {
  const from = lastRoute;
  lastRoute = location.hash;
  if (from !== lastRoute) {
    const back = $(view).querySelector('.page-bar .back');
    if (lastRoute.startsWith('#scene/') && /^#(models|play|category|profile)(\/|$)/.test(from))
      $('detail').querySelector('.back').href = back?.hash === lastRoute ? '#recipes' : from;
    if (lastRoute.startsWith('#profile/') && (from.startsWith('#category/') || ['#models','#recipes'].includes(from)))
      $('profile').querySelector('.back').href = from;
    if (lastRoute.startsWith('#profile/') && from === '#profiles')
      $('profile').querySelector('.back').href = from;
  }
  const [page, id, choice] = location.hash.slice(1).split('/');
  const group = page==='category' ? sceneGroups(state).find(entry=>entry.id===id) : null;
  if (page==='category' && !group?.scenes.length) return navigate('home');
  if (group || page === 'play' || page==='playground') {
    const back = $('playground').querySelector('.back');
    const category = group ? null : choice;
    back.href = category==='models' ? '#models' : category ? '#category/' + category : '#recipes';
    back.textContent = category ? '‹　返回场景' : '‹　返回快速启动';
  }
  if (hasProfiles(state) && ['profiles', 'profile', 'plans'].includes(page)) {
    const next =
      page === 'profile' && !profileById(state, id) ? 'profiles' : page;
    renderProfiles(state, next, locked());
    navigate(next);
  } else if (page === 'scene' && sceneById(id)) {
    selected = id;
    renderDetail();
    navigate('detail');
  } else if (group || page === 'play' || page === 'playground') {
    const item = group ? (group.scenes.find(scene=>scene.id===choice) || group.scenes.find(scene=>state.busy && scene.id===state.scene) || group.scenes.find(scene=>scene.running) || group.scenes.find(scene=>scene.ready) || group.scenes[0]) :
      sceneById(id) ||
      sceneById(sessionStorage.getItem('spark-play-scene')) ||
      preferredChat() ||
      state.scenes[0];
    if (!item) {
      navigate('home');
      return;
    }
    if (selected !== item.id) clearPicture();
    selected = item.id;
    sessionStorage.setItem('spark-play-scene', selected);
    $('task-title').textContent = group?.name || item.title;
    $('playground').dataset.group=group?.id || '';
    setChoices(group?.scenes || state.scenes);
    $('task-info').href = '#scene/' + item.id;
    $('prompt').value = sessionStorage.getItem(promptKey(item)) || '';
    $('code-source').value = codeMode(item)
      ? sessionStorage.getItem(sourceKey(item)) || ''
      : '';
    renderPlayground();
    navigate('playground');
    api('/api/result/' + item.id)
      .then((record) => {
        recent.set(item.id, record);
        if (view === 'playground' && selected === item.id) renderPlayground();
      })
      .catch(notice);
  } else {
    navigate(
      {
        models: 'catalog',
        bluetooth: 'bluetooth',
        net: 'net',
        network: 'net',
        system: 'system',
        desktop: 'desktop',
        history: 'history',
        team: 'team',
        api: 'api',
        access: 'access',
        maintenance: 'maintenance',
      }[page] || 'home',
    );
  }
}


function operationStatus(item) {
  if (state.queue?.position) return '当前任务完成后，按顺序处理你的请求。';
  if (state.busy) {
    const title = sceneById(state.scene)?.title;
    const prefix = title && state.scene !== item.id ? title + ' · ' : '';
    return (
      prefix +
      (state.phase || '设备操作中') +
      ' · ' +
      (state.elapsed || 0) +
      ' 秒'
    );
  }
  if (state.error && state.scene === item.id) {
    const mode =
      view === 'playground' && codeMode(item) && codeModes[state.play_mode];
    return mode ? mode.title + ' · ' + state.error : state.error;
  }
  if (!item.ready) return item.reason || '本机组件尚未就绪';
  return '';
}

function renderDetail() {
  const item = current();
  if (!item) return;
  $('scene-title').textContent = item.title;
  $('scene-summary').textContent = item.summary;
  const status = !item.ready
    ? '待补齐'
    : item.pipeline
      ? '按步骤加载'
      : item.slot === 'job'
        ? '生成时加载'
        : item.running
          ? '运行中'
          : '可启动';
  const entries = [
    ['模型', item.model || '等待组件'],
    ['状态', status],
    ['内存预算', item.cap ? item.cap + ' GiB' : '待验证'],
    ['输出', item.output],
  ];
  if (item.policy) entries.push(['加载方式', item.policy]);
  spec($('scene-spec'), entries);
  $('detail-status').textContent = operationStatus(item);
  $('try-scene').hidden=item.testable===false;
  $('try-scene').href = '#play/' + item.id;
  $('preload').hidden = !owner() || (item.slot === 'job' && !item.manualStart) || item.pipeline;
  $('preload').textContent = item.running ? '模型已启动' : '启动模型';
  $('preload').disabled = locked() || !item.ready || item.running;
}

async function useText(target, text, mode = 'quick') {
  const draft = 'spark-draft-' + target.id;
  const old = sessionStorage.getItem(draft);
  if (
    old &&
    old !== text &&
    !await askConfirmation('替换「' + target.title + '」里已填写的内容？')
  )
    return;
  sessionStorage.setItem(draft, text);
  if (codeMode(target)) selectAnswerMode(mode);
  const next = '#play/' + target.id;
  if (location.hash === next) route();
  else location.hash = next;
}

function selectAnswerMode(mode) {
  const value = mode === 'deep' ? 'deep' : 'quick';
  $('play-modes').querySelector('[value="' + value + '"]').checked = true;
}

function followUps(box, source, text) {
  if (!text) return;
  const tts = sceneById('tts');
  const chat = preferredChat();
  for (const [target, title] of [
    [source !== 'narrate' && tts, '转到朗读'],
    [chat, source === 'ocr' ? '用识别结果提问' : '继续提问'],
  ]) {
    if (!target?.ready) continue;
    const button = el('button', title);
    button.onclick = handle(() => useText(target, text));
    box.append(button);
  }
}

function inputState(item) {
  const image = item.input === 'image';
  const edit = codeMode(item) === 'edit';
  const source = $('code-source').value;
  const sourceCount = edit ? Array.from(source).length : 0;
  if (edit) {
    $('source-limit').textContent = sourceCount + ' / 4096 字';
    $('source-limit').classList.toggle('limit-exceeded', sourceCount > 4096);
  }
  const limit =
    item.max_length || { avatar: 120, music: 500, tts: 300 }[item.id] || 4096;
  // A pasted document or an OCR result must remain editable if it is over the limit.
  const count = Array.from($('prompt').value).length;
  const tooLong = count > limit;
  $('prompt-limit').hidden = image || (limit >= 4096 && !tooLong);
  $('prompt-limit').textContent = tooLong
    ? '共 ' + count + ' 字，请精简到 ' + limit + ' 字以内。'
    : count + ' / ' + limit + ' 字';
  $('prompt-limit').classList.toggle('limit-exceeded', tooLong);
  $('send').disabled =
    locked() ||
    !item.ready ||
    (image ? !hasPicture() : tooLong || !$('prompt').value.trim()) ||
    (item.id === 'qwen4' && $('ocr-file').value && !hasPicture()) ||
    (edit &&
      (sourceCount > 4096 || !source.trim() || !$('prompt').value.trim()));
}

function setChoices(scenes){
  const choices=JSON.stringify(scenes.map(scene=>[scene.id,scene.title,sceneStatus(scene,state)]));
  if(choices===optionsKey)return;
  $('play-scene').replaceChildren(...scenes.map(scene=>{
    const option=new Option(scene.title,scene.id);
    option.dataset.status=sceneStatus(scene,state);
    return option;
  }));
  for(const row of document.querySelectorAll('#selection [data-scene-id]')){
    const scene=sceneById(row.dataset.sceneId);
    if(!scene)continue;
    const badge=row.querySelector('.scene-state');
    badge.textContent=badge.dataset.state=sceneStatus(scene,state);
  }
  optionsKey=choices;
}
const conversations = new Map();
const verifiedResults = new Map();
let verification;
function checkVerification(data) {
  if (!verification || verification.done || data.scene !== verification.scene || data.benchmark) return;
  if (data.busy && (!data.prompt || !verification.prompt || data.prompt.trim()===verification.prompt)) verification.started=true;
  if (!verification.accepted || data.busy || data.queue?.position) return;
  if (data.error) {verification=null;return}
  if (!data.text?.trim() && !data.media) return;
  if (data.prompt && verification.prompt && data.prompt.trim() !== verification.prompt) return;
  if (!verification.started && verification.before === JSON.stringify([data.prompt,data.text,data.media])) return;
  verification.done=true;
  verifiedResults.set(data.scene,JSON.stringify([data.prompt,data.text,data.media]));
}
const sceneQuestions = {
  chat:'想问点什么？',qwen4:'想聊点什么？',reason:'想分析什么问题？',code:'想写一段什么代码？',
  image:'想生成什么画面？',music:'想听什么样的音乐？',video:'想制作什么视频？',
  tts:'想朗读哪段文字？',narrate:'想朗读哪段文字？',embedding:'想检索什么内容？',rag:'想从资料里了解什么？',
};
function renderPlayground() {
  const item = current();
  if (!item) return;
  const image = item.input === 'image';
  const mode = codeMode(item);
  const options = codeModes[mode];
  const transcript = $('transcript');
  const follow = transcript.dataset.scene !== item.id || transcript.scrollHeight-transcript.scrollTop-transcript.clientHeight < 90;
  transcript.dataset.scene = item.id;
  const edit = mode === 'edit';
  $('play-scene').value = item.id;
  $('play-scene').dispatchEvent(new Event('sync-picker'));
  const status=sceneStatus(item,state);
  const heading=$('verify-model');
  const model=[item.model,state.offlinePreview?'模拟':''].filter(Boolean).join(' · ');
  if(heading.dataset.state!==status || heading.dataset.model!==model){
    heading.dataset.state=status;
    heading.dataset.model=model;
    const badge=el('span',status,'scene-state');
    badge.dataset.state=status;
    heading.replaceChildren(badge,el('span',model,'scene-model'));
  }
  $('play-modes').hidden = !mode;
  $('play-desc').hidden = ['chat','reason'].includes(item.id);
  $('play-desc').textContent =
    item.id === 'qwen4' && mode === 'quick'
      ? '直接回答，适合日常问答、整理资料和编写代码。'
      : options?.help || item.summary;
  $('edit-input').hidden = $('code-source').disabled = !edit;
  $('code-source').placeholder = codeModes.edit.source;
  const vision = item.id === 'qwen4' && mode === 'quick';
  $('image-input').hidden = !image && !vision;
  $('attach').hidden = !vision && !image;
  $('attach').disabled = locked() || !item.ready;
  $('picture-label').textContent = vision ? '附图提问（可选）' : '选择英文图片';
  $('remove-picture').disabled = locked();
  $('ocr-file').disabled = locked() || !item.ready;
  $('prompt-label').hidden =
    $('prompt').hidden =
    $('prompt').disabled =
    $('example').hidden =
      image;
  $('prompt-label').textContent = edit
    ? '要改哪一处？'
    : mode === 'deep'
      ? '你想分析什么问题？'
      : item.label;
  $('prompt').rows = 1;
  $('prompt').placeholder = edit?'描述要修改的内容…':item.label || '输入消息…';
  $('send').setAttribute('aria-label', locked()?'处理中':!item.ready?'未就绪':options?.cta || item.cta || '发送');
  $('send').setAttribute('aria-busy',String(locked()));
  $('empty-chat').querySelector('strong').textContent = image?'想识别哪张图片？':edit?'想修改哪段代码？':sceneQuestions[item.id] || item.title;
  $('example').textContent = options?.example || item.example || '';
  $('example').hidden = image || !$('example').textContent;
  inputState(item);
  $('run-info').textContent =
    state.busy &&
    state.progress?.stage &&
    !item.pipeline &&
    state.scene === item.id &&
    !state.queue?.position
      ? ''
      : operationStatus(item) || '';
  const pending = verification?.scene === item.id && !verification.done && (posting || state.busy || state.queue?.position);
  const fromThisScene =
    state.scene === item.id &&
    !state.benchmark &&
    (!pending || (state.busy && state.text && state.prompt?.trim() === verification.prompt && verification.before !== JSON.stringify([state.prompt,state.text,state.media]))) &&
    Boolean((state.media && !state.busy) || state.text);
  if (fromThisScene && !state.busy && !state.error) recent.set(item.id, state);
  const result =
    fromThisScene && !(mode && state.error) ? state : recent.get(item.id) || {};
  const preview = mode && result.edit_preview;
  const resultMode = mode && codeModes[result.play_mode || (preview && 'edit')];
  const streaming = result === state && state.busy;
  $('pending-turn').hidden = !pending || streaming;
  if (pending) $('pending-turn').firstChild.textContent = verification.prompt || '图片识别';
  const previous =
    mode && (state.busy || (state.scene === item.id && state.error));
  $('play-output').hidden = !result.text && !result.media;
  $('verified').textContent = state.offlinePreview ? '✓ 模型已跑通（模拟）' : '✓ 模型已跑通';
  $('verified').dataset.preview=String(Boolean(state.offlinePreview));
  $('verified').hidden=!(!pending && !streaming && !(state.scene===item.id && state.error) && verifiedResults.get(item.id)===JSON.stringify([result.prompt,result.text,result.media]));
  const turns=conversations.get(item.id) || [];
  const previousTurn=turns.at(-1);
  const repeated=previousTurn && previousTurn.text===result.text && previousTurn.prompt===result.prompt;
  const visibleTurns=repeated?turns.slice(0,-1):turns;
  const past=$('past-turns');
  const version=JSON.stringify([item.id,visibleTurns]);
  if(past.dataset.version!==version){
    past.dataset.version=version;
    past.replaceChildren(...visibleTurns.flatMap(turn=>[el('p',turn.prompt,'bubble'),el('div',turn.text,'reply')]));
  }
  $('empty-chat').hidden=!!visibleTurns.length || !$('play-output').hidden || locked();
  if(follow)requestAnimationFrame(()=>{transcript.scrollTop=transcript.scrollHeight});
  $('output-title').textContent = [
    streaming ? '正在输出' : previous ? '上次成功' : '最近结果',
    resultMode?.title,
  ]
    .filter(Boolean)
    .join(' · ');
  $('result-prompt').textContent = result.prompt || '';
  $('result-prompt').hidden = !result.prompt;
  const textReady = Boolean(result.text) && !streaming;
  $('edit-preview').hidden = !preview || !textReady;
  $('edit-before').textContent = preview?.before || '';
  $('edit-after').textContent = preview?.after || '';
  renderAvatarStats(item.id === 'avatar' && result.media && result.avatar_stats);
  renderResult($('result'), result);
  const actions = $('result-actions');
  const key = [
    item.id,
    preferredChat()?.id,
    sceneById('tts')?.ready,
    !textReady,
  ].join('/');
  if (followUpKey !== key || visibleText !== result.text) {
    followUpKey = key;
    visibleText = result.text || '';
    actions.hidden = !textReady;
    actions.replaceChildren();
    if (!actions.hidden) followUps(actions, item.id, result.text);
  }
}

function renderResident() {
  if (!owner()) return;
  const models = state.scenes.filter(textModel);
  const select = $('resident-choice');
  const key = JSON.stringify([state.resident, models.map((s) => s.recipe)]);
  if (select.dataset.version !== key) {
    const options = models.map(
      (item) => new Option(item.title + ' · ' + item.model, item.recipe),
    );
    if (state.resident && !models.some((s) => s.recipe === state.resident))
      options.push(new Option(state.resident + ' · 暂不可用', state.resident));
    select.replaceChildren(new Option('关闭自动启动', ''), ...options);
    select.value = state.resident || '';
    select.dataset.version = key;
  }
  $('resident-save').disabled =
    locked() || select.value === (state.resident || '');
  $('resident-retry').hidden =
    !state.resident || Boolean(state.published_model && !state.resident_error);
  $('resident-retry').disabled = locked();
  $('resident-info').textContent =
    state.resident_error ||
    (state.published_model
      ? '当前发布服务 · ' + state.published_model
      : state.resident
        ? state.busy || state.progress?.stage
          ? '等待常驻模型就绪。'
          : '常驻服务未启动。'
        : '选择一个文本模型，重启后可自动恢复服务。');
}

function renderQueue() {
  const q = state.queue;
  const waiting = q?.position > 0;
  $('job-banner').hidden = !waiting && !q?.running;
  $('cancel-job').hidden = !waiting || !q?.job;
  $('job-link').href = sceneById(state.scene)
    ? '#play/' + state.scene
    : state.progress?.stage
      ? '#models'
      : '#history';
  $('job-link').textContent = waiting
    ? '排队中 · 第 ' + q.position + ' 位'
    : [
        state.phase || '正在处理',
        (state.elapsed || 0) + ' 秒',
        q?.waiting ? q.waiting + ' 个等待中' : '',
      ]
        .filter(Boolean)
        .join(' · ');
}

import {showConversation, hideConversation} from './conversation.js';
let chatRequest;
let firstChatSync = true;
let syncingChat = false;
function chatStatus(title,hint,button){
  hideConversation();
  $('chat-retry').onclick=syncChat;
  $('chat-gate').hidden=false;
  $('chat-heading').textContent=title;
  $('chat-hint').textContent=hint;
  $('chat-retry').disabled=!button;
  $('chat-retry').querySelector('span').textContent=button || '检测中…';
}
async function syncChat(){
  chatRequest?.abort();
  const request=chatRequest=new AbortController();
  syncingChat=true;
  const revealAt=performance.now()+(firstChatSync ? 900 : 0);
  const timer=setTimeout(()=>request.abort(),7000);
  const list=$('history-items');
  list.replaceChildren();
  chatStatus('正在同步对话','正在从盒子获取当前会话和消息。');
  $('chat-retry').querySelector('span').textContent='同步中…';
  try {
    const response=await fetch('/api/state',{cache:'no-store',signal:request.signal});
    if(response.status===401 || response.status===403){
      chatStatus('设备连接已过期','请重新扫描盒子上的设备码。','扫一扫');
      $('chat-retry').onclick=()=>$('scan-device').click();
      return;
    }
    if(!response.ok)throw Error();
    const data=await response.json();
    const remaining=revealAt-performance.now();
    if(remaining>0) await new Promise(resolve=>setTimeout(resolve,remaining));
    if(request.signal.aborted || request!==chatRequest || view!=='history')return;
    if(state?.chat && data.chat && state.chat.epoch===data.chat.epoch && state.chat.seq>data.chat.seq){
      data.chat=state.chat;
    }
    if(data.chat?.current) firstChatSync=false;
    displayChat(data);
  }catch{
    if(request===chatRequest && view==='history')chatStatus('连接中断','请检查手机和盒子的网络连接。','重新连接');
  }finally{
    clearTimeout(timer);
    if(request===chatRequest) syncingChat=false;
  }
}
function displayChat(data){
    if(data.chatCommands && data.chat?.current){
      $('chat-gate').hidden=true;
      showConversation(data.chat);
      return;
    }
    const list=$('history-items');
    list.replaceChildren();
    // Never substitute /api/history (recipe tests) for a desktop conversation.
    const messages=data.chat?.current?.messages;
    if(!Array.isArray(messages)){
      chatStatus('对话同步暂不可用','当前盒子尚未提供对话同步服务。','重新检测');
      return;
    }
    if(!messages.length){
      chatStatus('暂无对话','在盒子上发起对话后，消息会显示在这里。','重新同步');
      return;
    }
    $('chat-gate').hidden=true;
    for(const m of messages)list.append(el('p',m.content,m.role==='user'?'chat-user':'chat-reply'));
}

let desktopState=null, desktopTimer, desktopLoading, desktopRevision=0;
const joint=data=>data?.offlinePreview && data.chatCommands;
async function syncDesktop(command={op:'state'}){
  const revision=++desktopRevision;
  clearTimeout(desktopTimer);
  try{
    const next=await api('/api/desktop',command);
    if(revision!==desktopRevision)return;
    const changed=JSON.stringify(next)!==JSON.stringify(desktopState);
    desktopState=next;
    if(typeof next.listMode==='boolean')setModelLayout(next.listMode);
    if(desktopLoading && desktopLoading.id!==next.pending){desktopLoading.finish();desktopLoading=null;}
    if(next.pending && !desktopLoading && view==='home'){
      const plan=state.plansV3.find(p=>p.id===next.pending);
      if(plan)desktopLoading={id:plan.id,...beginRecipe(plan,false,true,next.elapsed)};
    }
    if(changed || command.op!=='state')render(state);
  }catch(error){
    if(command.op!=='state')throw error;
    if(desktopState){desktopLoading?.finish();desktopLoading=null;desktopState=null;render(state);notice('桌面联调连接已断开');}
  }finally{
    if(revision===desktopRevision)desktopTimer=setTimeout(()=>syncDesktop(),desktopState?.pending?250:900);
  }
}
$('model-layout').onclick=handle(async()=>{
  const listMode=!$('catalog-body').classList.contains('compact');
  if(state.desktopLinked){
    const d=await api('/api/desktop',{op:'layout',listMode});
    return setModelLayout(d.listMode);
  }
  if(!joint(state))return setModelLayout(listMode);
  if(typeof desktopState?.listMode!=='boolean')throw Error('等待桌面展示方式同步');
  $('model-layout').disabled=true;
  try{await syncDesktop({op:'layout',listMode});}
  finally{$('model-layout').disabled=false;}
});
async function controlDesktop(command){
  if(locked()||desktopState?.pending)return;
  if(!desktopState)throw Error('请先连接桌面联调窗口');
  posting=true;
  try{await syncDesktop(command);}finally{posting=false;render(state);}
}
const desktopPages={home:'recipes',catalog:'models',history:'chat'};
function followMobilePage(){
  const page=desktopPages[view];
  if(page && state?.desktopLinked)api('/api/desktop',{op:'page',page}).catch(notice);
  else if(page && joint(state))syncDesktop({op:'page',page}).catch(notice);
}
for(const tab of document.querySelectorAll('nav [data-view]')){
  tab.addEventListener('click',event=>{
    if(event.defaultPrevented || event.button!==0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)return;
    event.preventDefault();
    if(!state || !$('setup').hidden)return;
    if(tab.hash!==location.hash){
      history.pushState(null,'',tab.hash);
      route();
    }
    followMobilePage();
  });
}
async function toggleRecipe(id){
  if(locked() || !owner())return;
  const plan=state.plansV3.find(p=>p.id===id);
  if(joint(state))return controlDesktop({op:'recipe',id,previous:desktopState?.active});
  if(state.offlinePreview){
    posting=true;
    const loading=beginRecipe(plan,state.previewPlan===id,true);
    try{
      render(state);
      await new Promise(resolve=>setTimeout(resolve,loading.duration));
      togglePreview(plan);
    }finally{loading.finish();posting=false;render(state);}
    return;
  }
  if(plan.native){
    const stop=plan.registered;
    if(!stop && !plan.available)throw Error(plan.problem || '盒子缺少该场景所需的模型');
    if(!stop && state.external.length){
      const active=state.plansV3.find(p=>p.registered);
      if(active)throw Error(`请先关闭「${active.name}」，再启动「${plan.name}」`);
      const names=state.external.map(i=>i.id).join('、');
      if(await askConfirmation(`「${names}」正在占用盒子，启动「${plan.name}」前需先手动停止。前往模型页查看？`))location.hash='#models';
      return;
    }
    if(!await askConfirmation(`${stop?'停止':'启动'}「${plan.name}」？盒子实际配置：${plan.members.map(m=>m.title).join('、')}`) || locked())return;
    if(state.desktopLinked && state.sceneControls){
      posting=true;
      try{
        const reply=await api('/api/desktop',{op:'scene',id,parts:plan.parts,stop});
        render({...state,sceneLoad:reply.sceneLoad});
      }finally{posting=false;render(state)}
      return;
    }
    posting=true;
    const loading=beginRecipe(plan,stop,false);
    try{
      render(state);
      await api('/api/action',{action:stop?'scene-stop':'scene-start',id,parts:plan.parts});
      render(await api('/api/state'));
      if(stop?state.plansV3.some(p=>p.id===id&&p.registered):state.profile!==plan.profileId)notice('尚未确认切换完成，请核对设备状态');
    }finally{loading.finish();posting=false;render(state);}
    return;
  }
  const target=state.profiles?.find(p=>p.id===plan.profileId);
  if(!target || !state.recipeControls)throw Error('盒子未提供该场景的开关');
  const current=state.plansV3.find(p=>p.profileId && p.profileId===state.profile);
  const stop=current?.id===id;
  if(!stop && !target.ready)throw Error('盒子上的组合模型尚未就绪');
  if(current && !await askConfirmation(stop?`停止「${current.name}」？`:`停止「${current.name}」并启动「${plan.name}」？`))return;
  if(locked())return;
  posting=true;
  const loading=beginRecipe(plan,stop,false);
  try{
    render(state);
    if(current){
      await api('/api/action',{action:'profile-stop',id:current.profileId});
      render(await api('/api/state'));
      if(state.profiles.some(p=>p.id===current.profileId && p.running))throw Error('原场景仍在运行，请稍后重试');
    }
    if(!stop){
      if(state.plansV3.find(p=>p.id===id)?.profileId!==target.id)throw Error('场景已更新，请重新选择');
      await api('/api/action',{action:'profile',id:target.id});
      render(await api('/api/state'));
      if(state.profile!==target.id)notice('尚未确认场景启动，请检查盒子状态');
    }
  }finally{loading.finish();posting=false;render(state);}
}

let liveLoad;
function render(data) {
  if(!data.plansV3)data.plansV3=standardPlans(data.scenes);
  if(view==='history' && !syncingChat && (data.chat || state?.chat))displayChat(data);
  checkVerification(data);

  state = owner()
    ? data
    : {
        ...data,
        scenes: data.scenes.filter(availableToMember),
      };
  if ((view === 'playground' || view === 'detail') && !current()) {
    history.replaceState(null, '', '#recipes');
    navigate('home');
    followMobilePage();
    notice('当前场景不可用，请选择其他场景或联系机主。');
  }
  showDesktopRecovery();
  if(typeof state.desktopLinked==='boolean'){
    $('connected').textContent=state.desktopLinked?'桌面已连接':'设备在线 · 未同屏';
    if(state.desktopLinked)setModelLayout(state.listMode);
  }
  const mem = joint(state) && desktopState ? desktopState.memory : state.memory;
  const count = Object.keys(state.active).length + state.external.filter(i=>i.ready!==false).length;
  $('activity').textContent = state.busy
    ? state.phase
    : state.resident && state.phase && !state.published_model && !count
      ? state.phase
      : count
        ? count + ' 个模型运行中'
        : '设备空闲';
  $('memory').textContent =
    mem.available.toFixed(1) +
    ' / ' +
    mem.total.toFixed(1) +
    ' GiB';
  $('meter').value = mem.total > 0 ? (100 * mem.available) / mem.total : 0;

  renderQueue();
  renderResident();
  renderAcceleration(
    owner() ? state.acceleration : null,
    locked(),
    setAcceleration,
  );
  renderProfiles(state, view, locked());
  const load=view==='home' && state.desktopLinked && state.sceneLoad;
  const stopping=!!(load?.stop ?? load?.stopping);
  if(liveLoad && (!load || load.id!==liveLoad.id || stopping!==liveLoad.stop)){
    const previous=liveLoad;
    previous.finish();liveLoad=null;
    if(view==='home' && state.desktopLinked && !state.sceneLoad){
      const plan=state.plansV3.find(p=>p.id===previous.id);
      if(plan && (previous.stop ? plan.registered : state.profile!==plan.profileId))
        notice(`「${plan.name}」${previous.stop?'未能停止':'未完全启动'}，请检查模型状态`);
    }
  }
  updateMobile(state, posting || !!load, toggleRecipe, joint(state)?desktopState:undefined);
  if(load){
    const plan=state.plansV3.find(p=>p.id===load.id);
    if(plan && !liveLoad)liveLoad={id:load.id,stop:stopping,...beginRecipe(plan,stopping,false,(load.elapsed??0)*1000)};
    liveLoad?.update(load.progress);
  }
  $('api-published').hidden = !state.published_model;
  $('api-published').textContent = state.published_model
    ? '常驻服务 raytone-default 当前使用 ' + state.published_model + '。'
    : '';
  $('api-embedding').hidden = !state.published_embedding;
  $('api-embedding').textContent = state.published_embedding
    ? '向量接口 /v1/embeddings 使用 ' + state.published_embedding + '。'
    : '';

  const alert = $('service-alert');
  alert.textContent =
    (owner() ? state.resident_error || state.runtime_error : '') || '';
  alert.hidden = !alert.textContent;
  if(view==='playground')setChoices(sceneGroups(state).find(group=>group.id===$('playground').dataset.group)?.scenes || state.scenes);
  if (view === 'detail') renderDetail();
  if (view === 'playground') renderPlayground();
  if (view === 'catalog') renderCatalog(state, action, posting, joint(state)?desktopState:undefined);
  renderPerformance(state, view);
  $('model-operation').textContent = state.busy
    ? state.progress?.stage
      ? ''
      : state.phase + ' · ' + (state.elapsed || 0) + ' 秒'
    : state.error || '';
  $('bench-file').hidden = !owner() || !state.has_benchmark;
}

async function action(name, item, prompt = $('prompt').value) {
  if(joint(state)&&name==='preview-model')return controlDesktop({op:item.status==='running'?'stop':'run',repo:item.repo});
  if(state.offlinePreview && name==='preview-model'){previewModel(item.key,state.plansV3);render(state);return;}
  if (item) item = sceneById(item.id);
  if (!item || locked()) return;
  const mode = name === 'scene' && view === 'playground' ? codeMode(item) : '';
  const image = name === 'scene' && item.input === 'image';
  if (name === 'scene' && !image && !prompt.trim())
    throw new Error('请先输入内容。');
  const release = item.release || [];
  if (name === 'stop') {
    if (!await askConfirmation('停止「' + item.model + '」并释放内存？')) return;
  } else if (owner() && name !== 'bench' && release.length) {
    const names = release.map(
      (r) => state.scenes.find((s) => s.recipe === r.key)?.title || r.key,
    );
    const pausesService = release.some(
      (r) => r.key === state.resident || r.key === state.published_embedding,
    );
    const impact = pausesService
      ? name === 'scene'
        ? '任务完成后会尝试恢复常驻服务。'
        : '常驻服务会暂停，可在模型页重新启动。'
      : '';
    if (!await askConfirmation('将先停止「' + names.join('、') + '」。' + impact + '继续？'))
      return;
  }
  posting = true;
  render(state);
  try {
    if (['preload','stop'].includes(name)) startSwitch(item.model || item.title);
    if(name==='scene') {
      verifiedResults.delete(item.id);
      verification={scene:item.id,prompt:image?'':prompt.trim(),before:JSON.stringify([state.prompt,state.text,state.media])};
      renderPlayground();
    }
    if (image && state.offlinePreview) {
      await api('/api/action', {action:'scene',scene:item.id,prompt:'图片识别预览'});
      clearPicture();
    } else if (image) await recognize();
    else if (mode === 'quick' && item.id === 'qwen4' && hasPicture())
      await askPicture(prompt, release);
    else
      await api('/api/action', {
        action: name,
        scene: item.id,
        id: item.recipe,
        release,
        prompt: name === 'scene' ? prompt : '',
        play_mode: mode || undefined,
        source: mode === 'edit' ? $('code-source').value : undefined,
      });
    if(name==='scene')verification.accepted=true;
    render(await api('/api/state'));
    return true;
  } catch (error) {
    if(name==='scene')verification=null;
    endSwitch();
    throw error;
  } finally {
    posting = false;
    render(state);
  }
}


$('cancel-job').onclick = handle(async () => {
  const job = state.queue?.job;
  if (!job || !state.queue.position || !await askConfirmation('取消这次排队？')) return;
  await api('/api/action', { action: 'cancel', id: job });
  render(await api('/api/state'));
});
$('resident-choice').onchange = renderResident;
$('profile-apply').onclick = handle(async () => {
  const profile = profileById(state, location.hash.split('/')[1]);
  if (!profile?.ready || locked()) return;
  const stops = profile.release.map(
    (r) =>
      state.scenes.find((s) => s.recipe === r.key && !s.pipeline)?.title ||
      r.key,
  );
  const warm = warmNames(profile, state);
  const message = [
    '应用「' + profile.title + '」？',
    stops.length
      ? '将停止' + stops.join('、') + '，影响正在使用这些服务的客户端。'
      : '',
    state.modelInventory ? profile.summary : warm.length
      ? '现在及每次开机时启动' + warm.join('、') + '。'
      : '将关闭开机预热，使用时再加载。',
  ]
    .filter(Boolean)
    .join('\n');
  if (!await askConfirmation(message)) return;
  startSwitch(profile.title);
  posting = true;
  render(state);
  try {
    await api('/api/action', {
      action: 'profile',
      id: profile.id,
      release: profile.release,
    });
    render(await api('/api/state'));
    notice('已提交「' + profile.title + '」的设置。');
  } catch(error) {
    endSwitch();
    throw error;
  } finally {
    posting = false;
    render(state);
  }
});
async function setResident(id) {
  if (locked()) return;
  const plan = id !== state.resident && hasProfiles(state)
    ? state.profiles.find(p => p.resident === id && p.warm.length <= 1)
    : null;
  const stops = plan?.release.map(r => state.scenes.find(s => s.recipe === r.key)?.title || r.key) || [];
  const message = plan
    ? '切换到「' + plan.title + '」？' + (stops.length ? '将停止' + stops.join('、') + '，使用中的客户端会受影响。' : '')
    : id ? '保存并启动此模型？切换服务会影响使用原模型的客户端。' : '关闭开机自动启动？';
  if (id !== state.resident && !await askConfirmation(message)) return;
  startSwitch(plan?.title || '常驻模型');
  posting = true;
  render(state);
  try {
    await api('/api/action', plan
      ? { action: 'profile', id: plan.id, release: plan.release }
      : { action: 'resident', id });
    render(await api('/api/state'));
    notice('已提交常驻设置。');
  } catch(error) {
    endSwitch();
    throw error;
  } finally {
    posting = false;
    render(state);
  }
}
$('resident-form').onsubmit = handle((event) => {
  event.preventDefault();
  return setResident($('resident-choice').value);
});
$('resident-retry').onclick = handle(() => setResident(state.resident));

async function setAcceleration(change) {
  if (!owner() || locked()) return;
  posting = true;
  render(state);
  try {
    await api('/api/action', { action: 'acceleration', ...change });
    render(await api('/api/state'));
    notice('已提交加速设置。');
  } finally {
    posting = false;
    render(state);
  }
}

$('play-scene').onchange = () => {
  const group=$('playground').dataset.group;
  if(group){
    history.replaceState(null,'','#category/'+group+'/'+$('play-scene').value);
    route();
    return;
  }
  location.hash = 'play/' + $('play-scene').value;
};
$('play-modes').onchange = () => {
  clearPicture();
  const item = current();
  $('prompt').value = sessionStorage.getItem(promptKey(item)) || '';
  renderPlayground();
};
$('prompt-form').onsubmit = handle(async (event) => {
  event.preventDefault();
  if ($('send').disabled) return;
  const item=current();
  const draft=$('prompt').value;
  const old=recent.get(item.id);
  if(!await action('scene', item))return;
  if(old?.text && old.prompt){
    const turns=conversations.get(item.id)||[];
    if(turns.at(-1)?.text!==old.text || turns.at(-1)?.prompt!==old.prompt)
      turns.push({text:old.text,prompt:old.prompt});
    conversations.set(item.id,turns.slice(-20));
  }
  if(current()===item || selected===item.id){
    if($('prompt').value===draft){$('prompt').value='';$('prompt').oninput()}
    renderPlayground();
  }
});
$('remove-picture').onclick = () => {
  clearPicture();
  inputState(current());
};
$('ocr-file').onchange = handle(async () => {
  const task = preparePicture();
  inputState(current());
  await task;
  if (view === 'playground') inputState(current());
});
function saveDraft(key, value) {
  inputState(current());
  try {
    sessionStorage.setItem(key, value);
  } catch {
    notice('浏览器存储空间不足，这份草稿无法自动保存。');
  }
}
$('prompt').oninput = () => saveDraft(promptKey(current()), $('prompt').value);
$('code-source').oninput = () => saveDraft(sourceKey(current()), $('code-source').value);
$('example').onclick = async () => {
  const item = current();
  const options = codeModes[codeMode(item)];
  const example = options?.example || item.example;
  const replace = (input, value) => $(input).value && $(input).value !== value;
  if (
    options &&
    (replace('prompt', example) ||
      (options.source && replace('code-source', options.source))) &&
    !await askConfirmation('用示例替换已填写的内容？')
  )
    return;
  if (options?.source) {
    $('code-source').value = options.source;
    $('code-source').oninput();
  }
  $('prompt').value = example;
  $('prompt').oninput();
  $('prompt').focus({preventScroll:true});
};
$('preload').onclick = handle(async () => {
  const scene = current();
  if (
    (await action('preload', scene)) &&
    view === 'detail' &&
    current()?.id === scene.id
  )
    location.hash = 'models';
});
$('refresh-models').onclick = handle(() => loadCatalog(renderModels));
$('copy-code').onclick = handle(async () => {
  try {
    await navigator.clipboard.writeText(visibleText);
    notice('已复制修改后的完整代码。');
  } catch {
    window.getSelection().selectAllChildren($('result'));
    notice('已选中完整代码，请长按复制。');
  }
});
$('desk-back').onclick = () => {
  location.hash = 'system';
};

// Use the same network controls outside the console until setup is complete.
async function setupWifi(mode, startAtNetwork) {
  const panel = $('net');
  const back = panel.querySelector('.back');
  const title = panel.querySelector('h1');
  const originalTitle = title.textContent;
  const url = new URL(location.href);
  const selectStep = (step) => {
    url.searchParams.set('guide', mode);
    url.hash = step;
    history.replaceState(null, '', url);
  };
  $('setup').append(panel);
  $('setup').hidden = false;
  $('loading').hidden = true;
  title.textContent = '设置盒子 Wi-Fi';
  document.title = 'Raytone · 设置盒子 Wi-Fi';
  back.href = '#guide';
  function displayStep() {
    notice('');
    $('selection').close();
    $('decision').close('cancel');
    $('wifi-form').hidden = true;
    $('password').value = '';
    panel.hidden = location.hash !== '#wifi-setup';
    $('setup-start').hidden = !panel.hidden;
    window.scrollTo(0, 0);
    if (panel.hidden) {
      selectStep('guide');
      document.title = 'Raytone · 设置你的 Spark';
      $('setup-next').onclick = () => { location.hash = 'wifi-setup'; };
    } else {
      document.title = 'Raytone · 设置盒子 Wi-Fi';
      openNetwork(true).catch(notice);
    }
  }
  selectStep(startAtNetwork ? 'wifi-setup' : 'guide');
  const ready = new Promise(resolve => panel.addEventListener('wifi-ready', resolve, {once:true}));
  window.addEventListener('hashchange', displayStep);
  displayStep();
  await ready;
  window.removeEventListener('hashchange', displayStep);
  $('setup').hidden = panel.hidden = $('wifi-continue').hidden = true;
  $('system').before(panel);
  title.textContent = originalTitle;
  back.href = '#system';
  $('loading').hidden = false;
  url.searchParams.delete('guide');
  url.hash = 'recipes';
  history.replaceState(null, '', url);
}

let waking=false, wakeError='', gatewayOnline=true;
function showDesktopRecovery(){
  const visible=state?.canWake && gatewayOnline && (waking || wakeError || !state.desktopLinked);
  $('desktop-recovery').hidden=!visible;
  if(!visible)return;
  $('desktop-message').textContent=waking?'正在启动 Raytone…':wakeError || '桌面应用未连接';
  $('wake-desktop').disabled=waking;
  $('wake-desktop').hidden=waking;
}
async function wakeDesktop(){
  if(waking)return;
  waking=true;
  wakeError='';
  showDesktopRecovery();
  try{
    const response=await fetch('/api/desktop/wake',{method:'POST',signal:AbortSignal.timeout(26000)});
    if(!response.ok)throw Error();
    $('loading-state').textContent='正在同步设备信息…';
    const next=await api('/api/state');
    if(!next.desktopLinked)throw Error();
    return next;
  }catch{
    wakeError='未能打开 Raytone';
  }finally{
    waking=false;
    showDesktopRecovery();
  }
}
$('wake-desktop').onclick=handle(async()=>{
  const next=await wakeDesktop();
  if(next){render(next);followMobilePage()}
});
async function enter() {
  if (!(await authenticate())) return;
  if (['#wifi-joined','#wifi-restored'].includes(location.hash)) await finishTransfer(location.hash==='#wifi-restored');
  const guide = new URLSearchParams(location.search).get('guide');
  const manual = location.hash.match(/^#connect(?:\/(hotspot|same|different))?$/);
  const setupLink = ['start','wired'].includes(guide) || location.hash === '#wifi-setup';
  const networkLink = ['#net','#network'].includes(location.hash);
  if (location.hash === '#connect-auto') {
    history.replaceState(null, '', '#recipes');
  } else if (manual || (!location.hash && guide !== 'lost' && !setupLink)) {
    const target = await connectGuide(manual ? manual[1] || 'hotspot' : 'same', {}, !manual);
    history.replaceState(null, '', '#'+target);
    if (target==='wifi-setup' && owner()) await setupWifi('start',true);
  } else if (owner() && (setupLink || networkLink)) {
    const network = setupLink ? null : await api('/api/network/status', {scan:false});
    if (!network || (!wifiReady(network) && !network.direct)) {
      await setupWifi(guide === 'wired' ? 'wired' : 'start',true);
    }
  }
  $('loading-state').textContent = '正在同步盒子信息…';
  let initial = await api('/api/state');
  const launch=initial.canWake && !['#net','#network','#system','#bluetooth'].includes(location.hash);
  if(launch){
    $('loading-state').textContent='已连接盒子，正在打开 Raytone…';
    const ready=await wakeDesktop();
    if(ready)initial=ready;
    else history.replaceState(null,'','#system');
  }
  render(initial);
  route();
  if(launch && !wakeError)followMobilePage();
  if(joint(initial))syncDesktop();
  $('loading').hidden = true;
  $('pair').hidden = true;
  $('controls').hidden = false;
  $('connected').hidden = false;
  $('device-link').textContent = initial.offlinePreview ? '离线预览' : '已连接';
  if (guide === 'lost' && initial.offlinePreview) showGuide('lost');
  cancelWatch?.();
  let interrupted;
  cancelWatch = watch(render, (online) => {
    gatewayOnline=online;
    showDesktopRecovery();
    if(view==='history' && !online){
      chatRequest?.abort();
      $('history-items').replaceChildren();
      chatStatus('连接中断','请检查手机和盒子的网络连接。','重新连接');
    }
    if(online){
      if(interrupted && view==='history')syncChat();
      if(interrupted && initial.canWake && desktopPages[view]){
        wakeDesktop().then(next=>{if(next){render(next);followMobilePage()}});
      }
      clearTimeout(interrupted);
      interrupted=null;
      window.dispatchEvent(new Event('spark-online'));
    }else if(!interrupted){
      interrupted=setTimeout(()=>window.dispatchEvent(new Event('spark-disconnected')),5000);
    }
    $('connected').textContent = initial.offlinePreview ? '离线预览' : !online ? '正在重连' : state?.desktopLinked ? '桌面已连接' : initial.plansV3?.some(p=>p.native) && !joint(initial) ? '设备在线 · 未同屏' : '设备在线';
    $('connected').classList.toggle('online', online && !initial.offlinePreview);
    verifySession();
  },initial.canWake?12000:30000);
}
window.addEventListener('hashchange', () => {
  if (!$('setup').hidden) return;
  if (location.hash.startsWith('#connect')) return location.reload();
  if (!state || /^#(pin=|join=|claim$)/.test(location.hash)) location.reload();
  else {
    route();
    followMobilePage();
  }
});
$('retry-enter').onclick = () => location.reload();
enter().catch((error) => {
  if (error instanceof TypeError && /fetch|network|load failed/i.test(error.message)) {
    connectGuide('different').then(()=>location.reload());
    return;
  }
  $('loading').hidden = false;
  $('loading-state').textContent = error instanceof TypeError && /fetch|network|load failed/i.test(error.message)
    ? '暂时连不上盒子。请确认手机和盒子在同一局域网。如果盒子刚开机，请稍后重试。'
    : error.message || '暂时无法连接设备。';
  $('retry-enter').hidden = false;
  $('network-help').hidden = false;
});
