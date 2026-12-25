import { $, el } from './common.js';
import { icon } from './mobile-ui.js';

function screen(ssid) {
  const page = $('wifi-transfer');
  const art = document.querySelector('.connect-art').cloneNode(true);
  const symbol = art.querySelector('#connect-symbol');
  symbol.removeAttribute('id');
  const title = el('h1','');
  const copy = el('p','');
  const name = el('strong',ssid);
  const action = el('button','已切换，重新检测','primary');
  const hint = el('small','');
  const footer = el('div','','transfer-footer');
  footer.append(hint,action);
  page.replaceChildren(art,title,copy,name,footer);
  page.oncancel = e => e.preventDefault();
  page.showModal();
  function show(step, heading, message) {
    page.dataset.step=step;
    title.textContent=heading;
    copy.textContent=message;
    symbol.replaceChildren(icon(step==='done'?'check':'wifi'));
    action.hidden=step==='start'||step==='done';
  }
  return {show,action,hint};
}

export function waitForBox(ssid, {alias,proof,ticket,port}) {
  const {show,action,hint}=screen(ssid);
  show('start','盒子正在连接 Wi-Fi','请保持此页面打开，连接可能会暂时中断。');
  const started=Date.now();
  const destinationPort=port || location.port || '4197';
  const address=`http://${alias}:${destinationPort}`;
  let timer, checking=false, finished=false, phase='start';
  function update(){
    const left=Math.ceil(120-(Date.now()-started)/1000);
    const next=left<=0?'timeout':left<=117?'wait':'start';
    if(next!==phase){
      phase=next;
      if(phase==='wait')show('wait','请确认手机 Wi-Fi','如果手机尚未连接下方网络，请在系统设置中连接。返回此页后将自动检测盒子。');
      else {
        show('timeout','暂未找到盒子','请查看盒子的网络状态。若已连接下方网络，请用手机加入同一网络，重新扫描设备配对码。若连接失败，请重新加入原网络或盒子热点。');
        action.textContent='重新检测';
      }
    }
    hint.textContent=left>0 ? '正在检测盒子，手机回连不影响盒子保存网络' : '本次检测超时不会断开盒子网络';
  }
  const clock=setInterval(update,1000);
  async function lookup(origin){
    const response=await fetch(origin+'/wifi/lookup',{credentials:'omit',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(3500)});
    if(!response.ok)throw Error();
    const data=await response.json();
    if(data.proof!==proof || !['ready','restored'].includes(data.phase) || !/^\d{1,3}(\.\d{1,3}){3}$/.test(data.ip))throw Error();
    return data;
  }
  async function check(){
    if(finished || checking || document.hidden)return;
    clearTimeout(timer);
    checking=action.disabled=true;
    try {
      const {ip,phase}=await Promise.any([lookup(address),lookup(location.origin)]);
      const origin=phase==='restored' && !location.port ? location.origin : `http://${ip}:${destinationPort}`;
      // Check the actual destination too: .local can resolve to an old lease.
      await lookup(origin);
      finished=true;
      clearInterval(clock);
      hint.textContent='正在确认设备…';
      // The gateway defaults to no-referrer, which makes a form POST's
      // Origin null. Send only our origin for this final navigation.
      const policy=el('meta');
      policy.name='referrer'; policy.content='strict-origin';
      document.head.append(policy);
      const form=el('form','');
      form.action=origin+'/wifi/return';
      form.method='POST';
      const field=el('input','');
      field.type='hidden'; field.name='ticket'; field.value=ticket;
      form.append(field); document.body.append(form); form.submit();
    } catch {
      action.disabled=false;
      checking=false;
      if(Date.now()-started<245000)timer=setTimeout(check,2000);
      else hint.textContent='检测已超时，请重新打开盒子的设备入口';
    }
  }
  action.onclick=check;
  document.addEventListener('visibilitychange',check);
  window.addEventListener('online',check);
  timer=setTimeout(check,3000);
}

export async function finishTransfer(restored){
  const response=await fetch('/api/network/status',{cache:'no-store'});
  if(!response.ok)throw Error('无法核对盒子网络');
  const wifi=await response.json();
  const {show,action}=screen(wifi.ssid || '');
  if(restored || !wifi.ssid || wifi.direct || !wifi.ip){
    show('retry',restored?'已恢复原连接':'请重新检查网络','新 Wi-Fi 未确认，请检查密码和信号后重试。');
    action.textContent='重新选择 Wi-Fi';
    await new Promise(resolve=>{action.onclick=resolve});
  }else{
    show('done','连接成功','已重新连接盒子，正在同步模型和场景。');
    await new Promise(resolve=>setTimeout(resolve,1100));
  }
  $('wifi-transfer').close();
  history.replaceState(null,'',restored || !wifi.ssid || wifi.direct || !wifi.ip ? '#wifi-setup':'#recipes');
}
