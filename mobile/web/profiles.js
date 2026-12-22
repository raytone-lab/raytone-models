import { $, api, el, handle, spec } from './common.js';
import { owner } from './account.js';

const gib = (value) =>
  Number.isFinite(value) ? Number(value.toFixed(1)) + ' GiB' : '待核实';

function size(value) {
  if (!Number.isFinite(value)) return '待核实';
  if (value > 0 && value < 2 ** 30) return Math.ceil(value / 2 ** 20) + ' MiB';
  return gib(value / 2 ** 30);
}

export function hasProfiles(state) {
  return owner() && Boolean(state.profiles?.length);
}

export function profileById(state, id = state.profile) {
  return hasProfiles(state) && state.profiles.find((p) => p.id === id);
}

function entry(href, title, description, badge = '') {
  const link = el('a', undefined, 'menu settings-link');
  link.href = href;
  const copy = el('span');
  copy.append(el('b', title), el('small', description));
  link.append(copy);
  if (badge) link.append(el('strong', badge, 'model-status'));
  const chevron = el('i', '›');
  chevron.setAttribute('aria-hidden', 'true');
  link.append(chevron);
  return link;
}

function budget(profile, {total}) {
  const peak = profile.peak_gib;
  const base = profile.base_gib ?? (profile.warm?.length === 0 ? 0 : NaN);
  // MODEL-UI-HANDOFF specifies a 16 GiB planning reserve on the 120 GiB box.
  const estimated = profile.reserve_gib == null && Math.round(total) === 120;
  const reserve = estimated ? 16 : profile.reserve_gib;
  const spare = Number.isFinite(reserve) && Number.isFinite(peak) ? total - peak - reserve : NaN;
  const parts = [base, Number.isFinite(peak) ? peak - base : NaN, spare, reserve];
  const labels = ['开机常驻', '按需增加', '额外余量', '系统预留'];
  const chart = el('div', undefined, 'budget-meter');
  chart.setAttribute('aria-hidden', 'true');
  const names = el('div', undefined, 'budget-legend');
  parts.forEach((amount, index) => {
    const bar = el('span');
    bar.style.flexGrow = Number.isFinite(amount) ? Math.max(0, amount) : 0;
    chart.append(bar);
    names.append(el('span', labels[index] + ' ' + gib(Math.max(0, amount))));
  });
  const card = $('profile-budget');
  card.replaceChildren(el('b', '模型峰值预算 ' + gib(peak)), names);
  if (estimated) card.append(el('small', '系统预留按 16 GiB 估算'));
  if (spare < 0) card.append(el('small', '超出预算 ' + gib(-spare)));
  if (parts.every(Number.isFinite) && spare >= 0) card.append(chart);
}

function profileList(state) {
  const list = $('profile-list');
  const version = JSON.stringify([
    state.profile,
    state.profiles.map((p) => [
      p.id,
      p.title,
      p.summary,
      p.ready,
      p.running,p.disk_gib,p.base_gib,
      p.peak_gib,
    ]),
  ]);
  if (list.dataset.version === version) return;
  list.dataset.version = version;
  list.replaceChildren(
    ...state.profiles.map((profile) => {
      const active = profile.id === state.profile;
      const link = entry(
        '#profile/' + profile.id,
        profile.title,
        profile.summary,
        active ? '当前组合' : profile.running ? '运行中' : !profile.ready ? '暂不可用' : '',
      );
      link.firstChild.append(
        el(
          'small',
          state.modelInventory ? `内存 ${gib(profile.peak_gib)} · 磁盘 ${gib(profile.disk_gib)}` : (profile.base_gib ? '常驻 ' + gib(profile.base_gib) : '全按需') +
            ' · 峰值预算 ' +
            gib(profile.peak_gib),
          'budget-caption',
        ),
      );
      if (active) link.setAttribute('aria-current', 'true');
      return link;
    }),
  );
}

let options, plansRequest;

function plans() {
  if (!plansRequest) {
    plansRequest = api('/api/plans')
      .then((data) => {
        options = new Map(data.candidates.map((c) => [c.id, c]));
        return data;
      })
      .finally(() => {
        plansRequest = null;
      });
  }
  return plansRequest;
}

async function expansions(profile) {
  const box = $('profile-options');
  box.replaceChildren();
  if (!profile.options?.length) return;
  if (!options) {
    try {
      await plans();
    } catch {
      if ($('profile-title').dataset.id === profile.id)
        box.append(entry('#plans', '扩展场景', '查看候选模型和下载方案'));
      return;
    }
  }
  if ($('profile-title').dataset.id !== profile.id) return;
  const targets = profile.options.map((id) => options.get(id)).filter(Boolean);
  if (!targets.length) return;
  box.replaceChildren(el('h2', '可选扩展 · 待安装'));
  for (const target of targets)
    box.append(
      entry(
        '#plans/' + target.id,
        target.title,
        target.model + ' · ' + size(target.size_bytes),
      ),
    );
}

export function warmNames(profile, state) {
  return profile.warm.map(
    (id) =>
      state.scenes.find((s) => s.recipe === id && !s.pipeline)?.title || id,
  );
}

function executionModels(scene, state) {
  if (!scene.requires?.length) return scene.model;
  return [scene.recipe, ...scene.requires]
    .map(
      (key) =>
        state.scenes.find((row) => row.recipe === key && !row.pipeline)
          ?.model || key,
    )
    .join(' → ');
}

function profileDetail(state, profile, locked) {
  const active = profile.id === state.profile;
  const ready = profile.warm.every((key) =>
    key === profile.resident
      ? state.active.chat === key && state.published_model
      : state.active.embedding === key && state.published_embedding === key,
  );
  const scenes = profile.scenes
    .map((id) => state.scenes.find((s) => s.id === id))
    .filter(Boolean);
  const version = JSON.stringify([
    profile.disk_gib,profile.conflicts,profile.id,
    profile.stages,
    profile.options,
    profile.summary,
    profile.base_gib,
    profile.peak_gib,
    profile.reserve_gib,
    profile.policy,
    profile.idle_seconds,
    state.memory.total,
    profile.warm,
    scenes.map((s) => [s.id, s.model, s.ready, s.reason]),
  ]);
  const target = $('profile-title');
  if (target.dataset.version !== version) {
    target.dataset.version = version;
    target.dataset.id = profile.id;
    target.textContent = profile.title;
    $('profile-summary').textContent = profile.summary;
    if(state.modelInventory){
      $('profile-budget').replaceChildren(el('b',`内存 ${gib(profile.peak_gib)} · 磁盘 ${gib(profile.disk_gib)}`));
      $('profile-strategy').textContent=profile.conflicts?.length?'冲突：'+profile.conflicts.join('、'):'';
      $('profile-stages').replaceChildren(...profile.stages.map(stage=>el('p',stage.models||stage.title,'muted')));
    }else{
    budget(profile, state.memory);
    const warm = warmNames(profile, state);
    $('profile-strategy').textContent = [
      warm.length ? '开机启动' + warm.join('、') + '。' : '开机不加载模型。',
      profile.policy,
    ].join('');
    $('profile-stages').replaceChildren(
      ...profile.stages.map((stage, index) => {
        const row = state.scenes.find((s) => s.id === profile.scenes[index]);
        if (!row) return el('p', stage.title + ' · 配方暂不可用', 'muted');
        const line = entry(
          '#scene/' + row.id,
          stage.title,
          executionModels(row, state) || stage.models,
        );
        line.firstChild.append(
          el(
            'small',
            [
              stage.policy,
              Number.isFinite(stage.gib) ? gib(stage.gib) : '',
              row.ready ? '' : row.reason || '组件待补齐',
            ]
              .filter(Boolean)
              .join(' · '),
            'budget-caption',
          ),
        );
        return line;
      }),
    );
    expansions(profile);
    }
  }
  const apply = $('profile-apply');
  const unchanged = active && ready && !profile.release.length;
  apply.textContent = !active
    ? '应用组合'
    : unchanged
      ? '当前组合'
      : ready
        ? '释放其他模型'
        : '重新预热';
  apply.disabled = locked || !profile.ready || unchanged || !!profile.conflicts?.length;
  const first = scenes.find((s) => s.ready && s.testable!==false);
  $('profile-start').hidden = !first || !active;
  apply.hidden = unchanged && Boolean(first);
  $('profile-start').classList.toggle('primary', unchanged);
  if (first) $('profile-start').href = '#play/' + first.id;
  $('profile-status').textContent = state.busy
    ? state.progress?.stage
      ? ''
      : state.phase || '正在处理…'
    : (!state.scene && state.error) ||
      profile.reason ||
      (active ? state.resident_error : '') ||
      '';
}

export function renderProfiles(state, view, locked) {
  for(const link of document.querySelectorAll('a[href="#plans"]'))link.hidden=!!state.modelInventory;
  const enabled = hasProfiles(state);
  if (!enabled) return;

  if (view === 'profiles') profileList(state);
  if (view === 'profile') {
    const selected = profileById(state, location.hash.split('/')[1]);
    if (selected) profileDetail(state, selected, locked);
  }
}

function storageInfo(storage) {
  const list = el('dl');
  spec(list, [
    ['SSD 可用', size(storage.free_bytes) + ' / ' + size(storage.total_bytes)],
    ['模型文件合计', size(storage.planned_bytes)],
    [
      '最大暂存',
      size(
        storage.required_bytes - storage.reserve_bytes - storage.planned_bytes,
      ),
    ],
    ['预留空间', size(storage.reserve_bytes)],
    ['总需求', size(storage.required_bytes)],
  ]);
  const status =
    storage.fits === true
      ? 'SSD 能放下以下全部候选模型'
      : storage.fits === false
        ? '空间不足，请分批选择模型'
        : '暂时无法确认剩余空间';
  $('plans-storage').replaceChildren(el('b', status), list);
  $('plans-storage').hidden = false;
}

function planCard(item) {
  const panel = el('details');
  panel.dataset.id = item.id;
  const head = el('summary');
  head.append(
    el('b', item.title),
    el('small', item.model + ' · ' + size(item.size_bytes)),
  );
  const facts = el('dl');
  spec(facts, [
    ['所需内存', gib(item.cap) + '（估算）'],
    ['加载方式', item.policy],
    ['运行环境', item.engine],
    ['许可', item.license],
    ['版本', item.revision],
  ]);
  panel.append(head);
  if (item.fits !== true)
    panel.append(
      el(
        'p',
        item.fits === false
          ? '当前 SSD 剩余空间不足。'
          : '请先确认 SSD 可用空间。',
        'status',
      ),
    );
  panel.append(el('p', item.reason), facts, el('h3', '下载与验收'));
  const steps = el('ol');
  for (const step of item.steps) steps.append(el('li', step));
  panel.append(steps);
  const files = el('details');
  files.append(el('summary', '文件清单'));
  for (const path of item.files) files.append(el('code', path));
  panel.append(files);
  if (item.source?.startsWith('https://')) {
    const source = el('a', '查看模型来源 ↗');
    source.href = item.source;
    source.target = '_blank';
    source.rel = 'noopener noreferrer';
    panel.append(source);
  }
  return panel;
}

export async function openPlans(previous) {
  if (!owner()) return;
  if (previous !== 'plans') {
    $('plans-back').href =
      previous === 'catalog'
        ? '#models'
        : previous === 'profile'
          ? '#profile/' + $('profile-title').dataset.id
          : '#profiles';
    $('plans-back').textContent =
      '‹　' +
      (previous === 'profile'
        ? $('profile-title').textContent
        : previous === 'catalog'
          ? '本地模型'
          : '场景组合');
  }
  const requestHash = location.hash;
  $('plans-status').textContent = '正在检查 SSD 空间…';
  $('plans-refresh').disabled = true;
  $('plans-storage').hidden = true;
  $('plans-list').replaceChildren();
  try {
    const data = await plans();
    if (location.hash !== requestHash || $('plans').hidden) return;
    storageInfo(data.storage);
    const cards = data.candidates.map(planCard);
    $('plans-list').replaceChildren(...cards);
    $('plans-status').textContent = cards.length
      ? ''
      : '目前没有待安装的扩展。';
    const focus = cards.find(
      (node) => node.dataset.id === requestHash.split('/')[1],
    );
    if (focus) {
      focus.open = true;
      focus.scrollIntoView({ block: 'start' });
    }
  } catch (error) {
    $('plans-status').textContent = error.message || '暂时无法获取下载方案。';
  } finally {
    $('plans-refresh').disabled = false;
  }
}
$('plans-refresh').onclick = handle(() => openPlans('plans'));
