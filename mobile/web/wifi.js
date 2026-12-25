import {waitForBox} from './handoff.js';
import { askConfirmation } from './common.js';
import { $, api, el, handle, row, spec, notice } from './common.js';
import { icon } from './mobile-ui.js';
let transfer=false;
let loading = false,
  preview = false,
  timer,
  stable = '',
  direct = false,
  switchingTo = '';
export const wifiReady = data => Boolean(data.ssid && data.ip && !data.direct && !data.pending);
export function showWifiStatus(badge, data) {
  const ready = data && wifiReady(data);
  badge.dataset.ready = String(Boolean(ready));
  if (data && !ready && badge.id === 'wifi-preview') {
    badge.hidden = false;
    badge.textContent = data.pending
      ? (data.pending.new === data.current_id && data.ip && data.ssid ? '待确认' : '切换中')
      : data.direct ? '设备直连' : data.ssid ? '未获取 IP' : '未连接';
    return;
  }
  badge.hidden = !ready;
  badge.textContent = badge.hidden ? '' : data.offlinePreview ? '已连接（模拟）' : '已连接';
}
const inSetup = () => !$('setup').hidden;
const summary = $('wifi-summary');
summary.onclick = () => {
  summary.setAttribute('aria-expanded', String(summary.getAttribute('aria-expanded') !== 'true'));
};
summary.onkeydown = event => {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault();
    summary.click();
  }
};
function finishSetup() {
  if (!inSetup() || $('net').hidden) return;
  clearTimeout(timer);
  $('net').dispatchEvent(new Event('wifi-ready'));
}
$('wifi-continue').onclick = handle(async () => {
  const button = $('wifi-continue');
  button.disabled = true;
  try {
    const data = await api('/api/network/status', {scan:false});
    if (wifiReady(data) && data.ssid === $('ssid').textContent) finishSetup();
    else await openNetwork();
  } finally {
    button.disabled = false;
  }
});
function form(ssid = '', mode = 'wpa-psk') {
  $('wifi-form').hidden = false;
  $('wifi-title').translate = !ssid;
  $('wifi-title').textContent = ssid || '添加网络';
  $('wifi-options').hidden = Boolean(ssid);
  $('wifi-name').value = ssid;
  $('security').value = mode;
  $('password').value = '';
  $('security').dispatchEvent(new Event('change'));
  const field = !ssid ? 'wifi-name' : mode === 'open' ? 'connect-wifi' : 'password';
  $(field).focus({preventScroll:true});
  $('wifi-form').scrollIntoView({ block: 'center' });
}
$('wifi-cancel').onclick = () => {
  $('password').value = '';
  $('wifi-form').hidden = true;
};
$('security').onchange = () => {
  const open = $('security').value === 'open';
  $('password').hidden = open;
  $('password').required = !open;
  $('pass-label').hidden = open;
};
$('manual').onclick = () => form();
$('scan').onclick = handle(() => openNetwork(true));
$('wifi-form').onsubmit = handle(async (e) => {
  e.preventDefault();
  if ($('save-wifi').disabled) return;
  const ssid = $('wifi-name').value;
  const connect = inSetup() || e.submitter === $('connect-wifi');
  $('save-wifi').disabled = $('connect-wifi').disabled = true;
  try {
    if(transfer){
      if(!await askConfirmation(`让盒子连接「${ssid}」？此操作只设置盒子。连接成功后盒子会自动保存网络，请自行确认手机已连接同一 Wi-Fi。`))return;
      const security=$('security').value;
      const session=await api('/api/network/join',{ssid,security,password:security==='open'?'':$('password').value});
      $('password').value='';
      $('wifi-form').hidden=true;
      waitForBox(ssid,session);
      return;
    }
    const { id } = await api('/api/network/save', {
      ssid,
      security: $('security').value,
      password: preview || $('security').value === 'open' ? '' : $('password').value,
    });
    $('password').value = '';
    $('wifi-form').hidden = true;
    if (connect && (await switchTo(id, ssid))) return;
    await openNetwork();
    notice('已保存 ' + ssid + '，可以从保存列表连接。');
    $('saved-net').scrollIntoView({ block: 'center' });
  } finally {
    $('save-wifi').disabled = $('connect-wifi').disabled = false;
  }
});
async function switchTo(id, name) {
  if (
    !await askConfirmation(preview ? `模拟连接「${name}」？不会更改真实网络。` :
      '将 Spark 切换到「' +
        name +
        '」。' +
        (direct
          ? '切换时可能短暂断开。可重新加入设备热点，回到本页确认。'
          : '请让手机连接新 Wi-Fi，用设备名或新地址打开本页。') +
        '90 秒内未确认将尝试恢复之前的连接。继续？',
    )
  )
    return;
  await api('/api/network/switch', { id });
  showWifiStatus($('wifi-preview'));
  switchingTo = id;
  $('wifi-continue').hidden = true;
  $('network-status').textContent = preview ? '正在模拟连接…' : direct
    ? '正在切换。若连接中断，请重新加入设备热点，在 90 秒内回到此页确认。'
    : '正在切换。请让手机连接新 Wi-Fi，再通过路由器显示的 Spark 新地址打开本页确认。90 秒内未确认会回退。';
  $('network-status').scrollIntoView({ block: 'center' });
  schedule();
  return true;
}
function schedule() {
  clearTimeout(timer);
  timer = setTimeout(() => {
    if (!$('net').hidden) openNetwork().catch(() => schedule());
  }, 3000);
}
export async function openNetwork(scan = false) {
  if (loading) return;
  clearTimeout(timer);
  loading = true;
  $('scan').disabled = true;
  $('wifi-continue').hidden = true;
  if (scan) {
    $('scan').textContent = '扫描中…';
    $('wifi-list').setAttribute('aria-busy','true');
    $('wifi-list').replaceChildren(el('p','盒子正在搜索附近的 Wi-Fi…','muted'));
  }
  try {
    const data = await api('/api/network/status', { scan });
    preview = Boolean(data.offlinePreview);
    showWifiStatus($('wifi-preview'), data);
    $('password').placeholder = preview ? '输入任意 8 位测试密码' : '请输入 Wi-Fi 密码';
    direct = Boolean(data.direct);
    if (!stable && !preview && !inSetup()) {
      const invite = await api('/api/invite').catch(() => null);
      stable = invite?.stable;
      if (stable) {
        $('stable').textContent = '局域网设备名 · ' + new URL(stable).hostname;
        $('stable').href = stable + '#net';
        $('stable').hidden = false;
      }
    }
    $('ssid').translate = !data.ssid;
    $('ssid').textContent = data.ssid || '未连接 Wi-Fi';
    $('wifi-continue').hidden = !inSetup() || !wifiReady(data);
    spec($('network-info'), [
      ['局域网 IP', data.ip || '—'],
      ['网关', data.gateway || '—'],
      ['DNS', data.dns?.join('、') || '—'],
    ]);
    transfer=Boolean(data.handoff);
    $('save-wifi').hidden=transfer;
    $('connect-wifi').textContent=transfer?'连接 Wi-Fi':'保存并连接';
    $('manual').hidden=Boolean(data.scanOnly || (transfer && !direct));
    if(data.canDisconnect && wifiReady(data)){
      const disconnect=el('button','断开连接','text-button');
      disconnect.style.gridColumn='1 / -1';
      disconnect.onclick=handle(async()=>{
        if(!await askConfirmation(`断开 ${data.ssid}？手机将暂时无法控制盒子，30 秒后盒子会尝试重新连接。`))return;
        disconnect.disabled=true;
        try{
          await api('/api/network/disconnect',{ssid:data.ssid});
          notice('即将断开，30 秒后尝试重新连接');
          setTimeout(()=>location.reload(),40000);
        }catch(e){disconnect.disabled=false;throw e}
      });
      $('network-info').append(disconnect);
    }
    const entries = data.networks
      .filter((n) => n.ssid !== data.ssid)
      .map((n) => {
        const enterprise = /802\.1X|Enterprise|EAP|WEP|OWE/i.test(n.security);
        const btn = row(
          n.ssid,
          (!n.security || n.security === '--' ? '开放网络' : n.security) +
            ' · 信号 ' +
            n.signal +
            '%' +
            (enterprise ? ' · 需管理员配置' : ''),
          () =>
            form(
              n.ssid,
              !n.security || n.security === '--'
                ? 'open'
                : n.security === 'WPA3'
                  ? 'sae'
                  : 'wpa-psk',
            ),
        );
        const signal=el('span', undefined, 'signal');
        signal.setAttribute('aria-hidden','true');
        for(const threshold of [0,25,50,75]) signal.append(el('em',undefined,n.signal>threshold?'on':''));
        btn.prepend(signal);
        if (n.security && n.security!=='--') btn.lastElementChild.before(icon('lock'));
        btn.disabled = data.scanOnly || enterprise || Boolean(data.pending);
        return btn;
      });
    if (data.scanState === 'cached' && entries.length) {
      entries.unshift(el('p','暂时无法刷新，以下是之前发现的网络。','muted'));
    }
    if (!entries.length) {
      const hint = data.scanState === 'unavailable'
        ? data.direct ? '盒子在开启热点时未能完成扫描。' : '盒子未能完成扫描。'
        : '未发现其他网络。';
      entries.push(el('p',hint + ($('manual').hidden ? '请重新扫描。' : '请重试或手动添加 Wi-Fi。'),'muted'));
    }
    $('wifi-list').replaceChildren(...entries);
    const saved = Object.entries(data.profiles).map(([id, name]) => {
      const active = id === data.current_id,
        group = el('div', undefined, 'saved-profile');
      const connect = row(name, active ? '当前连接' : '连接此网络', () =>
        switchTo(id, name),
      );
      connect.disabled = active || Boolean(data.pending);
      group.append(connect);
      if (!active && !data.pending) {
        const remove = el('button', '移除', 'text-button');
        remove.setAttribute('aria-label', '移除 ' + name);
        remove.onclick = handle(async () => {
          if (await askConfirmation('移除已保存的「' + name + '」？')) {
            await api('/api/network/forget', { id });
            await openNetwork();
          }
        });
        group.append(remove);
      }
      return group;
    });
    $('saved-net').replaceChildren(...saved);
    $('saved-title').hidden = $('saved-net').hidden = !saved.length;
    $('manual').disabled = Boolean(data.pending);
    $('network-status').replaceChildren();
    if (data.pending) {
      $('wifi-form').hidden = true;
      $('password').value = '';
      const btn = el('button', inSetup() ? '确认连接并同步' : '保留新连接', 'primary');
      const connected =
        data.pending.new === data.current_id && Boolean(data.ip && data.ssid);
      btn.disabled = !connected;
      const remaining = Math.round(data.pending.until - Date.now() / 1000);
      btn.onclick = handle(async () => {
        btn.disabled = true;
        clearTimeout(timer);
        try {
          await api('/api/network/confirm', { id: data.pending.id });
          await openNetwork();
        } catch (error) {
          schedule();
          throw error;
        }
      });
      $('network-status').append(
        el(
          'p',
          (connected
            ? '请确认保留当前 Wi-Fi。'
            : '正在尝试加入新网络。') +
            (remaining > 0 && remaining <= 90
              ? '剩余 ' + remaining + ' 秒，'
              : '') +
            '超时会自动回退。',
        ),
        btn,
      );
      switchingTo = data.pending.new;
      schedule();
    } else if (switchingTo) {
      const connected = data.current_id === switchingTo && wifiReady(data);
      $('network-status').textContent =
        connected
          ? '已连接新网络。'
          : '切换未完成，请核对密码和信号后重试。';
      switchingTo = '';
      if (connected) {
        if (inSetup()) finishSetup();
        else notice(preview ? '模拟连接成功' : '已确认新网络');
      }
    }
  } catch (error) {
    showWifiStatus($('wifi-preview'));
    if (scan) {
      if (!$('network-info').childElementCount) {
        $('ssid').translate = true;
        $('ssid').textContent = '读取失败';
      }
      $('wifi-list').replaceChildren(el('p','无法获取网络，请重新扫描。','muted'));
    }
    throw error;
  } finally {
    loading = false;
    $('wifi-list').removeAttribute('aria-busy');
    $('scan').textContent = '重新扫描';
    $('scan').disabled = false;
  }
}
