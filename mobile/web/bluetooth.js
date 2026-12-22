import {$,api,el,askConfirmation,handle} from './common.js';
import {icon} from './mobile-ui.js';

let timer,revision=0,last='',searched=false;
export function bluetoothPage(page){
  clearTimeout(timer);
  const rev=++revision;
  if(page!=='bluetooth' && page!=='system')return;
  const full=page==='bluetooth';
  async function refresh(command){
    clearTimeout(timer);
    const button=$('bt-scan');
    if(command)button.disabled=true;
    try{
      const state=await api('/api/bluetooth',command);
      if(rev!==revision)return;
      const connected=state.devices.filter(d=>d.connected);
      $('bt-caption').textContent=connected.length?connected.map(d=>d.name).join('、'):state.powered===false?'已关闭':'连接键盘和鼠标';
      if(!full)return;
      if(state.busy==='scan')searched=true;
      button.disabled=!!state.busy;
      button.textContent=state.busy==='scan'?'搜索中…':state.powered===false?'开启':'搜索';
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
        last='';$('bt-info').textContent=command?error.message:'蓝牙服务未连接';
        $('bt-devices').replaceChildren();button.textContent='重试';button.disabled=false;
        button.onclick=()=>refresh();
      }else $('bt-caption').textContent='蓝牙服务未连接';
    }
  }
  refresh();
}
function render(state,run){
  const {busy,error,code,devices,powered}=state;
  const info=$('bt-info'),list=$('bt-devices');
  const target=devices.find(d=>d.id===state.target);
  list.replaceChildren();
  info.textContent=error || (code?'请在蓝牙键盘上输入以下数字，然后按回车键。':
    busy==='connect'?`正在连接 ${target?.name || '外设'}…`:busy==='disconnect'?'正在断开…':busy==='power'?'正在开启蓝牙…':
    !powered?'开启盒子蓝牙后，即可连接键盘和鼠标。':busy==='scan'?'正在搜索盒子附近的键盘和鼠标…':
    searched&&!devices.length?'没有找到键盘或鼠标，请检查配对模式后重新搜索。':'请让键盘或鼠标进入配对模式，再点「搜索」。');
  if(code)info.append(el('strong',code));
  if(!powered)return;
  for(const saved of [true,false]){
    const group=devices.filter(d=>!!(d.connected||d.paired)===saved);
    if(!group.length)continue;
    list.append(el('h2',saved?'我的设备':'附近的设备'));
    const section=el('div',undefined,'bt-group');list.append(section);
    for(const d of group){
      const row=el('div',undefined,'bt-row'),title=el('div');
      title.append(el('b',d.name),el('small',d.connected?'已连接':d.paired?'已配对':d.type==='keyboard'?'键盘':'鼠标',d.connected?'ready':''));
      const btn=el('button',d.connected?'断开':d.paired?'连接':'配对');
      btn.setAttribute('aria-label',btn.textContent+' '+d.name);
      btn.disabled=!!busy;
      btn.onclick=handle(async()=>{
        if(!await askConfirmation(d.connected?`断开盒子与「${d.name}」的连接？`:`将「${d.name}」连接到盒子？`))return;
        await run(d.connected?'disconnect':'connect',d.id);
      });
      row.append(icon(d.type),title,btn);section.append(row);
    }
  }
}
