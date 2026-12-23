import { askConfirmation } from './common.js';
import { $, api, copyField, handle, notice, spec } from './common.js';

const base = '/api/maintenance/';
let timer,
  previous,
  pollingUntil,
  changing = false;

function renderStatus(info) {
  $('maintenance-content').hidden = false;
  $('maintenance-status').textContent =
    info.message || (info.busy ? '操作进行中…' : '');
  previous = info.previous;
  spec($('version-info'), [
    [
      '当前版本',
      info.version === 'factory' ? '出厂版本' : info.version || '未知',
    ],
    ['可回退版本', previous === 'factory' ? '出厂版本' : previous || '暂无'],
    ['升级签名', info.configured ? '已配置' : '需由设备提供方配置公钥'],
  ]);
  $('package-form').hidden = !info.configured;
  $('package-file').disabled = info.busy || changing;
  const available = info.available.filter(
    (version) => version !== info.version,
  );
  const values = $('upgrade-choice');
  const choice = values.value;
  values.replaceChildren(
    ...available.map((version) => new Option(version, version)),
  );
  if (available.includes(choice)) values.value = choice;
  $('upgrade-form').hidden = !available.length;
  $('rollback').hidden = !previous;
  $('rollback').textContent =
    '回退至 ' + (previous === 'factory' ? '出厂版本' : previous);
  const tls = info.tls;
  spec($('tls-info'), [
    ['设备域名', tls.domain || '未设置'],
    ['证书类型', tls.custom ? '已导入证书' : '设备自签名'],
    [
      '到期时间',
      tls.expires
        ? new Date(tls.expires * 1000).toLocaleDateString('zh-CN')
        : '未知',
    ],
  ]);
  $('tls-warning').textContent = tls.warning || '';
  if (!$('device-domain').value && tls.domain)
    $('device-domain').value = tls.domain;
  for (const button of $('maintenance-content').querySelectorAll('button'))
    button.disabled = info.busy || changing;
}

async function refresh() {
  clearTimeout(timer);
  if ($('maintenance').hidden) return;
  try {
    const info = await api(base + 'status');
    renderStatus(info);
    if (info.busy || Date.now() < pollingUntil)
      timer = setTimeout(refresh, 3000);
  } catch (error) {
    if (Date.now() < pollingUntil) {
      $('maintenance-status').textContent = '正在等待服务重新连接…';
      timer = setTimeout(refresh, 3000);
    } else $('maintenance-status').textContent = error.message;
  }
}

export function openMaintenance(recipes) {
  recipes = recipes.filter((r) => r.firmware !== false);
  $('maintenance-content').hidden = true;
  $('maintenance-status').textContent = '正在检查设备状态…';
  $('package-form').reset();
  $('package-status').textContent = '';
  $('repair-choice').replaceChildren(
    ...recipes.map((r) => new Option(r.title || r.model || r.id, r.id)),
  );
  $('repair-form').parentElement.hidden = !recipes.length;
  return refresh();
}

async function perform(operation, data = {}) {
  if (changing) return;
  changing = true;
  clearTimeout(timer);
  $('maintenance-status').textContent = '正在处理…';
  try {
    const result = await api(base + operation, data);
    if (operation === 'upgrade' || operation === 'rollback')
      pollingUntil = Date.now() + 15000;
    notice(result.message || '操作完成。');
  } finally {
    changing = false;
    await refresh();
  }
}

$('check-update').onclick = handle(() => perform('check'));
$('package-form').onsubmit = handle(async (event) => {
  event.preventDefault();
  const file = $('package-file').files[0];
  const status = $('package-status');
  if (!file || changing) return;
  if (!/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,47}\.rtpkg$/.test(file.name)) {
    status.textContent = '请选择原始文件名的 .rtpkg 升级包。';
    return;
  }
  if (!file.size || file.size > 32 * 1024 * 1024) {
    status.textContent = '请选择非空且不超过 32 MiB 的升级包。';
    return;
  }
  const version = file.name.slice(0, -'.rtpkg'.length);
  changing = true;
  clearTimeout(timer);
  const input = $('package-file');
  const submit = $('package-form').querySelector('button');
  input.disabled = submit.disabled = true;
  status.textContent = '正在上传并验证升级包，请保持连接…';
  try {
    const response = await fetch(
      base + 'package?version=' + encodeURIComponent(version),
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: file,
      },
    );
    if (!response.ok) {
      if (response.status === 401)
        window.dispatchEvent(new Event('session-check'));
      throw new Error((await response.text()) || '升级包验证失败。');
    }
    status.textContent = (await response.json()).message || '已验证升级包。';
    input.value = '';
  } catch (error) {
    status.textContent = error.message;
  } finally {
    input.disabled = submit.disabled = changing = false;
    await refresh();
  }
});
$('retry-service').onclick = handle(() => perform('retry'));
$('rollback').onclick = handle(async () => {
  if (await askConfirmation('将控制台回退至 ' + previous + '？将停止加速引擎。若旧版不支持已常驻的 Qwen4，将关闭自动启动，改为按需使用。'))
    return perform('rollback', { version: previous });
});
$('upgrade-form').onsubmit = handle(async (event) => {
  event.preventDefault();
  const version = $('upgrade-choice').value;
  if (await askConfirmation('安装 ' + version + '？控制台会短暂重启。'))
    return perform('upgrade', { version });
});
$('repair-form').onsubmit = handle(async (event) => {
  event.preventDefault();
  const model = $('repair-choice').selectedOptions[0];
  if (
    await askConfirmation(
      '检查「' +
        model.text +
        '」并从网络补齐模型文件？下载可能占用数十 GB 流量和磁盘空间。',
    )
  )
    return perform('repair', { id: model.value });
});
$('create-csr').onclick = handle(async () => {
  if (!$('device-domain').reportValidity()) return;
  const result = await api(base + 'csr', {
    domain: $('device-domain').value.trim(),
  });
  if (!$('maintenance').hidden)
    $('csr-output').replaceChildren(
      copyField('证书签名请求', result.csr, true),
    );
});
$('cert-file').onchange = handle(async () => {
  const file = $('cert-file').files[0];
  if (!file) return;
  if (file.size > 56000) throw new Error('请选择小于 56 KB 的 PEM 证书链。');
  $('cert-text').value = await file.text();
});
$('certificate-form').onsubmit = handle(async (event) => {
  event.preventDefault();
  const certificate = $('cert-text').value.trim();
  if (certificate.includes('PRIVATE KEY'))
    throw new Error('请只提供证书链，私钥应留在签发设备上。');
  if (!await askConfirmation('将证书应用到这台 Spark？浏览器可能需要重新连接。')) return;
  await perform('certificate', {
    domain: $('device-domain').value.trim(),
    certificate,
  });
  $('cert-file').value = $('cert-text').value = '';
  $('csr-output').replaceChildren();
});

export async function loadHotspot() {
  $('hotspot').hidden = true;
  const { hotspot } = await api(base + 'status');
  if (!hotspot) return;
  $('hotspot').hidden = false;
  $('hotspot-pair').hidden = !hotspot.active;
  const entries = [['状态', hotspot.active ? '已开启' : '未开启']];
  if (hotspot.active && hotspot.ssid) entries.push(['热点名称', hotspot.ssid]);
  const details = document.createElement('dl');
  spec(details, entries);
  $('hotspot-info').replaceChildren(details);
  if (hotspot.active && hotspot.url)
    $('hotspot-info').append(copyField('直连入口', hotspot.url));
}

$('hotspot-pair').ontoggle = () => {
  const area = $('hotspot-qr');
  area.replaceChildren();
  if (!$('hotspot-pair').open) return;
  const image = document.createElement('img');
  image.alt = '扫码加入设备直连热点';
  image.width = 240;
  image.onerror = () => {
    area.textContent = '二维码暂时无法读取。请使用机身上的二维码。';
  };
  image.src = base + 'qr';
  area.append(image);
};
