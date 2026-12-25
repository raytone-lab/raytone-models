import {begin,handoff,validNetwork} from './handoff.mjs';
import {desktopWake} from './wake.mjs';
import {deviceHost,localPeers} from './device-entry.mjs';
import {pairingPanel} from './pairing-panel.mjs';
import {networkInterfaces} from 'node:os';
import {bluetooth} from './bluetooth.mjs';
import {promisify} from 'node:util';
import {execFile} from 'node:child_process';
import {spawn} from 'node:child_process';
import {createHash,randomBytes} from 'node:crypto';
import {isIPv4} from 'node:net';
import {writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {boxBridge,desktopSignature} from './box-bridge.mjs';
import {WebSocketServer} from 'ws';
import {mapBox} from './map-box.mjs';
process.umask(0o077);
const [box,lan,port='4196']=process.argv.slice(2);
const privateIP=ip=>isIPv4(ip)&&/^(192\.168|10|172\.(1[6-9]|2\d|3[01]))\./.test(ip);
if(![box,lan].every(privateIP)||!/^\d+$/.test(port))throw Error('指定盒子与本机局域网地址及端口');
const host=`${lan}:${port}`;
const worker=await readFile(new URL('box_worker.py',import.meta.url),'base64');
const direct=box===lan;
const canWake=direct && process.env.RAYTONE_LAUNCH==='1';
function startWorker(){
 const options={stdio:['pipe','pipe','inherit']};
 const child=direct?spawn('python3',['-u','dev/box_worker.py',box],options):spawn('ssh',['-T','-oStrictHostKeyChecking=yes','-oServerAliveInterval=10',`raytone@${box}`,`python3 -u -c "import base64;exec(base64.b64decode('${worker}'))"`],options);
 child.on('exit',()=>process.exit(1));
 return child;
}
const {call,dispatch}=boxBridge(box,startWorker,direct);
const first=await call(null);
// The installed Box is shared on its own LAN. Keep the development SSH bridge private.
const shared=direct && port==='4197';
const entryHost=shared ? deviceHost() || lan : host;
const entryPath=shared ? '' : '/join/'+randomBytes(24).toString('base64url');
const entryUrl='http://'+entryHost+entryPath;
const cookie=shared ? null : `rt${port}=${randomBytes(24).toString('base64url')}`;
const links=networkInterfaces();
const local=shared && localPeers(lan,process.env.RAYTONE_INTERFACE ?
  links[process.env.RAYTONE_INTERFACE] || [] : Object.values(links).flat());
const validHost=req=>shared ? [entryHost,lan].includes(req.headers.host?.toLowerCase().replace(/:80$/,'')) : req.headers.host===host;
const session=req=>shared || req.headers.cookie?.split('; ').includes(cookie);
const trustedPeer=req=>!shared || local(req.socket.remoteAddress);
const publicPort=shared ? '' : port;
const transfer=canWake && process.env.RAYTONE_INTERFACE && process.env.XDG_RUNTIME_DIR ? handoff(lan,publicPort,cookie) : null;
let panel;
const routes={};
const history=[];
let scanTask;
async function network(mode,...args){
 const {stdout}=await promisify(execFile)('python3',['dev/box_wifi.py',mode,...args],{timeout:22000});
 return JSON.parse(stdout);
}
let busy=false,task,result={};
function sync(d){
 if(d.device!==first.device)process.exit(1);
 panel?.network(d.ssid,d.hotspot);
 Object.assign(routes,mapBox(d,entryHost));Object.assign(routes["/api/state"],desktopData,{canWake});
 Object.assign(routes['/api/state'],result,{busy});
}
const videos=new Map();
import {realpath,stat} from 'node:fs/promises';
import {createReadStream} from 'node:fs';
import {homedir} from 'node:os';
async function projectVideos(chat){
 const next=new Map();
 for(const row of chat.current.messages){
  const file=row.localVideo;delete row.localVideo;
  if(!direct||!file)continue;
  const path=await realpath(file).catch(()=>null);
  if(!path?.startsWith(homedir()+'/Videos/Raytone/')||!path.endsWith('.mp4'))continue;
  row.artifact_id=createHash('sha256').update(path).digest('hex');next.set(row.artifact_id,path);
 }
 videos.clear();for(const [id,path] of next)videos.set(id,path);
}
let desktopData={desktopLinked:false};
let settling;
async function desktop(command){
 const {desktop:d}=await dispatch({desktop:command});
 if(d.error)throw Error(d.error);
 if(!d.chat?.current)throw Error('桌面对话不可用');
 await projectVideos(d.chat);
 // Keep the last loading frame until the matching model inventory is ready.
 // A periodic snapshot started before the desktop finished can still be stale.
 if(desktopData.sceneLoad && !d.sceneLoad){
  settling??=call(null).finally(()=>{settling=null});
  const snapshot=await settling;
  sync(snapshot);
 }
 desktopData={desktopLinked:true,chatCommands:true,chat:d.chat,listMode:d.listMode,desktopPage:d.page,scenePreview:d.scenePreview,sceneControls:Object.hasOwn(d,'sceneLoad'),sceneLoad:d.sceneLoad};
 Object.assign(routes['/api/state'],desktopData);
 return d;
}
sync(first);
async function probe(activate=false){
 try{await desktop({op:'state',activate});return true}
 catch{
  desktopData={desktopLinked:false,chatCommands:false,chat:null,sceneControls:false,sceneLoad:null,desktopPage:null};
  Object.assign(routes['/api/state'],desktopData);
  return false;
 }
}
const wake=desktopWake(probe);
if(!canWake)await probe();
let checking=false;
setInterval(async()=>{
 if(checking||busy||(!direct&&task)||!sockets.clients.size)return;
 checking=true;
 try{await probe()}
 finally{
  checking=false;
  if(!direct || Date.now()-lastBroadcast>=5000 || desktopSignature(desktopData)!==lastDesktop)broadcast();
 }
},direct?350:900);
const server=createServer(async(req,res)=>{
 res.setHeader('Cache-Control','no-store');res.setHeader('Referrer-Policy','no-referrer');res.setHeader('X-Frame-Options','DENY');
 if(!trustedPeer(req))return res.writeHead(403).end();
 if(transfer && req.url.startsWith('/wifi/'))return transfer(req,res);
 if(!validHost(req)){
  if(shared && req.socket.remoteAddress==='127.0.0.1' && ['GET','HEAD'].includes(req.method)
     && ['/hotspot-detect.html','/generate_204','/gen_204','/library/test/success.html'].includes(req.url.split('?')[0])){
   return res.writeHead(302,{Location:entryUrl+'/'}).end();
  }
  return res.writeHead(421).end();
 }
 const origin='http://'+req.headers.host;
 const path=req.url.split('?')[0];
 if(req.headers.origin && req.headers.origin!==origin)return res.writeHead(403).end();
 if(shared ? path==='/' && ['GET','HEAD'].includes(req.method) : req.method==='GET' && req.url===entryPath){
  if(req.method==='GET')panel?.joined(req.socket.remoteAddress);
  if(cookie)res.setHeader('Set-Cookie',cookie+'; HttpOnly; SameSite=Lax; Path=/; Max-Age=28800');
  return res.writeHead(303,{Location:'/remote#recipes'}).end();
 }
 if(!session(req))return res.writeHead(403).end('请扫描设备二维码');
 if(canWake && path==='/api/desktop/wake'){
  if(req.method!=='POST'||req.headers.origin!==origin)return res.writeHead(403).end();
  if(busy)return res.writeHead(409).end('正在切换模型，请稍后重试');
  try{await wake();broadcast();return res.end('{}')}
  catch{return res.writeHead(503).end('暂时无法打开 Raytone，请重试')}
 }
 if(direct && path==='/api/bluetooth'){
  try{return await bluetooth(req,res,origin)}catch{return res.writeHead(400).end('请刷新蓝牙设备列表')}
 }
 if(path.startsWith('/media/')&&req.method==='GET'){
  try{
   const file=videos.get(path.slice(7));
   if(!file||!desktopData.desktopLinked)return res.writeHead(404).end();
   const {size}=await stat(file);
   const r=req.headers.range?.match(/^bytes=(\d+)-(\d*)$/);
   const start=r?Number(r[1]):0,end=r?.[2]?Math.min(Number(r[2]),size-1):size-1;
   if(start>end||(!r&&req.headers.range))return res.writeHead(416,{'Content-Range':`bytes */${size}`}).end();
   if(r)res.setHeader('Content-Range',`bytes ${start}-${end}/${size}`);
   res.writeHead(r?206:200,{'Content-Type':'video/mp4','Accept-Ranges':'bytes','Content-Length':end-start+1});
   const stream=createReadStream(file,{start,end});res.on('close',()=>stream.destroy());stream.on('error',()=>res.destroy());return stream.pipe(res);
  }catch{return res.writeHead(404).end()}
 }
 if(path==='/api/history' &&req.method==='GET')return res.end(JSON.stringify({items:history}));
 if(direct && ['/api/network/status','/api/network/disconnect','/api/network/join'].includes(path)){
  try{
   const post=req.method==='POST'&&req.headers.origin===origin;
   if(!post&&req.method!=='GET')return res.writeHead(403).end();
   let raw='';for await(const chunk of req){raw+=chunk;if(raw.length>2048)throw Error()}
   const data=JSON.parse(raw||'{}');
   if(path.endsWith('/join')){
    if(!transfer||!post||busy||desktopData.sceneLoad)return res.writeHead(409).end('请等待当前任务完成');
    const wifi=await network('status');
    if(!wifi.ssid||data.ssid===wifi.ssid||!validNetwork(data,wifi.networks,wifi.direct))return res.writeHead(400).end('请检查网络名称和 Wi-Fi 密码后重试');
    const {alias,proof,ticket}=await begin({ssid:data.ssid,security:data.security,password:data.password},origin);
    return res.end(JSON.stringify({alias,proof,ticket,port:publicPort}));
   }
   if(path.endsWith('/disconnect')){
    if(!post||busy||data.ssid!==routes['/api/network/status'].ssid)return res.writeHead(409).end('请检查当前网络和任务');
    await network('disconnect',data.ssid);return res.end('{}');
   }
   if(data.scan&&post&&!scanTask)scanTask=network('scan').finally(()=>scanTask=null);
   const wifi=await (data.scan && post ? scanTask : network('status'));
   return res.end(JSON.stringify({...routes[path],...wifi,canDisconnect:!transfer,scanOnly:!transfer,handoff:Boolean(transfer)}));
  }catch{return res.writeHead(503).end('网络操作未完成，请重新扫描')}
 }
 if(['/api/desktop','/api/chat/commands'].includes(path)&&req.method==='POST'&&req.headers.origin===origin){
  try{
   let raw='';for await(const chunk of req){raw+=chunk;if(raw.length>24000)throw Error('输入过长')}
   const q=JSON.parse(raw);
   const chat=path==='/api/chat/commands';
   if(chat){
    if(!['new','mode','select','draft','send','stop','configure','playback'].includes(q.op))throw Error('无效操作');
    if(q.op==='playback' && (!videos.has(q.artifact_id) || typeof q.playing!=='boolean' ||
       !Number.isSafeInteger(q.position_ms) || q.position_ms<0))throw Error('播放参数无效');
   }else if(!(q.op==='page'&&['recipes','models','chat'].includes(q.page)||q.op==='scene'&&typeof q.stop==='boolean'&&routes['/api/state'].plansV3.some(p=>p.native&&p.id===q.id&&JSON.stringify(p.parts)===JSON.stringify(q.parts))||q.op==='layout'&&typeof q.listMode==='boolean'))throw Error('无效操作');
   if(busy)throw Error('设备正在切换模型');
   const d=await desktop(chat?{op:'chat',command:q}:q);
   broadcast();return res.end(JSON.stringify(chat?{state:d.chat}:d));
  }catch(e){return res.writeHead(e.message==='会话已变化'?409:400).end(e.message)}
 }
 if(path==='/api/action' &&req.method==='POST'&&req.headers.origin===origin){
  try{
   let raw='';for await(const chunk of req){raw+=chunk;if(raw.length>24000)throw Error('输入过长')}
   const {action,scene,id,prompt,parts}=JSON.parse(raw);
   if(busy)throw Error('设备忙，请稍后重试');
   const item=routes['/api/state'].scenes.find(s=>s.id===scene);
   const state=routes['/api/state'];
   if(action==='scene-start'||action==='scene-stop'){
     const plan=state.plansV3.find(p=>p.native && p.id===id);
     if(!plan || JSON.stringify(plan.parts)!==JSON.stringify(parts) || (action==='scene-start'?!plan.available:!plan.registered))throw Error('场景状态已变化，请刷新');
   }else if(action==='profile-stop'){
     if(!id || state.profile!==id || !state.plansV3.some(p=>p.profileId===id))throw Error('当前场景已变化，请刷新');
   }else if(action==='profile'?!routes['/api/state'].profiles.some(p=>p.id===id):!item||item.recipe!==id||!['scene','preload','stop'].includes(action))throw Error('当前固件不支持该操作');
   if(action==='scene'&&(typeof prompt!=='string'||!prompt.trim()))throw Error('请输入内容');
   res.ownsAction=true;busy=true;result={scene,prompt,text:''};broadcast();
   await task;
   const d=await call({action:action==='profile-stop'?'stop':action,id,prompt,parts});
   result={scene,prompt,text:d.text||''};
   if(action==='scene'){history.unshift({...result,created:Date.now()/1000});history.length=Math.min(50,history.length)}
   busy=false;sync(d);broadcast();return res.end('{}');
  }catch(e){if(res.ownsAction){busy=false;result={...result,error:e.message};broadcast()}return res.writeHead(400).end(e.message)}
 }
 const file=path==='/remote'?'remote.html':path.match(/^\/assets\/([\w%.-]+)$/)?.[1];
 if(file&&req.method==='GET')try{
  const body=await readFile(new URL('../web/'+file,import.meta.url));
  return res.writeHead(200,{'Content-Type':({html:'text/html',js:'text/javascript',css:'text/css',svg:'image/svg+xml'})[file.split('.').pop()]+'; charset=utf-8'}).end(body);
 }catch{return res.writeHead(404).end()}
 if(Object.hasOwn(routes,path)&&(req.method==='GET'||path==='/api/network/status'))return res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify(routes[path]));
 res.writeHead(403).end('当前固件暂不支持该操作');
});
const sockets=new WebSocketServer({server,path:'/ws/state',verifyClient:({origin,req})=>
 trustedPeer(req) && validHost(req) && session(req) && origin==='http://'+req.headers.host});
sockets.on('connection',(client,req)=>{
 panel?.connected(req.socket.remoteAddress,client);
 client.send(JSON.stringify(routes['/api/state']));
 if(!direct)return;
 let alive=true;
 client.on('pong',()=>{alive=true});
 const heartbeat=setInterval(()=>{
  if(client.readyState!==1)return;
  if(!alive)return client.terminate();
  alive=false;
  client.ping();
  if(Date.now()-lastBroadcast>=5000)broadcast();
 },6000);
 client.once('close',()=>clearInterval(heartbeat));
});
let lastBroadcast=0,lastDesktop;
function broadcast(){
 lastBroadcast=Date.now();
 lastDesktop=desktopSignature(desktopData);
 const data=JSON.stringify(Object.assign(routes['/api/state'],result,{busy}));
 for(const client of sockets.clients)if(client.readyState===1)client.send(data);
}
setInterval(()=>{if(!busy&&!task)task=call(null).then(d=>{sync(d);broadcast()}).catch(()=>process.exit(1)).finally(()=>task=null)},12000);
const qr=(await import('qrcode')).default;
if(canWake && process.env.XDG_RUNTIME_DIR){
 const online=()=>server.listening && Object.values(networkInterfaces()).flat().some(info=>info.address===lan);
 try{
  panel=await pairingPanel(process.env.XDG_RUNTIME_DIR,port,entryUrl,qr,online);
  panel.network(first.ssid,first.hotspot);
 }
 catch(error){console.warn('Desktop pairing panel unavailable:',error.code)}
}
server.listen(Number(port),lan,async()=>{
 if(direct)await writeFile("entry.txt",entryUrl,{mode:0o600});
 await qr.toFile(`raytone-${box}.png`,entryUrl,{width:440,margin:4});
 console.log(first.device,first.ssid,first.instances.map(i=>i.id),routes['/api/state'].scenes.map(s=>[s.id,s.running]));
});
if(canWake){
 // systemd restarts the gateway on a new DHCP address.
 setInterval(()=>{
  const ips=networkInterfaces()[process.env.RAYTONE_INTERFACE] || [];
  if(ips.some(i=>privateIP(i.address)) && !ips.some(i=>i.address===lan))process.exit(1);
 },5000);
}else setTimeout(()=>process.exit(),28800000);
