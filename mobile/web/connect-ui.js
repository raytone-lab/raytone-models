import { $, el } from './common.js';
import { icon } from './mobile-ui.js';

const panel = $('connect-panel');
const tabs = [...panel.querySelectorAll('button')];
const modes = ['hotspot','same','different'];
let revision = 0;
let network = {};
let proceed;
const features = {
  hotspot: ['连接设备热点','打开手机的 Wi-Fi 设置，加入机身标签上的热点。即使提示无法上网，也请保持连接。'],
  same: ['连接同一网络','将手机连接到盒子所在的 Wi-Fi。如果盒子使用网线，请连接同一路由器。'],
  different: ['暂时无法连接','请确认盒子已开机。手机和盒子不在同一网络时，可切换 Wi-Fi 或连接设备热点。'],
  checking: ['正在连接设备','正在检查连接并同步模型与配方。'],
  joined: ['已连接设备热点','可以直接使用本地模型，或为盒子设置 Wi-Fi。'],
  missing: ['找不到设备热点','靠近已开机的盒子，刷新手机的 Wi-Fi 列表。若盒子已联网，可改用同网连接。'],
  failed: ['仍然无法连接','请检查网络。如果设备地址已变化，请重新打开设备入口。'],
};
function present(step,mode=step){
  ++revision;
  const index=modes.indexOf(mode);
  panel.dataset.step=step;
  panel.style.setProperty('--position',Math.max(index,0)*100+'%');
  tabs.forEach((t,i)=>t.setAttribute('aria-pressed',String(index===i)));
  const [title,desc]=features[step];
  $('connect-title').textContent=title;
  $('connect-copy').textContent=desc;
  $('connect-symbol').replaceChildren(icon(step==='joined'?'check':'wifi'));
  const card=$('connect-card'),actions=$('connect-actions');
  card.replaceChildren();actions.replaceChildren();
  const row=(label,value)=>{
    const line=el('div');line.append(el('span',label),el('b',value));card.append(line);
  };
  const button=(text,fn)=>{
    const b=el('button',text,actions.children.length?'text-button':'primary');
    b.onclick=fn;actions.append(b);
  };
  if(step==='checking')return;
  if(step==='hotspot'){
    row('热点名称',network.hotspot_ssid || (network.direct && network.ssid) || '见机身标签');
    if(network.hotspot_ssid || network.direct)row('热点密码','见机身标签');
    button('已连接，继续',()=>check(mode));
    button('找不到热点',()=>present('missing',mode));
  }else if(step==='joined'){
    if(network.ssid)row('设备热点',network.ssid);
    if(!network.scanOnly)button('设置盒子 Wi-Fi',()=>finish('wifi-setup'));
    button('使用热点继续',()=>finish('recipes'));
  }else if(step==='missing'){
    button('返回热点设置',()=>present('hotspot'));
    button('使用同一网络',()=>present('same'));
  }else{
    if(network.ssid && !network.direct)row('盒子 Wi-Fi',network.ssid);
    else if(step==='different')row('连接方式','同一 Wi-Fi 或设备热点');
    else if(step==='same')row('连接方式','局域网直连');
    button(step==='same'?'连接设备':step==='failed'?'重新检测':'已切换网络，重新连接',()=>check(mode));
    button(mode==='hotspot'?'查看同网连接':'连接设备热点',()=>present(mode==='hotspot'?'same':'hotspot'));
  }
}
function finish(target){
  revision++;
  panel.hidden=true;
  $('loading').hidden=false;
  if(proceed){const done=proceed;proceed=null;done(target)}
  else location.reload();
}
async function check(mode){
  present('checking',mode);
  const id=revision;
  try{
    const timeout=AbortSignal.timeout(8000);
    const response=await fetch('/api/network/status',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"scan":false}',signal:timeout,cache:'no-store'});
    if(id!==revision)return;
    if([401,403].includes(response.status))return present('failed',mode);
    if(!response.ok)throw Error();
    const data=await response.json();
    if(id!==revision)return;
    network=data;
    if(data.offlinePreview && mode==='hotspot'){network={...data,ssid:'Raytone-A56A',direct:true}}
    if(network.direct)return present('joined','hotspot');
    if(data.pending)return finish('wifi-setup');
    if(!data.ssid && !data.scanOnly && !data.offlinePreview)return finish('wifi-setup');
    if(!data.ip && !data.direct)throw Error();
    finish('recipes');
  }catch{if(revision===id)present('failed',mode)}
}
export function connectGuide(mode='hotspot',data={},auto=false){
  network=data||{};
  document.title='Raytone · 连接设备';
  $('loading').hidden=true;
  panel.hidden=false;
  const pending=new Promise(resolve=>{proceed=resolve});
  tabs.forEach((tab,index)=>tab.onclick=()=>present(modes[index]));
  if(auto)check(mode);else {
    present(mode);
    const initial=revision;
    fetch('/api/network/status',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"scan":false}',cache:'no-store'})
      .then(r=>r.ok?r.json():null).then(data=>{
        if(!data||initial!==revision)return;
        network=data.offlinePreview?{...data,hotspot_ssid:'Raytone-A56A',ssid:data.ssid||'Studio 5G'}:data;
        present(mode);
      }).catch(()=>{});
  }
  window.scrollTo(0,0);
  return pending;
}
