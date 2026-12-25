import {spawn} from 'node:child_process';
import {randomBytes} from 'node:crypto';
import {readFile, writeFile, rename} from 'node:fs/promises';
import {networkInterfaces} from 'node:os';
import {createInterface} from 'node:readline';
import {setTimeout as delay} from 'node:timers/promises';

const root = `${process.env.XDG_RUNTIME_DIR}/raytone-wifi`;
const token = () => randomBytes(24).toString('hex');
const device = process.env.RAYTONE_INTERFACE;
export function validNetwork(data, networks, manual=false) {
  const {ssid,password,security} = data;
  if (typeof ssid !== 'string' || !ssid || /[\0\r\n]/.test(ssid) || Buffer.byteLength(ssid)>32 || typeof password !== 'string') return false;
  const row=networks.find(n=>n.ssid===ssid);
  if (!row && (!manual || !['open','sae','wpa-psk'].includes(security))) return false;
  if (row && /802\.1X|Enterprise|EAP|WEP|OWE/i.test(row.security)) return false;
  if (row ? !row.security || row.security==='--' : security==='open') return security==='open' && !password;
  return (!row || security===(row.security==='WPA3'?'sae':'wpa-psk')) && !password.includes('\0') &&
    ((Buffer.byteLength(password)>=8 && Buffer.byteLength(password)<=63) || (security==='wpa-psk' && /^[a-f0-9]{64}$/i.test(password)));
}

export async function begin(data, origin) {
  const child=spawn('systemd-run',['--user','--quiet','--wait','--pipe','--working-directory='+process.cwd(),
    '/usr/bin/python3','dev/wifi_switch.py'],{stdio:['pipe','pipe','ignore']});
  const lines=createInterface({input:child.stdout});
  child.stdin.on('error',()=>{});
  child.on('error',()=>lines.close());
  child.stdin.end(JSON.stringify({...data,origin,device,alias:`rt-${token().slice(0,24)}.local`,proof:token(),ticket:token()}));
  for await (const line of lines) return JSON.parse(line);
  throw Error('无法准备网络切换');
}

async function pending() {
  const state=JSON.parse(await readFile(root+'/state','utf8'));
  if(state.device!==device || state.until*1000<Date.now()) throw Error();
  return state;
}

// A fresh .local name per attempt avoids stale DHCP results. Never expose the
// session cookie, QR URL, or the single-use return ticket to the lookup endpoint.
export function handoff(lan, port, cookie) {
  let publisher, name;
  const bound=()=>networkInterfaces()[device]?.some(i=>i.address===lan);
  async function advertise(){
    const state=await pending().catch(()=>null);
    const alias=state && bound() && ['ready','restored'].includes(state.phase) ? state.alias : null;
    if(name===alias && publisher?.exitCode===null)return;
    publisher?.kill(); publisher=null; name=alias;
    if(alias){
      publisher=spawn('avahi-publish',['-a','-R',alias,lan],{stdio:'ignore'});
      publisher.on('error',()=>{name=null});
    }
  }
  setInterval(advertise,1500).unref();
  return async (req,res)=>{
    try {
      const state=await pending();
      const same=req.method==='GET' && !req.headers.origin && `http://${req.headers.host}`===state.origin;
      if(!bound() || (!same && req.headers.origin!==state.origin))throw Error();
      const host=`${lan}:${port}`;
      const restored=state.phase==='restored';
      const originalPortal=restored && req.socket.remoteAddress==='127.0.0.1' && `http://${req.headers.host}`===state.origin;
      if(req.method==='GET' && req.url==='/wifi/lookup' && (originalPortal || [host,`${state.alias}:${port}`].includes(req.headers.host))){
        res.setHeader('Access-Control-Allow-Origin',state.origin);
        return res.end(JSON.stringify({proof:state.proof,ip:lan,phase:state.phase}));
      }
      if(req.method!=='POST'||req.url!=='/wifi/return'||(!originalPortal && req.headers.host!==host) || !['ready','restored'].includes(state.phase))throw Error();
      let body=''; for await(const chunk of req){body+=chunk;if(body.length>128)throw Error()}
      if(new URLSearchParams(body).get('ticket')!==state.ticket)throw Error();
      if(!restored){
        await writeFile(`${root}/${state.ticket}`,'',{flag:'wx'});
        for(let n=0;n<50;n++){
          await delay(150);
          const next=await pending();
          if(next.ticket!==state.ticket)throw Error();
          if(next.phase==='saved')break;
          if(n===49)throw Error();
        }
      }
      await rename(root+'/state',root+'/finished');
      if(originalPortal)return res.writeHead(303,{Location:'/remote#wifi-restored'}).end();
      return res.writeHead(303,{'Set-Cookie':cookie+'; HttpOnly; SameSite=Lax; Path=/; Max-Age=28800',Location:restored?'/remote#wifi-restored':'/remote#wifi-joined'}).end();
    }catch{return res.writeHead(409).end('连接已变化，请返回原页面重试。')}
  };
}
