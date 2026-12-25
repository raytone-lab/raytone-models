import {mkdir,writeFile} from 'node:fs/promises';
import {renameSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';

export async function pairingPanel(runtime,port,url,qr,online=()=>true){
 const directory=join(runtime,`raytone-pairing-${port}`);
 await mkdir(directory,{recursive:true,mode:0o700});
 const options={scale:10,margin:4,color:{dark:'#10141fff',light:'#ffffff00'}};
 const image=join(directory,'code.png');
 await writeFile(image+'.tmp',await qr.toBuffer(url,options),{mode:0o600});
 renameSync(image+'.tmp',image);
 const clients=new Map(),pending=new Map();
 const state={name:new URL(url).hostname,paired:0,started:Date.now()};
 const file=join(directory,'status.json');
 function publish(){
  const updated=Date.now();
  for(const [address,time] of pending)if(updated-time>30000)pending.delete(address);
  try{
   writeFileSync(file+'.tmp',JSON.stringify({...state,updated:online()?updated:0,count:clients.size}),{mode:0o600});
   renameSync(file+'.tmp',file);
  }catch(error){console.warn('Pairing status unavailable:',error.code)}
 }
 publish();
 const timer=setInterval(publish,3000);
 timer.unref();
 return {
  network(ssid,hotspot=false){
   if(state.ssid===ssid && state.hotspot===hotspot)return;
   Object.assign(state,{ssid,hotspot});
   publish();
  },
  joined(address){pending.set(address,Date.now())},
  connected(address,client){
   clients.set(address,(clients.get(address)||0)+1);
   if(pending.delete(address))state.paired=Date.now();
   publish();
   client.once('close',()=>{
    const remaining=clients.get(address)-1;
    if(remaining)clients.set(address,remaining);
    else clients.delete(address);
    publish();
   });
  },
  stop(){clearInterval(timer)}
 };
}
