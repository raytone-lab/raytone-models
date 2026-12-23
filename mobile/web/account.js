import { askConfirmation } from './common.js';
import { $, api, copyField, el, handle, notice } from './common.js';

let profile, mode, joinToken, invite;
export const owner = () => profile?.user?.role === 'owner';
const viewer = () => profile?.user?.id;
const ownerLogin = () => (profile?.admin_login === true ? 'raytone' : 'owner');

const modes = {
  claim: [
    '认领这台 Spark',
    '输入随箱的设备认领码，设置机主密码。',
    '认领并开始使用',
  ],
  login: [
    '登录 Spark',
    '机主使用 owner 登录，团队成员使用自己的用户名。',
    '登录',
  ],
  recover: [
    '找回机主账号',
    '输入保存的恢复码并设置新密码。旧登录和机主 API 密钥将失效。',
    '重设机主密码',
  ],
  join: [
    '加入团队',
    '设置个人账号，以后可以从同一局域网登录这台 Spark。',
    '接受邀请',
  ],
};

function showAuth(next) {
  mode = next;
  const deviceLogin = mode === 'login' && profile.admin_login === true;
  const [title, description, submit] = modes[mode];
  $('loading').hidden = $('controls').hidden = true;
  $('pair').hidden = false;
  $('pair-form').reset();
  $('auth-title').textContent = deviceLogin ? '验证设备密码' : title;
  $('auth-description').textContent = deviceLogin
    ? '请使用 Raytone 控制台账号。系统锁屏需在盒子桌面上解锁。'
    : description;
  $('auth-submit').textContent = deviceLogin ? '验证并进入' : submit;
  for (const [id, visible] of [
    ['pin', mode === 'claim'],
    ['user-name', mode === 'join' || mode === 'login'],
    ['recovery-code', mode === 'recover'],
  ]) {
    const input = $(id);
    input.required = visible;
    input.disabled = input.hidden = input.labels[0].hidden = !visible;
  }
  if (mode === 'login') $('user-name').value = ownerLogin();
  const password = $('auth-password');
  password.minLength = mode === 'login' ? 1 : 8;
  password.autocomplete =
    mode === 'login' ? 'current-password' : 'new-password';
  $('auth-password-label').textContent =
    mode === 'login' ? (deviceLogin ? '设备密码' : '密码') : '设置密码（至少 8 个字符）';
  const alt = $('auth-alternative');
  alt.hidden = mode === 'claim' && !viewer();
  alt.textContent =
    mode === 'login' ? '找回机主账号' : viewer() ? '返回控制台' : '返回登录';
  alt.onclick = () => {
    notice('');
    if (viewer()) return resetPage();
    showAuth(mode === 'login' ? 'recover' : 'login');
  };
}

function clearDrafts() {
  for (const key of Object.keys(sessionStorage)) {
    if (key.startsWith('spark-draft-') || key === 'spark-play-scene')
      sessionStorage.removeItem(key);
  }
}

function resetPage() {
  clearDrafts();
  history.replaceState(
    null,
    '',
    location.pathname + (location.hash === '#net' ? '#net' : ''),
  );
  location.reload();
}

$('pair-form').onsubmit = handle(async (event) => {
  event.preventDefault();
  if ($('auth-submit').disabled) return;
  const data = { password: $('auth-password').value };
  if (mode === 'login' || mode === 'join')
    data.name = $('user-name').value.trim();
  if (mode === 'claim') data.pin = $('pin').value.trim();
  if (mode === 'recover') data.code = $('recovery-code').value.trim();
  if (mode === 'join') data.token = joinToken;
  $('auth-submit').disabled = $('auth-alternative').disabled = true;
  try {
    const account = await api('/api/' + mode, data);
    $('pair-form').reset();
    if (!account.recovery_code) return resetPage();
    $('pair').hidden = true;
    $('recovered').hidden = false;
    $('recovery-value').replaceChildren(
      copyField('恢复码', account.recovery_code),
    );
    $('recovery-confirm').onclick = resetPage;
  } finally {
    $('auth-submit').disabled = $('auth-alternative').disabled = false;
  }
});

export async function authenticate() {
  const params = new URLSearchParams(location.hash.slice(1));
  const pin = params.get('pin');
  joinToken = params.get('join');
  profile = await api('/api/account');
  if (pin || joinToken) {
    history.replaceState(
      null,
      '',
      location.pathname + (params.get('next') === 'net' ? '#net' : ''),
    );
  }
  if (pin && !profile.claimed && !viewer()) {
    try {
      await api('/api/pair', { pin });
      profile = await api('/api/account');
    } catch (error) {
      notice(error);
    }
  }
  if (!viewer()) {
    showAuth(profile.claimed ? 'login' : 'claim');
    return false;
  }
  if (sessionStorage.getItem('spark-viewer') !== viewer()) {
    clearDrafts();
    sessionStorage.setItem('spark-viewer', viewer());
  }
  for (const item of document.querySelectorAll('[data-owner]'))
    item.hidden = !owner();
  $('team-link').hidden = !profile.claimed;
  return true;
}

let checking = false;
export async function verifySession() {
  if (checking || !viewer() || $('controls').hidden) return;
  checking = true;
  try {
    const current = await api('/api/account');
    if (
      current.user?.id !== viewer() ||
      current.claimed !== profile.claimed ||
      current.admin_login !== profile.admin_login ||
      JSON.stringify(current.user?.scenes) !==
        JSON.stringify(profile.user.scenes)
    )
      resetPage();
  } catch {
    // A network switch can interrupt the check. A socket reconnect retries it.
  } finally {
    checking = false;
  }
}
window.addEventListener('session-check', verifySession);
window.addEventListener('pageshow', verifySession);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) verifySession();
});


export function clearSecrets() {
  for (const id of [
    'pair-invite',
    'api-info',
    'api-test',
    'invite-result',
    'hotspot-qr',
    'csr-output',
  ])
    $(id).replaceChildren();
  $('hotspot-pair').open = false;
  $('cert-file').value = $('cert-text').value = $('password').value = '';
  $('show-key').hidden = false;
}

export async function openAccess() {
  $('lan-entry').replaceChildren();
  invite = await api('/api/invite');
  $('lan-entry').append(copyField('浏览器地址', invite.url));
  if (invite.stable)
    $('lan-entry').append(copyField('局域网设备名入口', invite.stable));
  $('show-qr').textContent = '显示设备入口二维码';
}

$('show-qr').onclick = handle(async () => {
  await openAccess();
  if ($('access').hidden) return;
  const img = el('img');
  img.src = '/api/qr';
  img.alt = '在同一局域网访问 Spark';
  img.width = 240;
  $('pair-invite').replaceChildren(
    img,
    el(
      'p',
      profile.claimed
        ? '扫码后用自己的账号登录。'
        : '首次认领时，请使用随箱的设备认领码。',
    ),
  );
});

function showClient(info) {
  if ($('api').hidden) return;
  $('show-key').hidden = true;
  $('api-info').replaceChildren(
    ...(info.lan && info.lan !== info.base
      ? [copyField('电脑局域网 Base URL', info.lan), copyField('当前连接 Base URL', info.base)]
      : [copyField('Base URL', info.base)]),
    copyField('API Key', info.key),
  );
}
$('show-key').onclick = handle(async () =>
  showClient(await api('/api/client')),
);
$('rotate-key').onclick = handle(async () => {
  if (!await askConfirmation('更换后，使用旧密钥的客户端都需要重新配置。继续？')) return;
  showClient(await api('/api/client/rotate', {}));
  $('api-test').replaceChildren();
  notice('个人密钥已更换。');
});
$('test-key').onclick = handle(async () => {
  const button = $('test-key');
  button.disabled = true;
  $('api-test').replaceChildren(el('p', '正在测试连接…'));
  try {
    const { base, key } = await api('/api/client');
    const endpoint = new URL(base + '/models');
    if (endpoint.origin !== location.origin)
      throw new Error('请从当前设备的服务地址测试连接。');
    const response = await fetch(endpoint, {
      headers: { Authorization: 'Bearer ' + key },
      redirect: 'error',
    });
    if (!response.ok)
      throw new Error((await response.text()) || '连接失败，请重试。');
    const models = (await response.json()).data.map((model) => model.id);
    if ($('api').hidden) return;
    $('api-test').replaceChildren(
      el(
        'p',
        models.length
          ? '已连通，可调用以下模型。'
          : '已连通，当前没有可调用的模型。',
      ),
      ...models.map((name) =>
        copyField(name === 'raytone-default' ? '常驻服务名' : '模型名称', name),
      ),
    );
  } catch (error) {
    $('api-test').replaceChildren(el('p', error.message));
  } finally {
    button.disabled = false;
  }
});

function sceneChoices(fieldset, scenes, selected) {
  fieldset.replaceChildren(el('legend', '允许使用的场景'));
  for (const scene of scenes) {
    const label = el('label');
    const check = el('input');
    check.type = 'checkbox';
    check.name = 'scenes';
    check.checked = selected.includes(scene.id);
    check.value = scene.id;
    label.append(check, scene.title);
    fieldset.append(label);
  }
}

function selectedScenes(form) {
  const scenes = new FormData(form).getAll('scenes');
  if (!scenes.length) throw new Error('请至少选择一个场景。');
  return scenes;
}

$('invite-form').onsubmit = handle(async (event) => {
  event.preventDefault();
  const form = $('invite-form');
  const scenes = selectedScenes(form);
  const button = form.querySelector('button');
  if (button.disabled) return;
  button.disabled = true;
  try {
    const result = await api('/api/team/invite', { scenes });
    if ($('team').hidden) return;
    const expiration = new Date(result.expires * 1000).toLocaleTimeString(
      'zh-CN',
    );
    const output = $('invite-result');
    output.replaceChildren(
      copyField('成员邀请链接', result.url),
      el('p', '在同一局域网打开。仅限一人使用，' + expiration + ' 到期。'),
    );
    if (result.qr) {
      const image = el('img');
      image.src = result.qr;
      image.alt = '扫码加入团队';
      image.width = 240;
      output.append(image);
    }
    output.scrollIntoView({ block: 'nearest' });
  } finally {
    button.disabled = false;
  }
});

function memberSettings(member, scenes) {
  const details = el('details');
  const form = el('form');
  const choices = el('fieldset');
  sceneChoices(choices, scenes, member.scenes);
  const remove = el('button', '移除成员', 'text-button');
  remove.type = 'button';
  remove.onclick = handle(async () => {
    if (!await askConfirmation('移除「' + member.name + '」并撤销其访问权限和密钥？')) return;
    await api('/api/team/revoke', { id: member.id });
    await loadTeam(scenes);
  });
  form.onsubmit = handle(async (event) => {
    event.preventDefault();
    await api('/api/team/scenes', {
      id: member.id,
      scenes: selectedScenes(form),
    });
    await loadTeam(scenes);
    notice('已更新成员权限。');
  });
  const actions = el('div', undefined, 'row');
  actions.append(el('button', '保存权限'), remove);
  form.append(choices, actions);
  details.append(
    el('summary', member.name + ' · ' + member.scenes.length + ' 个场景'),
    form,
  );
  return details;
}

async function loadTeam(scenes) {
  const data = await api('/api/team');
  const members = data.members.filter((m) => m.role === 'member');
  $('members').replaceChildren(
    ...members.map((m) => memberSettings(m, scenes)),
  );
  if (!members.length)
    $('members').append(el('p', '尚未添加其他成员。', 'muted'));
  $('sessions').replaceChildren();
  for (const session of data.sessions) {
    const item = el('div', undefined, 'session');
    const name = session.device || '浏览器';
    item.append(
      el('b', name),
      el('small', new Date(session.created * 1000).toLocaleString('zh-CN')),
    );
    if (session.current) item.append(el('span', '当前设备', 'muted'));
    else {
      const revoke = el('button', '退出此设备');
      revoke.onclick = handle(async () => {
        if (!await askConfirmation('让「' + name + '」退出登录？')) return;
        await api('/api/team/session', { id: session.id });
        await loadTeam(scenes);
      });
      item.append(revoke);
    }
    $('sessions').append(item);
  }
}

export async function openTeam(scenes) {
  sceneChoices($('invite-scenes'), scenes, ['chat']);
  await loadTeam(scenes);
}
