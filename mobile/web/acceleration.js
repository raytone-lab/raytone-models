import { askConfirmation } from './common.js';
import { $, el, handle } from './common.js';

const models = {
  'inkling2-mini': {
    title: 'Inkling-2 Mini · 深度分析',
    modes: { original: '原方案 · vLLM', tensorfold: '快速推理 · DFlash2' },
    hint: '快速推理使用 TensorFold 和 DFlash2，可缩短等待答案的时间。',
  },
  'qwen4-35b-a3b': {
    title: 'Qwen4 35B A3B · 通用助手',
    modes: {
      original: '个人 · DFlash2 32K',
      edit: '长文编辑 · 前文匹配',
    },
    hint: '日常问答、写代码用个人档。需要返回大段原文、只改少量内容时可选长文编辑。精确编辑只返回差异，无需切换。',
  },
  'qwen38-27b-coder': {
    title: 'Qwen3.8 27B · 编程',
    modes: {
      original: '原方案 · MTP 三步',
      mtp4: 'MTP 四步',
      dflash2: 'DFlash2',
    },
    hint: '生成大段代码可选 DFlash2。连续补全看重首字响应时，可切回三步。四步是无需草稿的备选。',
  },
  'minicpm5-2b': {
    title: 'MiniCPM5 2B · 轻量对话',
    modes: { original: '原方案 · 通用', ngram: '定点编辑 · n-gram' },
    hint: '只改少量原文时选定点编辑。日常聊天和从头写代码可能变慢。',
  },
  avatar: {
    title: 'Wav2Lip · 数字人口播',
    modes: { original: '原方案 · CPU', cuda: 'GPU 批处理 · CUDA' },
    hint: '用 GPU 加快口型计算，无法使用时回到 CPU。',
  },
};

function createForm(id) {
  const { title, modes, hint } = models[id];
  const form = el('form');
  const label = el('label', title);
  const select = el('select');
  label.htmlFor = select.id = 'acceleration-' + id;
  for (const [value, name] of Object.entries(modes)) {
    select.add(new Option(name, value));
  }
  const save = el('button', '保存', 'primary');
  save.id = 'acceleration-save-' + id;
  const controls = el('div', undefined, 'acceleration-controls');
  controls.append(select, save);
  const info = el('small', hint);
  info.id = 'acceleration-hint-' + id;
  const status = el('small', '', 'acceleration-status');
  const warning = el('small', '', 'acceleration-warning');
  warning.setAttribute('role', 'status');
  warning.id = 'acceleration-warning-' + id;
  select.setAttribute('aria-describedby', info.id + ' ' + warning.id);
  form.append(label, status, controls, info, warning);
  $('acceleration-items').append(form);
  return form;
}

function syncForm(id, item, locked, submit) {
  const { modes, title } = models[id];
  const form = $('acceleration-' + id)?.form || createForm(id);
  const select = $('acceleration-' + id);
  const save = $('acceleration-save-' + id);
  const { running, selected, warning, available } = item;
  // Keep the native select and its pending edit through unrelated live updates.
  if (form.dataset.saved !== selected) {
    select.value = selected;
    form.dataset.saved = selected;
  }
  select.disabled = locked;
  const extra = [...select.options].find((o) =>
    ['tensorfold', 'dflash2', 'edit'].includes(o.value),
  );
  if (extra) {
    extra.disabled = !available;
    extra.text = modes[extra.value] + (available ? '' : '（暂不可用）');
  }
  const warn = $('acceleration-warning-' + id);
  const unavailable = id === 'qwen4-35b-a3b'
    ? '请检查 Qwen4 模型和运行库。'
    : 'DFlash2 暂不可用。';
  warn.textContent = warning
    ? warning + (!running && selected !== 'original' ? '，下次使用时会自动重试。' : '')
    : (extra?.disabled ? unavailable : '');
  warn.hidden = !warn.textContent;
  const retry = Boolean(warning && running && running !== selected);
  const status = form.querySelector('.acceleration-status');
  select.onchange = () => {
    const changed = select.value !== selected;
    const blocked = !select.value || select.selectedOptions[0]?.disabled;
    save.disabled = locked || blocked || (!changed && !retry);
    save.textContent = !changed && retry ? '重试' : '保存';
    save.setAttribute('aria-label', save.textContent + title + '的设置');
    status.textContent = [
      running ? '运行中 · ' + modes[running] : '下次使用 · ' + modes[selected],
      running && running !== selected ? '已设置 · ' + modes[selected] : '',
      changed ? '尚未保存' : '',
    ]
      .filter(Boolean)
      .join('　');
  };
  select.onchange();
  form.onsubmit = handle(async (event) => {
    event.preventDefault();
    if (save.disabled) return;
    const mode = select.value;
    if (
      running &&
      id !== 'avatar' &&
      !await askConfirmation(
        '将「' +
          title +
          '」切换到「' +
          modes[mode] +
          '」？模型会立即重新加载，期间所有人都将短暂无法使用它。',
      )
    )
      return;
    return submit({ id, mode, running, selected });
  });
}

let signature;
export function renderAcceleration(items, locked, submit) {
  const ids = Object.keys(models).filter((id) => items?.[id]);
  const panel = $('acceleration');
  panel.hidden = !ids.length;
  const key = JSON.stringify([items, locked]);
  if (signature === key) return;
  signature = key;
  const list = $('acceleration-items');
  if (list.dataset.ids !== ids.join()) {
    list.replaceChildren();
    list.dataset.ids = ids.join();
  }
  if (panel.hidden) return;
  ids.forEach((id) => syncForm(id, items[id], locked, submit));
  const changed = ids.filter((id) => items[id].selected !== 'original');
  const warnings = ids.filter((id) => items[id].warning);
  $('acceleration-overview').textContent =
    (changed.length ? changed.length + ' 项已设置加速' : '全部使用原方案') +
    (warnings.length ? ' · ' + warnings.length + ' 项需留意' : '');
  const running = ids.filter((id) => id !== 'avatar' && items[id].running);
  const reset = $('acceleration-reset');
  reset.disabled =
    locked ||
    (!changed.length &&
      running.every((id) => items[id].running === 'original'));
  reset.onclick = handle(async () => {
    if (reset.disabled) return;
    const names = running.map((id) => models[id].title).join('、');
    const impact = names
      ? '正在运行的「' + names + '」如需切换，将立即重新加载，服务会短暂中断。'
      : '';
    if (!await askConfirmation('将所有模型恢复到原方案？' + impact)) return;
    await submit({ id: 'all', mode: 'original', expected: items });
    // A full reset also cancels pending dropdown edits on unchanged models.
    for (const select of list.querySelectorAll('select')) {
      select.value = select.form.dataset.saved;
      select.onchange();
    }
  });
}

export function renderAvatarStats(stats) {
  const line = $('avatar-stats');
  line.hidden = !stats || !['cuda', 'cpu'].includes(stats.device);
  line.textContent = line.hidden
    ? ''
    : [
        '口型计算 · ' + (stats.device === 'cuda' ? 'GPU（CUDA）' : 'CPU'),
        stats.batch && '每批 ' + stats.batch + ' 帧',
        stats.fallback,
      ]
        .filter(Boolean)
        .join(' · ');
}
