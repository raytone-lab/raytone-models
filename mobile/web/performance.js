import { $, el } from './common.js';

const valid = (v) => Number.isFinite(v) && v > 0;
const number = (v, digits = 1) => Number(v.toFixed(digits)).toString();
const seconds = (v) =>
  !valid(v)
    ? '暂未测量'
    : v < 1
      ? Math.max(1, Math.round(v * 1000)) + ' 毫秒'
      : v < 60
        ? number(v, 2) + ' 秒'
        : Math.floor(Math.round(v) / 60) +
          ' 分 ' +
          (Math.round(v) % 60) +
          ' 秒';
const speed = (v) => (valid(v) ? number(v) + ' tok/s' : '暂未测量');
const media = {
  'z-image-turbo': '768 × 768 像素，8 步生成',
  'pi-h3': '3 秒有声短片，480p',
  avatar: '2.52 秒普通话口播，576 × 768 像素',
  music: '12 秒立体声，48 kHz',
};
const text = new Set(['qwen4-35b-a3b', 'qwen38-27b-coder', 'inkling2-mini', 'minicpm5-2b']);
const modes = {
  edit: '前文匹配 + DFlash2',
  mtp4: 'MTP 四步',
  dflash2: 'DFlash2',
  ngram: 'n-gram 编辑',
  tensorfold: 'TensorFold + DFlash2',
  cuda: 'CUDA',
};

function strip(items) {
  const node = el('div', undefined, 'perf-strip');
  items.forEach(([title, value]) => {
    const group = el('span');
    group.append(el('small', title), el('b', value));
    node.append(group);
  });
  return node;
}

function performanceKey(model, bound) {
  // One Piper voice is used by speech and avatar. Distinguish its own benchmark.
  if (model.components?.includes('zh_CN-huayan-x_low.onnx')) return 'speech';
  return (
    model.recipe || bound.find((s) => !s.pipeline)?.recipe || bound[0]?.recipe
  );
}

export function modelPerformance(model, bound, state) {
  if (!bound.length) return null;
  const key = performanceKey(model, bound);
  const sample = state.performance?.[key];
  if (!key) return null;
  const block = el('section', undefined, 'model-performance');
  block.setAttribute('aria-label', '模型性能');
  const inline = el('div', undefined, 'perf-inline');
  inline.dataset.liveRecipe = key;
  inline.hidden = true;
  if (!sample) {
    block.append(inline);
    return block;
  }
  const accelerated = sample.mode && sample.mode !== 'original';
  const facts = [],
    note = [sample.local ? '本机最近压测' : 'N1X 样机单次实测'];
  if (sample.original_reference)
    block.append(el('b', '原版参考', 'perf-note'));
  if (accelerated) note.push(modes[sample.mode] || '加速模式');
  else if (key === 'qwen4-35b-a3b') note.push('DFlash2 · 中文续写');
  if (key === 'qwen4-35b-a3b' && accelerated && sample.local) note.push('中文续写');
  if (sample.preset && text.has(key)) {
    note.push({
      edit: '48 行代码改名并回写全文',
      ngram: '定点修改一处名称',
      dflash2: '从零编写 Python 代码',
      mtp4: '中文续写',
      tensorfold: '中文说明（低推理强度）',
    }[sample.mode]);
    if (valid(sample.ready_s)) note.push('引擎启动参考 ' + seconds(sample.ready_s));
  }
  if (text.has(key)) {
    const reasoningOnly =
      sample.includes_reasoning && !valid(sample.first_text_s);
    facts.push(
      accelerated
        ? ['请求用时', seconds(sample.duration_s)]
        : ['冷启动', seconds(sample.ready_s)],
      [
        reasoningOnly ? '首 token' : '首字',
        seconds(reasoningOnly ? sample.ttft_s : sample.first_text_s),
      ],
      ['端到端速度', speed(sample.end_to_end_tok_s)],
    );
    if (valid(sample.completion_tokens))
      note.push(
        sample.completion_tokens +
          ' 个输出 token' +
          (sample.includes_reasoning ? '，含推理' : ''),
      );
    if (reasoningOnly) note.push('本次仅有推理，尚无可见答案');
    else if (
      valid(sample.ttft_s) &&
      (!valid(sample.first_text_s) ||
        Math.abs(sample.ttft_s - sample.first_text_s) > 0.005)
    )
      note.push('首 token ' + seconds(sample.ttft_s));
    if (valid(sample.engine_decode_tok_s))
      note.push('解码 ' + speed(sample.engine_decode_tok_s));
    if (valid(sample.cached_ready_s))
      note.push('带缓存启动 ' + seconds(sample.cached_ready_s));
    if (valid(sample.stop_s)) note.push('停止 ' + seconds(sample.stop_s));
    if (sample.local && !accelerated) note.push('冷启动与停止取自样机');
  } else if (key === 'embeddinggemma-2') {
    facts.push(
      ['冷启动', seconds(sample.ready_s)],
      ['首批', seconds(sample.first_batch_s)],
      ['预热后', seconds(sample.warm_batch_s)],
    );
    if (sample.batch && sample.dimensions)
      note.push(
        '每批 ' + sample.batch + ' 条文本，' + sample.dimensions + ' 维',
      );
  } else if (key === 'ocr') {
    facts.push(
      ['PNG 识别', seconds(sample.png_s)],
      ['JPEG 识别', seconds(sample.jpeg_s)],
    );
    if (sample.sample_width && sample.sample_height)
      note.push(
        sample.sample_width + ' × ' + sample.sample_height + ' 英文样图',
      );
  } else if (key === 'speech') {
    facts.push(
      [sample.sample_chars + ' 字合成', seconds(sample.duration_s)],
      [sample.long_chars + ' 字合成', seconds(sample.long_duration_s)],
    );
    if (valid(sample.long_audio_s))
      note.push('长样本生成 ' + seconds(sample.long_audio_s) + ' 音频');
  } else if (media[key]) {
    if (valid(sample.ready_s))
      facts.push(['引擎启动', seconds(sample.ready_s)]);
    facts.push([
      '生成耗时（含加载）',
      seconds(sample.elapsed_to_artifact_including_load_s),
    ]);
    note.push(sample.mode === 'cuda' ? '2.64 秒普通话口播，576 × 768 像素' : media[key]);
  }
  if (facts.length)
    block.append(strip(facts), el('small', note.join(' · '), 'perf-note'));
  block.append(inline);
  return block;
}

const labels = {
  check: '检查内存和模型',
  launch: '启动推理引擎',
  loading: '等待模型就绪',
  verify: '正在验证推理',
  ready: '引擎就绪',
  stop: '正在停止模型',
  stopped: '模型已停止',
  generate: '正在生成',
};
const regions = {
  catalog: 'performance',
  playground: 'output-performance',
  profile: 'profile-performance',
};
let tick;

function describeRate(stats) {
  const parts = [];
  if (valid(stats.end_to_end_tok_s)) {
    parts.push('端到端 ' + speed(stats.end_to_end_tok_s));
    if (stats.completion_tokens)
      parts.push(
        stats.completion_tokens +
          ' token' +
          (stats.includes_reasoning ? '（含推理）' : ''),
      );
  } else if (valid(stats.chars_s)) {
    parts.push('每秒约 ' + number(stats.chars_s) + ' 个可见字符');
  }
  if (valid(stats.first_text_s))
    parts.push('首字 ' + seconds(stats.first_text_s));
  else if (valid(stats.ttft_s)) parts.push('首 token ' + seconds(stats.ttft_s));
  return parts.join(' · ');
}

function clear() {
  clearInterval(tick);
  for (const id of Object.values(regions)) {
    if ($(id)) $(id).hidden = true;
  }
  document
    .querySelectorAll('[data-live-recipe]:not([hidden])')
    .forEach((node) => {
      node.hidden = true;
    });
}

export function renderPerformance(state, view) {
  clear();
  const region = $(regions[view]);
  if (!region || !state) return;
  const task = state.progress;
  const selected = $('play-scene')?.value;
  if (view === 'playground' && selected && selected !== state.scene) return;
  if (!task || !labels[task.stage]) {
    if (state.busy || state.error) return;
    const rate = state.output_stats && describeRate(state.output_stats);
    const finished = state.completed_operation;
    const summary =
      rate && view !== 'profile'
        ? '本次输出 · ' + rate
        : finished &&
            view !== 'playground' &&
            ['ready', 'stopped'].includes(finished.stage)
          ? [
              state.scenes.find(
                (s) => s.recipe === finished.recipe && !s.pipeline,
              )?.title,
              labels[finished.stage],
              '耗时 ' + seconds(finished.elapsed_s),
            ]
              .filter(Boolean)
              .join(' · ')
          : '';
    if (!summary) return;
    region.hidden = false;
    region.replaceChildren(el('div', summary, 'perf-output'));
    return;
  }
  const title = state.scenes?.find(
    (s) => s.recipe === task.recipe && !s.pipeline,
  )?.title;
  const started = performance.now();
  const stage = task.stage;
  const live = !['ready', 'stopped'].includes(stage);
  const current = el('div', undefined, 'perf-progress');
  const phase =
    view === 'playground' &&
    ['code', 'qwen4'].includes(state.scene) &&
    stage === 'generate' &&
    ['deep', 'edit'].includes(state.play_mode) &&
    state.phase;
  current.append(
    el('b', [title, phase || labels[stage]].filter(Boolean).join(' · ')),
  );
  const time = el('small');
  const sub = el('small');
  current.append(time, sub);
  const estimate = task.expected_s;
  const loading = ['check', 'launch', 'loading', 'verify'].includes(stage);
  const inline =
    view === 'catalog' &&
    Array.from(document.querySelectorAll('[data-live-recipe]')).find(
      (row) => row.dataset.liveRecipe === task.recipe,
    );
  if (loading || stage === 'stop') {
    // The lit segments report acknowledged lifecycle events, never a guessed percentage.
    const steps = el('div', undefined, 'perf-steps');
    const names =
      stage === 'stop'
        ? ['发送停止请求', '确认已退出']
        : ['检查', '启动', '加载', '验证'];
    const index =
      stage === 'stop'
        ? 0
        : ['check', 'launch', 'loading', 'verify'].indexOf(stage);
    names.forEach((name, i) => {
      const segment = el(
        'span',
        name,
        i < index ? 'done' : i === index ? 'now' : '',
      );
      if (i === index) segment.setAttribute('aria-current', 'step');
      steps.append(segment);
    });
    current.append(steps);
  }
  function draw() {
    const elapsed = Math.max(
      0,
      (task.elapsed_s || 0) + (live ? (performance.now() - started) / 1000 : 0),
    );
    const parts = [
      live ? '已用 ' + Math.floor(elapsed) + ' 秒' : '耗时 ' + seconds(elapsed),
    ];
    if (live && valid(estimate)) {
      const remaining = Math.ceil(estimate - elapsed);
      const short = Math.ceil((task.cached_s || 0) - elapsed);
      if (short > 0 && short < remaining)
        parts.push('参考剩余 ' + short + '–' + remaining + ' 秒');
      else
        parts.push(
          remaining > 0
            ? '参考剩余约 ' + seconds(remaining)
            : '已超过参考用时，正在等待引擎响应',
        );
    }
    time.textContent = parts.join(' · ');
    sub.textContent = stage === 'generate' ? describeRate(task) : '';
    if (inline) {
      inline.hidden = false;
      inline.textContent = [labels[stage], time.textContent, sub.textContent]
        .filter(Boolean)
        .join(' · ');
    }
  }
  region.replaceChildren(current);
  region.hidden = false;
  draw();
  if (live) tick = setInterval(draw, 1000);
}
