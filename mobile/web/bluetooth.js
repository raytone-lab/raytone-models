import {$,api,el,askConfirmation,handle} from './common.js';
import {icon} from './mobile-ui.js';

let timer,revision=0,last='',searched=false;
export function bluetoothPage(page){
  clearTimeout(timer);
  const rev=++revision;
  if(page!=='bluetooth' && page!=='system')return;
  last='';searched=false;
  const full=page==='bluetooth';
  async function refresh(command){
    clearTimeout(timer);
    const button=$('bt-scan');
    if(command)button.disabled=true;
    try{
      const state=await api('/api/bluetooth',command);
      if(rev!==revision)return;
      const connected=state.devices.filter(d=>d.connected);
      $('bt-caption').translate=!connected.length;
      $('bt-caption').textContent=connected.length?connected.map(d=>d.name).join('、'):state.powered===false?'已关闭':'连接键盘和鼠标';
      $('bt-badge').hidden=!connected.length;
      $('bt-badge').textContent='已连接';
      if(!full){timer=setTimeout(()=>refresh(),5000);return}
      if(state.busy==='scan')searched=true;
      button.disabled=!!state.busy;
      button.textContent=state.busy==='scan'?'正在搜索…':state.powered===false?'开启蓝牙':searched?'重新搜索':'搜索附近设备';
      button.hidden=!!state.busy && state.busy!=='scan';
      button.onclick=handle(()=>refresh({op:state.powered===false?'power':'scan'}));
      const stamp=JSON.stringify(state);
      if(last!==stamp){
        last=stamp;
        render(state,async(op,id)=>{if(rev===revision)await refresh({op,id})});
      }
      timer=setTimeout(()=>refresh(),state.busy?500:4000);
    }catch(error){
      if(rev!==revision)return;
      if(full){
        last='';button.hidden=false;$('bt-panel').removeAttribute('data-busy');$('bt-info').textContent=command?error.message:'蓝牙服务未连接';
        $('bt-devices').replaceChildren();button.textContent='重试';button.disabled=false;
        button.onclick=()=>refresh();
      }else {$('bt-badge').hidden=true;$('bt-caption').translate=true;$('bt-caption').textContent='蓝牙服务未连接'}
    }
  }
  refresh();
}
function render(state,run){
  const {busy,error,code,devices,powered}=state;
  const info=$('bt-info'),list=$('bt-devices');
  const target=devices.find(d=>d.id===state.target);
  list.replaceChildren();
  const nearby=devices.filter(d=>!d.connected&&!d.paired&&!d.stale).length;
  const connected=devices.filter(d=>d.connected).length;
  const panel=$('bt-panel');
  panel.dataset.busy=busy||'';
  panel.classList.toggle('compact',devices.length>0&&!code);
  const heading=error?'操作未完成':code?'输入配对码':busy==='connect'?'正在连接':busy==='disconnect'?'正在断开':busy==='power'?'正在开启蓝牙':
    !powered?'蓝牙已关闭':busy==='scan'?'正在查找键盘和鼠标':nearby?`发现 ${nearby} 台附近设备`:connected?`已连接 ${connected} 台设备`:searched?'未发现新设备':'连接键盘和鼠标';
  const hint=error || (code?'在蓝牙键盘上输入下方数字，然后按回车键。':target?.name || (!powered?'开启后，盒子就可以搜索附近的键盘和鼠标。':
    busy==='scan'?'请保持配对灯快闪，找到设备即可配对。':nearby?'选择下方设备，与盒子配对。':searched?'切到蓝牙模式，长按配对键至指示灯快闪。':
    connected?'请先让新设备进入配对模式。':'长按键鼠的蓝牙配对键，直到指示灯快闪。'));
  info.replaceChildren(el('b',heading),el('p',hint));
  if(code)info.append(el('strong',code));
  if(!powered)return;
  for(const saved of [true,false]){
    const group=devices.filter(d=>!!(d.connected||d.paired)===saved);
    if(!group.length)continue;
    list.append(el('h2',saved?'我的设备':'附近的设备'));
    const section=el('div',undefined,'bt-group');list.append(section);
    for(const d of group){
      const row=el('div',undefined,'bt-row'),title=el('div');
      title.append(el('b',d.name),el('small',d.stale?'信号已消失':d.connected?'已连接':d.paired?'已配对':d.type==='keyboard'?'键盘':'鼠标',d.connected?'ready':''));
      const btn=el('button',d.stale?'重新搜索':d.connected?'断开':d.paired?'连接':'配对');
      btn.setAttribute('aria-label',btn.textContent+' '+d.name);
      btn.disabled=!!busy && (busy!=='scan' || !!d.stale);
      btn.onclick=handle(async()=>{
        if(d.stale)return run('scan','');
        if(!await askConfirmation(d.connected?`断开盒子与「${d.name}」的连接？`:`将「${d.name}」连接到盒子？`))return;
        await run(d.connected?'disconnect':'connect',d.id);
      });
      row.append(icon(d.type),title,btn);section.append(row);
    }
  }
}
