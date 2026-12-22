import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';

let current={devices:[]}, job, updated=0;
function start(op,id){
  const child=spawn('python3',['-u','dev/box_bluetooth.py',op,id],{timeout:95000,stdio:['ignore','pipe','inherit']});
  let reported=false;
  current={...current,busy:op,target:id,error:'',code:''};
  const lines=createInterface({input:child.stdout});
  lines.on('line',line=>{
    try{
      const data=JSON.parse(line);
      current={...current,...data};
      if(data.devices || data.error)reported=true;
    }catch{child.kill()}
  });
  job=new Promise(resolve=>{
    child.on('error',()=>{reported=false});
    child.on('close',exit=>{
      if(exit!==0||!reported)current.error='无法读取盒子蓝牙，请检查蓝牙服务';
      if(!current.error && op==='connect' && !current.devices.some(d=>d.id===id&&d.connected))current.error='未能连接，请重新搜索';
      current.busy='';current.code='';current.target='';updated=Date.now();job=null;resolve();
    });
  });
}
export async function bluetooth(req,res,origin){
  res.setHeader('Content-Type','application/json; charset=utf-8');
  if(req.method==='GET'){
    if(!job && Date.now()-updated>3500)start('status','');
    if(current.busy==='status')await job;
  }else if(req.method==='POST' && req.headers.origin===origin){
    let raw='';
    for await(const chunk of req){raw+=chunk;if(raw.length>512)throw Error()}
    const {op,id=''}=JSON.parse(raw);
    if(!['scan','connect','disconnect','power'].includes(op))throw Error();
    if(['connect','disconnect'].includes(op)&&!current.devices.some(d=>d.id===id))throw Error();
    if(job)return res.writeHead(409).end('蓝牙正忙，请稍后重试');
    start(op,id);
  }else return res.writeHead(403).end();
  res.end(JSON.stringify(current));
}
