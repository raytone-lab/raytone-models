import { uniqueBudget } from './v3.js';
import { owner } from './account.js';
import { $, api, el, notice, handle } from './common.js';

const icons = {
  resolution:'M5 5H19Q22 5 22 8V16Q22 19 19 19H5Q2 19 2 16V8Q2 5 5 5Z',
  duration:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2',
  copy:'M9 9H21V21H9ZM5 15H3V3H15V5',
  edit:'M4 16L16 4L20 8L8 20L3 21ZM13 7L17 11',
  search:'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0m-2 6 6 6',
  refresh:'M20 10a8 8 0 1 0-.7 6M20 4v6h-6',
  book:'M12 6q-5-3-10-1v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  lock:'M7 10V7a5 5 0 0 1 10 0v3M5 10h14v11H5Z',

  chip:'M7 5H17Q19 5 19 7V17Q19 19 17 19H7Q5 19 5 17V7Q5 5 7 5ZM9 9H15V15H9ZM9 2V5M15 2V5M9 19V22M15 19V22M2 9H5M2 15H5M19 9H22M19 15H22',
  dialogue:'M6 4H18Q21 4 21 7V14Q21 17 18 17H10L5 21V17Q3 16.5 3 14V7Q3 4 6 4ZM7 9H17M7 12.5H13',
  terminal:'M5 4H19Q21 4 21 6V18Q21 20 19 20H5Q3 20 3 18V6Q3 4 5 4ZM7 9L10 12 7 15M13 15H17',
  wave:'M3 10V14M7.5 6V18M12 3V21M16.5 7V17M21 10V14',
  storage:'M4 6A8 3 0 1 0 20 6A8 3 0 1 0 4 6M4 6V18A8 3 0 0 0 20 18V6M4 12A8 3 0 0 0 20 12',
  screen:'M3 4H21V17H3ZM12 17V21M8 21H16',
  check:'M5 12l4 4L19 6',
  bluetooth:'M5 6l13 11-6 5V2l6 5L5 18',
  keyboard:'M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2M6 9h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M6 12h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M8 15.5h8',
  mouse:'M5 9a7 7 0 0 1 14 0v6a7 7 0 0 1-14 0ZM12 6v4',
  wifi:'M2 8Q12 0 22 8M5 12Q12 6 19 12M8 16Q12 12 16 16M12 20h.1',
  people:'M12 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M2 20a6 6 0 0 1 12 0M16 5a4 4 0 0 1 0 8M17 15q5 0 5 5',
  download:'M12 3V16M7 11L12 16 17 11M3 16V21H21V16', 
  home:'M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z',
  catalog:'M12 2 2 7 12 12 22 7ZM2 12 12 17 22 12M2 17 12 22 22 17',
  history:'M3 12a9 9 0 1 0 3-6L3 9M3 4v5h5M12 7v5l4 2',
  playground:'M4 4H20V17H10L4 21ZM8 9H16M8 12H13',
  system:'M3 7H21M3 17H21M7 4V10M16 14V20',
  moon:'M21 14A9 9 0 0 1 10 3 9 9 0 1 0 21 14Z',
  sun:'M17 12A5 5 0 1 0 7 12A5 5 0 1 0 17 12M12 1V3M12 21V23M1 12H3M21 12H23M4 4L6 6M18 18L20 20M4 20L6 18M18 6L20 4',
  video:'M3 5H16V19H3ZM16 10L22 6V18L16 14', image:'M3 3H21V21H3ZM3 17L9 11 13 15 16 12 21 17M15 8H16',
  ocr:'M3 8V3H8M16 3H21V8M3 16V21H8M16 21H21V16M3 12H21',
  music:'M9 17V5L20 3V15M9 17A3 3 0 1 1 3 17A3 3 0 1 1 9 17M20 15A3 3 0 1 1 14 15A3 3 0 1 1 20 15',
  code:'M7 6L1 12 7 18M17 6L23 12 17 18M14 3L10 21',
  rag:'M5 2H14L19 7V22H5ZM14 2V8H19M9 12H15M9 16H13',
  tts:'M3 9V15M8 5V19M13 2V22M18 7V17M23 10V14',
};
export function icon(name){
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
  const path=document.createElementNS(svg.namespaceURI,'path');
  path.setAttribute('d',icons[name] || icons.playground);svg.append(path);return svg;
}
function theme(dark){
  document.documentElement.classList.toggle('dark',dark);
  $('appearance').replaceChildren(icon(dark?'sun':'moon'));
  if(!window.matchMedia('(prefers-reduced-motion: reduce)').matches){
    $('appearance').firstElementChild.animate([{transform:'rotate(-60deg) scale(.7)'},{transform:'none'}],{duration:320,easing:'cubic-bezier(.2,.78,.2,1)'});
  }
  document.querySelector('[name=theme-color]').content=dark?'#11151d':'#ffffff';
}
function choose(select){
  if(select.disabled)return;
  const dialog=$('selection');
  const title=el('h2',select.labels[0]?.textContent || '选择');title.id='selection-title';
  const list=el('div',undefined,'sheet-list');
  list.classList.toggle('functions',select.id==='play-scene');
  dialog.replaceChildren(title,list);
  for(const option of select.options){
    if(option.hidden)continue;
    const button=el('button',option.textContent,'choice');
    if(select.id==='play-scene'){
      const symbol={chat:'dialogue',qwen4:'dialogue',reason:'chip',embedding:'search',narrate:'wave',avatar:'people',soundtrack:'music'}[option.value] || option.value;
      button.prepend(icon(symbol));
      button.dataset.sceneId=option.value;
      const badge=el('span',option.dataset.status,'scene-state');
      badge.dataset.state=option.dataset.status;
      button.append(badge);
    }
    button.disabled=option.matches(':disabled');
    button.setAttribute('aria-pressed',String(option.selected));
    button.onclick=()=>{
      dialog.close();
      if(!option.isConnected || select.disabled || option.selected)return;
      select.value=option.value;
      for(const event of ['input','change'])select.dispatchEvent(new Event(event,{bubbles:true}));
    };
    list.append(button);
  }
  dialog.showModal();dialog.querySelector('[aria-pressed=true]')?.focus();
}
export function initMobile(){
  document.documentElement.classList.toggle('native',new URLSearchParams(location.search).get('style')!=='classic');
  for(const sheet of [$('selection'), $('chat-sheet')]){
    const outside=event=>{
      const r=sheet.getBoundingClientRect();
      return event.target===sheet && (event.clientX<r.left || event.clientX>r.right || event.clientY<r.top || event.clientY>r.bottom);
    };
    let backdrop=false;
    sheet.addEventListener('pointerdown',event=>{backdrop=outside(event)});
    sheet.onclick=event=>{if(backdrop && outside(event))sheet.close();backdrop=false};
  }
  for(const back of document.querySelectorAll('#controls > section > .back')){
    const page=back.parentElement;
    const title=page.querySelector('h1');
    const bar=el('div',undefined,'page-bar');
    const wrapper=title.parentElement;
    page.prepend(bar);
    bar.append(back,title);
    if(wrapper!==page){bar.append(...wrapper.children);wrapper.remove()}
    back.setAttribute('aria-label','返回');
    page.classList.add('subpage');
  }

  theme(localStorage.getItem('raytone-dark')==='true');
  $('appearance').onclick=()=>{theme(!document.documentElement.classList.contains('dark'));localStorage.setItem('raytone-dark',document.documentElement.classList.contains('dark'))};
  document.querySelectorAll('nav [data-view]').forEach(link=>link.prepend(icon(link.dataset.view==='history'?'dialogue':link.dataset.view)));
  document.querySelectorAll('[data-symbol]').forEach(row=>row.prepend(icon(row.dataset.symbol)));

  for(const id of ['play-scene','resident-choice','security']){
    const select=$(id),button=el('button','','picker');button.type='button';
    button.setAttribute('aria-haspopup','dialog');button.onclick=()=>choose(select);
    if(id==='play-scene'){
      const toolbar=el('div',undefined,'task-tools');
      toolbar.append(button);
      select.after(toolbar);
    }else select.after(button);
    select.classList.add('enhanced');select.tabIndex=-1;
    const sync=()=>{button.textContent=select.selectedOptions[0]?.textContent || '请选择';button.disabled=select.disabled;button.setAttribute('aria-label',`${select.labels[0]?.textContent} ${button.textContent}`)};
    select.addEventListener('change',sync);select.addEventListener('sync-picker',sync);select.addEventListener('focus',()=>button.focus());
    new MutationObserver(sync).observe(select,{childList:true,attributes:true});
    window.addEventListener('hashchange',()=>queueMicrotask(sync));sync();
  }
  $('compose-actions').insertBefore($('verify-tools'),$('send'));
  $('verify-tools').append(document.querySelector('.task-tools'));
  const chatHeading=el('div',undefined,'chat-heading');
  $('task-title').before(chatHeading);
  chatHeading.append($('task-title'),$('verify-model'));
  const pending=el('div');
  pending.id='pending-turn';
  pending.hidden=true;
  pending.append(el('p','','bubble'),el('div',undefined,'typing'));
  $('transcript').append($('play-output'),pending,$('run-info'),$('output-performance'));
  $('play-output').prepend($('result-prompt'));
  $('attach').onclick=()=>$('ocr-file').click();
  const viewport = window.visualViewport;
  const style = document.documentElement.style;
  let frame;
  function resizeChat(){
    cancelAnimationFrame(frame);
    frame=requestAnimationFrame(()=>{
      // iOS can pan the visual viewport separately from resizing it.
      style.setProperty('--chat-height',`${viewport?.height || window.innerHeight}px`);
      style.setProperty('--chat-top',`${viewport?.offsetTop || 0}px`);
    });
  }
  viewport?.addEventListener('resize',resizeChat);
  viewport?.addEventListener('scroll',resizeChat);
  window.addEventListener('resize',resizeChat);
  window.addEventListener('pageshow',resizeChat);
  $('playground').addEventListener('focusin',resizeChat);
  $('playground').addEventListener('focusout',resizeChat);
  resizeChat();
  $('switching').oncancel=event=>event.preventDefault();
}
let signature='',timeout,elapsedTimer;
export function startSwitch(name){
  clearInterval(elapsedTimer);
  clearTimeout(timeout);
  const started=performance.now();
  const dial=$('switching').querySelector('.orbit');
  dial.textContent='0 s';
  elapsedTimer=setInterval(()=>{dial.textContent=Math.floor((performance.now()-started)/1000)+' s'},1000);
  $('switch-title').textContent=name;
  $('switching').querySelector('p').textContent='正在提交…';
  $('switching').showModal();
  timeout=setTimeout(()=>{endSwitch();notice('等待设备超时，请刷新确认模型状态。')},120000);
}
export function endSwitch(){clearInterval(elapsedTimer);clearTimeout(timeout);$('switching').close()}
let inspectedId, previewRequest, previewSource;
const memoryTones={
  chat:'#789cf5',coder:'#789cf5',vision:'#789cf5',image:'#a68be8',video:'#ef997b',
  asr:'#58bfa8',tts:'#65b9d8',ocr:'#ddb568',embedding:'#8889da',rerank:'#8889da',music:'#d989a9',
};
const previewRoles={'文本':'chat','编程':'coder','生图':'image','视频':'video','语音识别':'asr','语音合成':'tts','OCR':'ocr','嵌入':'embedding','重排':'rerank','音乐':'music'};
function showProfile(plan,reveal=false){
  const parts=$('scene-parts');
  for(const tile of $('scene-list').children){
    tile.querySelector('.scene-inspect').setAttribute('aria-pressed',String(tile.dataset.group===plan?.id));
  }
  parts.hidden=!plan;
  if(!plan)return;
  const signature=JSON.stringify([plan.id,plan.name,plan.peak,plan.disk,plan.members,plan.problem]);
  if(parts.dataset.rows!==signature){
    parts.dataset.rows=signature;
    const heading=el('div',undefined,'parts-heading');
    heading.append(sceneIcon(plan.id,plan.symbol),el('b',plan.name),el('small',plan.members.length+' 个模型'),
      el('strong',plan.peak.toFixed(plan.native?1:2)+(plan.native?' GiB':' G')));
    const rows=plan.members.map((member,index)=>{
      const row=el('div',undefined,'parts-row');
      const model=el('div');
      model.append(el('b',member.title),el('small',member.engine || '—'));
      const meter=el('span',undefined,'parts-meter');
      const share=plan.peak>0?Math.min(100,100*member.gib/plan.peak):0;
      const role=previewRoles[member.type] || member.type;
      meter.style.setProperty('--tone',memoryTones[role] || '#8799b5');
      meter.style.setProperty('--share',share+'%');
      meter.style.setProperty('--delay',index*32+'ms');
      meter.setAttribute('role','img');
      meter.setAttribute('aria-label',`占预计内存 ${share.toFixed(1)}%`);
      row.title=meter.getAttribute('aria-label');
      row.append(model,meter,el('span',member.gib.toFixed(1)+' GiB'));
      return row;
    });
    parts.replaceChildren(heading,...rows);
    if(plan.problem)parts.append(el('small',plan.problem));
    else if(!rows.length)parts.append(el('small','盒子暂未提供此场景的模型信息'));
    if(!plan.native)parts.append(el('small',`磁盘（含引擎）${plan.disk.toFixed(2)} G · 去重 ${uniqueBudget.count} 款，内存 ${uniqueBudget.memory.toFixed(2)} G，磁盘 ${uniqueBudget.disk.toFixed(2)} G`));
    if(!matchMedia('(prefers-reduced-motion: reduce)').matches){
      for(const animation of parts.getAnimations())animation.cancel();
      parts.animate([{opacity:.24,transform:'translateY(12px)'},{opacity:1,transform:'none'}],{duration:340,easing:'cubic-bezier(.2,.75,.25,1)'});
    }
  }
  if(reveal){
    const bounds=parts.getBoundingClientRect();
    const offset=bounds.top+Math.min(bounds.height,160)-document.querySelector('nav').getBoundingClientRect().top+12;
    if(offset>0)window.scrollBy({top:offset,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
  }
}
async function inspectProfile(id){
  const {plans,linked}=previewSource;
  inspectedId=id;
  showProfile(plans.find(plan=>plan.id===id),true);
  if(!linked)return;
  const request=(previewRequest || Promise.resolve()).catch(()=>{}).then(()=>{
    if(id===inspectedId)return api('/api/desktop',{op:'page',page:'recipes',scenePreview:id});
  });
  previewRequest=request;
  try{await request}finally{if(previewRequest===request)previewRequest=null}
}
export function updateMobile(state,posting,toggle,desktop){
  if($('switching').open){
    $('switching').querySelector('p').textContent=state.phase || '正在切换…';
    if(!posting&&!state.busy)endSwitch();
  }
  const plans=state.plansV3;
  const active=plans.find(p=>state.offlinePreview?p.id===(desktop===undefined?previewId:desktop?.active):p.profileId && p.profileId===state.profile);
  previewSource={plans,linked:state.desktopLinked && Object.hasOwn(state,'scenePreview')};
  if(previewSource.linked && !previewRequest)inspectedId=state.scenePreview;
  const key=JSON.stringify(plans.map(p=>[p.id,p.name,p.symbol]));
  if(signature!==key){
    signature=key;
    $('scene-list').replaceChildren(...plans.map(p=>{
      const tile=el('div',undefined,'scene-tile');
      tile.dataset.group=p.id;
      tile.hidden=p.id==='all';
      const inspect=el('button',undefined,'scene-inspect');
      inspect.setAttribute('aria-controls','scene-parts');
      inspect.onclick=handle(()=>inspectProfile(p.id));
      const control=el('button',undefined,'scene-toggle');
      control.setAttribute('role','switch');
      control.setAttribute('aria-label',p.name);
      control.append(el('i',undefined,'toggle-track'));
      control.onclick=handle(()=>toggle(p.id));
      const foot=el('span',undefined,'scene-foot');
      foot.append(sceneIcon(p.id,p.symbol));
      inspect.append(el('b',p.name),foot);
      tile.append(inspect,control);
      return tile;
    }));
  }
  for(const tile of $('scene-list').children){
    const control=tile.querySelector('.scene-toggle');
    control.setAttribute('aria-checked',String(!state.sceneLoad && tile.dataset.group===active?.id));
    control.disabled=posting || state.busy || !owner() || desktop===null || !!desktop?.pending;
  }
  const title=$('profile-name');
  if(!pending)title.replaceChildren(active?sceneIcon(active.id,active.symbol):'',active?.name || '未启用场景');
  $('studio-cover').style.filter=`hue-rotate(${{daily:-48,code:52,media:153,kb:-22}[pending?.plan.id||active?.id]||0}deg)`;
  if(desktop!==undefined){
    const count=desktop?.models.filter(m=>m.status==='running').length;
    $('activity').textContent=desktop?`${count} 个模型运行中`:'等待桌面连接';
    if(!desktop){$('memory').textContent='—';$('meter').value=0;}
  }else if(state.offlinePreview){
    state.previewPlan=previewId;
    state.previewRuns=[...previewRuns];
    $('activity').textContent=previewRuns.size?previewRuns.size+' 个模型运行中':'设备空闲';
    const models=plans.flatMap(p=>p.members);
    const used=(active?.peak ?? 0)+[...previewRuns].filter(key=>!active?.members.some(m=>m.key===key)).reduce((sum,key)=>sum+models.find(m=>m.key===key).gib,0);
    const free=Math.max(0,state.memory.total-used);
    $('memory').textContent=`${free.toFixed(1)} / ${state.memory.total} GiB`;
    $('meter').value=100*free/state.memory.total;
  }
  $('activity').previousElementSibling.textContent=pending?'组合模型':'模型状态';
  $('memory').previousElementSibling.textContent=pending?'规划占用':'可用内存';
  if(pending){
    $('activity').textContent=pending.plan.members.length+' 个模型';
    $('memory').textContent=pending.plan.peak.toFixed(2)+' GiB';
  }
  showProfile(plans.find(plan=>plan.id===inspectedId) || pending?.plan || active);
}
let previewId='daily';
const previewRuns=new Set(['q4ple']);
export function togglePreview(plan){
  previewId=previewId===plan.id?'':plan.id;
  previewRuns.clear();
  if(previewId)for(const m of plan.members)previewRuns.add(m.key);
}
export function previewModel(key,plans){
  if(previewRuns.has(key)){
    previewRuns.delete(key);
    if(plans.find(p=>p.id===previewId)?.members.some(m=>m.key===key))previewId='';
  }else previewRuns.add(key);
}

export function sceneStatus(scene,state){
  if(state.scene===scene.id && state.busy){
    const stage=state.progress?.stage || state.phase || '';
    return /启动|加载|预热|loading|starting|warmup/i.test(stage)?'启动中':'使用中';
  }
  if(state.scene===scene.id && state.queue?.position)return '排队中';
  if(scene.running)return '已启动';
  if(!scene.ready)return '未就绪';
  return scene.pipeline || scene.slot==='job'?'按需加载':'未启动';
}
export function sceneGroups(state){
  const available=new Map(state.scenes.map(scene=>[scene.id,scene]));
  return state.plansV3.map(plan=>{
    const members=plan.members.map(m=>({...m,scene:available.get(m.sceneId)}));
    return {...plan,members,scenes:members.filter(m=>m.testable && m.scene?.ready).map(m=>m.scene)};
  });

}
// Separate strokes keep the two colours from painting over each other.
const scenePaths={
  all:['M4 3h5q1 0 1 1v5q0 1-1 1H4q-1 0-1-1V4q0-1 1-1ZM4 14h5q1 0 1 1v5q0 1-1 1H4q-1 0-1-1v-5q0-1 1-1ZM15 14h5q1 0 1 1v5q0 1-1 1h-5q-1 0-1-1v-5q0-1 1-1Z','M17.5 3a3.5 3.5 0 1 1 0 7a3.5 3.5 0 1 1 0-7Z'],
  daily:['M6 3.5h12a3.5 3.5 0 0 1 3.5 3.5v7a3.5 3.5 0 0 1-3.5 3.5h-8L5 21v-3.65A3.5 3.5 0 0 1 2.5 14V7A3.5 3.5 0 0 1 6 3.5Z','M7 9h10M7 12.5h6'],
  code:['M7 7l-5 5 5 5M17 7l5 5-5 5','M14 4l-4 16'],
  fun:['M6 4h12a3.5 3.5 0 0 1 3.5 3.5v9A3.5 3.5 0 0 1 18 20H6a3.5 3.5 0 0 1-3.5-3.5v-9A3.5 3.5 0 0 1 6 4Z','M10 8.5l5.5 3.5-5.5 3.5Z'],
  kb:['M2 4h4v16H2ZM9 4h4v16H9Z','M15.5 5.5l3.7-.8 3 14.5-3.7.8Z'],
};
function sceneIcon(id,symbol){
  const paths=scenePaths[id==='media'?'fun':id];
  const svg=icon(symbol);
  if(paths)svg.replaceChildren(...paths.map(d=>{
    const path=document.createElementNS(svg.namespaceURI,'path');
    path.setAttribute('d',d);
    return path;
  }));
  return svg;
}

function startSceneClock(clock,started){
  const tick=()=>{
    const sec=Math.floor((performance.now()-started)/1000);
    const text=[Math.floor(sec/60),sec%60].map(n=>String(n).padStart(2,'0')).join(':');
    if(clock.textContent!==text){
      const old=clock.textContent;
      clock.replaceChildren(...[...text].map((c,i)=>el('b',c,c===old[i]?'':'roll')));
    }
  };
  tick();
  return setInterval(tick,100);
}

let pending;
export function beginRecipe(plan,stop,preview,elapsed=0){
  const started=performance.now()-elapsed;
  const duration=preview?(stop?800:15500):0;
  const tile=$('scene-list').querySelector(`[data-group="${plan.id}"]`);
  const label=el('span',plan.name,'wave-title');
  const stars=el('span',undefined,'scene-stars');
  stars.setAttribute('aria-hidden','true');
  stars.append(el('i'),el('i'),el('i'));
  $('profile-name').replaceChildren(sceneIcon(plan.id,plan.symbol),label,stars);
  const line=el('div',undefined,'load-line');
  const track=el('div',undefined,'load-track');
  const bar=el('div');
  const value=el('output',stop?'关闭中':'启动中');
  track.append(bar);line.append(track,value);
  $('meter').after(line);
  const indicator=stop?el('span',value.textContent,'scene-stopping'):el('time',undefined,'scene-clock');
  tile.querySelector('.scene-foot').append(indicator);
  tile.classList.add('pending');
  $('home').classList.add('changing');
  $('scene-list').setAttribute('aria-busy','true');
  const lockedNodes=[...document.querySelectorAll('header,nav,#home a')].filter(n=>!n.inert);
  lockedNodes.forEach(n=>n.inert=true);
  const timer=stop?null:startSceneClock(indicator,started);
  const dispose=sceneSweep(track,bar,value,plan.id,started,preview&&!stop?15000:0);
  pending={plan,stop};
  return {duration,update(progress){
    if(!stop && Number.isFinite(progress)){
      value.textContent=Math.floor(progress*100)+'%';
      bar.style.width=(progress*100)+'%';bar.style.marginLeft='0';
      bar.dataset.measured='true';
    }
  },finish(){
    dispose();clearInterval(timer);pending=null;
    lockedNodes.forEach(n=>n.inert=false);
    $('scene-list').removeAttribute('aria-busy');
    $('home').classList.remove('changing');
    tile.classList.remove('pending');indicator.remove();line.remove();
  }};
}

// Match SceneRecipesPage's moving flare. Only timed previews have a known percentage.
function sceneSweep(track,bar,value,id,start,duration){
  const hue={all:213,daily:171,code:255,media:11,kb:195}[id]??213;
  const glow=`hsl(${hue} 100% 57%)`,light=`hsl(${hue} 100% 79%)`;
  bar.style.background=`hsl(${hue} 82% 61%)`;
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const canvas=el('canvas');
  canvas.setAttribute('aria-hidden','true');
  track.append(canvas);
  const ctx=canvas.getContext('2d');
  const digits=el('span');
  if(duration)value.replaceChildren(digits,'%');
  let frame,last=-1;
  function flare(x,w,h,color,opacity=1){
    ctx.save();ctx.translate(x,0);ctx.scale(w/2,h/2);
    const g=ctx.createRadialGradient(0,0,0,0,0,1);
    // Fade the original hue, not transparent black, so overlapping flares stay luminous.
    g.addColorStop(0,color);g.addColorStop(1,color.replace(')', ' / 0)'));
    ctx.globalAlpha*=opacity;ctx.fillStyle=g;ctx.fillRect(-1,-1,2,2);ctx.restore();
  }
  function draw(now){
    const elapsed=Math.max(0,now-start);
    const phase=duration?Math.min(1,elapsed/duration):(1-Math.cos((elapsed%1850)*Math.PI/1850))/2;
    const pct=Math.floor(phase*100);
    if(duration && pct!==last){
      const prev=String(last).padStart(3),next=String(pct).padStart(3);
      digits.replaceChildren(...[...next].map((c,i)=>el('i',c,c!==prev[i]?'roll':'')));
      last=pct;
    }
    if(!bar.dataset.measured)bar.style.width=(duration?phase*100:Math.min(phase*100,26))+'%';
    if(!duration&&!bar.dataset.measured)bar.style.marginLeft=Math.max(0,phase*100-26)+'%';
    if(!reduced && ctx){
      const width=track.getBoundingClientRect().width,ratio=Math.min(3,Math.max(2,devicePixelRatio));
      if(canvas.width!==Math.round((width+100)*ratio)){
        canvas.width=Math.round((width+100)*ratio);canvas.height=50*ratio;
      }
      ctx.setTransform(canvas.width/(width+100),0,0,canvas.height/50,0,0);ctx.clearRect(0,0,width+100,50);
      ctx.translate(50+width*phase,25);
      const speed=Math.sin(phase*Math.PI),w=Math.min(54,width*.18)*speed;
      const intensity=Math.min(1,speed*8);
      ctx.globalCompositeOperation='lighter';
      ctx.globalAlpha=intensity;
      flare(-w*.28,w+8,23,glow,.36);
      flare(-w*.38,w+6,7,glow,.62);
      flare(0,16,12,light,.72);
      const white='hsl(0 0% 100%)';
      flare(-3,23,3,white,.96);
      flare(0,5,6,white);
      for(let i=0;i<8;i++){
        const age=(phase*15+i*.618)%1;
        ctx.globalAlpha=intensity*Math.sin(age*Math.PI)*(1-age)*.88;
        ctx.fillStyle=i%3?light:white;
        ctx.beginPath();
        ctx.arc(-w*age*.85,Math.sin(i*8)*(1+age*8),.85,0,2*Math.PI);
        ctx.fill();
      }
    }
    if(!duration||phase<1)frame=requestAnimationFrame(draw);
  }
  draw(performance.now());
  return ()=>cancelAnimationFrame(frame);
}
