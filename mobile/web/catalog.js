import { $, api, el, handle, spec } from './common.js';
import { owner } from './account.js';
import { modelBrand, marks } from './model-logos.js';

function addModelLogo(head, model) {
  const brand = modelBrand(model.name || model.repo || '');
  if (!brand) return;
  const logo = el('span', undefined, 'model-logo');
  const keys = brand === 'raytone' ? ['raytone-symbol-color','raytone-symbol-reverse'] : [brand];
  for (const key of keys) {
    const img = new Image();
    img.alt = '';
    img.onerror = () => logo.remove();
    img.src = marks[key];
    if (keys.length === 1 && img.src.startsWith('data:image/svg')) img.className = 'mono';
    logo.append(img);
  }
  head.prepend(logo);
}

let inventory;
let previewKey;
let request;
let version = 0;
let signature = '';

export async function loadCatalog(render) {
  if (request) return request;
  $('refresh-models').disabled = true;
  const atVersion=version;
  request = api('/api/models')
    .then((data) => {
      if(version!==atVersion)return;
      previewKey=undefined;
      inventory = data.models;
      version++;
      render();
    })
    .catch((error) => {
      if (!inventory)
        $('catalog-body').replaceChildren(
          el('p', '模型清单暂时无法读取。请点刷新重试。'),
        );
      throw error;
    })
    .finally(() => {
      request = null;
      $('refresh-models').disabled = false;
    });
  return request;
}

function diskSize(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '';
  return value >= 1
    ? value.toFixed(1) + ' GiB'
    : Math.round(value * 1024) + ' MiB';
}

const inventoryLabels = {
  downloading: '下载中',
  ready: '已安装',
  installed: '已安装',
  available: '已安装',
  partial: '部分文件就绪',
  incomplete: '部分文件就绪',
  missing: '待补齐',
  running: '运行中',
  stopped: '已停止',
  idle: '已安装',
  starting: '正在启动',
  unsupported: '未关联配方',
};

function card(model, state, run, locked) {
  const bound = (model.scenes || [])
    .map((id) => state.scenes.find((x) => x.id === id))
    .filter(Boolean);
  const active = model.status === 'running' || !state.modelInventory && bound.some((item) => item.running && !item.pipeline);
  const startable=bound.some(item=>item.ready && !item.running && (item.slot!=='job'||item.manualStart) && !item.pipeline);
  const unavailable=['missing','partial','incomplete','starting','downloading'].includes(model.status);
  const job =
    bound.length > 0 &&
    bound.every((item) => (item.slot === 'job' && !item.manualStart) || item.pipeline);
  const node = el('details', undefined, 'model-card');
  node.dataset.key=model.repo || model.name;
  node.dataset.active=String(active);
  node.dataset.ready=String(owner() && !active && startable && !unavailable);
  const plans=state.plansV3.filter(p=>model.plans?.includes(p.id)||p.members.some(m=>(model.key && model.key===m.key) || (m.sceneId && model.scenes?.includes(m.sceneId)))).map(p=>p.name);
  const profiles=(state.profiles||[]).filter(p=>model.profiles?.includes(p.id));
  node.dataset.search=[model.name,model.role,...plans,...profiles.map(p=>p.title), model.format, model.quant, ...bound.map(item=>item.title),owner()?model.repo:''].join(' ').toLowerCase();
  node.name='models';
  const summary=el('summary');
  node.append(summary);
  const head = el('div', undefined, 'model-head');
  head.append(
    el('h3', model.name || model.repo),
    el(
      'span',
      active
        ? '运行中'
        : unavailable ? inventoryLabels[model.status]
        : bound.length && !bound.some(item=>item.ready) ? '未就绪'
        : job ? '按需加载'
        : startable && owner() ? '可启动'
        : inventoryLabels[model.status] || model.status || '状态未知',
      active ? 'model-status on' : 'model-status',
    ),
  );
  const copy=el('div',undefined,'model-copy');
  copy.append(head.firstElementChild);
  head.prepend(copy);
  addModelLogo(head, model);
  summary.append(head);
  const details = [model.revision?.slice(0,8),model.quant].filter(
    Boolean,
  );
  const context=model.context_length ?? model.context;

  if(plans.length || bound.length)details.unshift(plans.join(' / ') || bound[0].title);
  if(model.status==='downloading' && Number.isFinite(model.percent))details.push(model.percent+'%');
  if(details.length)copy.append(el('p',details.join(' · '),'model-meta'));



  const metrics=el('span',undefined,'library-metrics');
  for(const [label,value] of [['格式',model.format],['磁盘',diskSize(model.disk_gib)],context?['上下文',context]:['文件',model.files]]){
    if(!value)continue;
    const cell=el('span');
    cell.append(el('small',label),el('b',value));
    metrics.append(cell);
  }
  if(metrics.children.length)summary.append(metrics);
  const controls=el('span',undefined,'library-buttons');
  if(state.offlinePreview && (model.key||model.plans)){
    const button=el('button',active?'停止':'运行',active?'stop':'prepare');
    const blocked=!active && (unavailable || model.role==='draft' || model.format==='diffusion');
    node.dataset.ready=String(!active&&!blocked);
    button.disabled=locked||blocked;
    if(blocked && model.format==='diffusion')button.textContent='配方启动';
    button.onclick=handle(e=>{e.preventDefault();return run('preview-model',model);});
    controls.append(button);
  }
  const seen = new Set();
  const actions = el('div', undefined, 'model-actions');
  for (const item of bound) {
    const link = el('a', item.ready ? (bound.length===1?'验证模型':item.title) : item.title+' · 查看条件','launch');
    link.href = (item.ready?'#play/':'#scene/') + item.id + (item.ready?'/models':'');
    if(item.testable!==false && !unavailable)actions.append(link);
    if (
      !owner() ||
      (item.slot === 'job' && !item.manualStart) ||
      (item.running && item.canStop===false) ||
      item.pipeline ||
      seen.has(item.recipe)
    )
      continue;
    seen.add(item.recipe);
    const button = el('button', item.running ? '停止模型' : '启动模型');
    button.className=item.running?'stop':'prepare';
    button.disabled = locked || (!item.running && (!item.ready || unavailable));
    button.onclick = handle(() => run(item.running ? 'stop' : 'preload', item));
    if(!controls.children.length && (item.running || !active)){
      button.textContent=item.running?'停止':'运行';
      button.addEventListener('click',e=>e.preventDefault());
      controls.append(button);
    }else actions.append(button);
    if (!state.modelInventory && !state.offlinePreview && item.running && item.slot === 'chat') {
      const bench = el('button', '快速压测');
      bench.className='benchmark';
      bench.disabled = locked;
      bench.onclick = handle(() => run('bench', item));
      actions.append(bench);
    }
  }
  if(owner())for(const profile of profiles.filter(p=>!bound.some(s=>s.recipe===p.id))){
    const link=el('a',profile.title,'launch');
    link.href='#profile/'+profile.id;
    actions.append(link);
  }
  if (actions.children.length) node.append(actions);
  const detailLabel=el('span','模型详情');
  controls.append(detailLabel);
  summary.append(controls);
  node.ontoggle=()=>detailLabel.textContent=node.open?'收起详情':'模型详情';
  const facts = el('dl', undefined, 'model-basics');
  const rows = [
    ['用途', bound.map(item => item.title).join('、') || (model.role !== 'model' && model.role)],
    ['标准场景',plans.join('、')],
    ['版本',model.revision],['引擎',model.engine],['端口',model.port],
    ['文件数',model.files],['首字延迟',Number.isFinite(model.first_token_s) && model.first_token_s+' 秒'],
    ['模型格式', model.format],
    ['量化精度', model.quant],
    ['磁盘占用', diskSize(model.disk_gib)],
    ['上下文长度', context],
    ['来源', owner() && model.repo],
    ['组件', owner() && model.components?.join('、')],
  ].filter(([, value]) => value);
  if (rows.length) {
    spec(facts, rows);
    node.append(facts);
  } else if (!actions.children.length) {
    const plain = el('article', undefined, 'model-card static-model');
    Object.assign(plain.dataset, node.dataset);
    plain.append(...summary.children);
    return plain;
  }
  return node;
}

export function renderCatalog(state, run, posting, desktop) {
  if(desktop!==undefined){
    state={...state,modelInventory:desktop?.models||[]};
    posting=posting||!!desktop?.pending;
  }
  if(Array.isArray(state.modelInventory) && JSON.stringify(inventory)!==JSON.stringify(state.modelInventory)){
    inventory=state.modelInventory;
    version++;
  }
  if(desktop===undefined && state.offlinePreview && previewKey!==JSON.stringify(state.previewRuns)){
    previewKey=JSON.stringify(state.previewRuns);
    const disk={q38:22.2,img_z:9.8,asr_sv:.9,tts_kok:.3,q4ple:44.5,mus_acem:9.39,vid_h3:40.6,emb_gemma:1.4,rr:2.2,ocr_pp:.03};
    const members=new Map(state.plansV3.flatMap(p=>p.members.map(m=>[m.key,m])));
    inventory=[...members.values()].map(m=>({name:m.title,engine:m.engine,role:m.type,
      disk_gib:disk[m.key],quant:'BF16',files:1,context:['q38','q4ple','nemo','muse'].includes(m.key)?32768:null,
      format:['img_z','vid_h3'].includes(m.key)?'diffusion':'safetensors',
      status:state.previewRuns.includes(m.key)?'running':'ready',key:m.key,scenes:[]}));
    version++;
  }
  if (!inventory) return;
  const key = JSON.stringify([
    version,state.plansV3,state.profiles?.map(p=>[p.id,p.title]),owner(),
    state.busy,
    posting,
    state.scenes.map((s) => [s.id, s.ready, s.running]),
    state.external,
    state.performance,
  ]);
  if (key === signature) return;
  signature = key;
  const opened=$('catalog-body').querySelector('.model-card[open]')?.dataset.key;
  const blocks = [];
  const running=new Set(state.scenes.filter(s=>s.running&&!s.pipeline).map(s=>s.id));
  for (const [heading, associated] of [
    ['运行中', 'active'],
    ['配方模型', 'idle'],
    ['其他模型', 'other'],
  ]) {
    const entries = inventory.filter(
      (model) =>
        (model.status==='running' || !state.modelInventory && model.scenes?.some(id=>running.has(id))?'active':model.plans?.length||model.key||model.scenes?.length||model.profiles?.length?'idle':'other') === associated &&
        (owner() ||
          model.scenes?.some((id) => state.scenes.some((s) => s.id === id))),
    );
    if (!entries.length) continue;
    const group=el('div', undefined, 'model-group');
    group.dataset.kind=associated;
    group.dataset.title=heading;
    group.append(el('h2', heading));
    blocks.push(group);
    for (const model of entries)
      group.append(card(model, state, run, state.busy || posting));
  }
  if (!blocks.length) blocks.push(el('p', '当前没有发现本地模型。', 'muted'));
  if (!state.modelInventory && state.external.length) {
    blocks.push(
      el('h2', '系统服务'),
      el('p', state.external.join('、'), 'muted'),
    );
  }
  const visible=inventory.filter(m=>owner() || m.scenes?.some(id=>state.scenes.some(s=>s.id===id)));
  const storage=visible.length && visible.every(m=>Number.isFinite(m.disk_gib))?diskSize(visible.reduce((sum,m)=>sum+m.disk_gib,0)):'';
  const count=blocks.find(b=>b.dataset.kind==='active')?.querySelectorAll('.model-card').length||0;
  $('library-summary').textContent=[`${visible.length} 个模型`,`${count} 个运行中`,storage].filter(Boolean).join(' · ');
  $('catalog-body').replaceChildren(...blocks);
  if(opened)for(const block of $('catalog-body').querySelectorAll('.model-card'))if(block.dataset.key===opened)block.open=true;
  filterModels();
}

function filterModels(){
  const query=$('model-search').value.trim().toLowerCase();
  const filter=$('model-tabs').querySelector('[aria-pressed=true]').dataset.filter;
  let total=0;
  for(const group of $('catalog-body').querySelectorAll('.model-group')){
    let count=0;
    for(const item of group.querySelectorAll('.model-card')){
      item.hidden=!item.dataset.search.includes(query) || (filter!=='all' && item.dataset[filter]!=='true');
      if(!item.hidden)count++;
    }
    group.hidden=!count;
    total+=count;
    const title=group.querySelector('h2');
    title.textContent=group.dataset.title+' · '+count;
  }
  $('no-match').hidden=total>0 || !$('catalog-body').querySelector('.model-group');
}
$('model-search').oninput=filterModels;
for(const button of $('model-tabs').children)button.onclick=()=>{
  $('model-tabs').style.setProperty('--index',[...$('model-tabs').children].indexOf(button));
  for(const option of $('model-tabs').children)option.setAttribute('aria-pressed',String(button===option));
  filterModels();
};

const layout=$('model-layout');
const glyph=layout.querySelector('path');
const listPath=glyph.getAttribute('d');
export function setModelLayout(compact){
  $('catalog-body').classList.toggle('compact',compact);
  layout.setAttribute('aria-pressed',String(compact));
  layout.setAttribute('aria-label',compact?'切换到卡片视图':'切换到列表视图');
  glyph.setAttribute('d',compact?'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z':listPath);
};
