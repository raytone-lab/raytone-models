import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer,request} from 'node:http';
import {mkdtemp,mkdir,writeFile,rm} from 'node:fs/promises';
import {tmpdir,networkInterfaces} from 'node:os';

const runtime=await mkdtemp(tmpdir()+'/handoff-');
process.env.XDG_RUNTIME_DIR=runtime;
process.env.RAYTONE_INTERFACE=Object.keys(networkInterfaces()).find(k=>networkInterfaces()[k].some(i=>i.address==='127.0.0.1'));
const {handoff,validNetwork}=await import('../dev/handoff.mjs');

test('reject downgrade and unknown networks outside hotspot mode',()=>{
  const networks=[{ssid:'test',security:'WPA2'}];
  const open={ssid:'test',security:'open',password:''};
  assert.equal(validNetwork(open,networks,true),false);
  assert.equal(validNetwork(open,[]),false);
  assert.equal(validNetwork(open,[],true),true);
  assert.equal(validNetwork({...open,password:'test-only',security:'wpa-psk'},networks),true);
});

test('only the original page can retrieve proof and redeem a return once',async t=>{
  const server=createServer();
  t.after(async()=>{server.close();await rm(runtime,{recursive:true,force:true})});
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const {port}=server.address();
  const url=`http://127.0.0.1:${port}/wifi/`;
  server.on('request',handoff('127.0.0.1',port,'test=ok'));
  const origin='http://192.168.1.2:4197';
  await mkdir(runtime+'/raytone-wifi');
  await writeFile(runtime+'/raytone-wifi/state',JSON.stringify({device:process.env.RAYTONE_INTERFACE,until:Date.now()/1000+120,phase:'restored',proof:'match',ticket:'once',origin}));
  assert.equal((await fetch(url+'lookup')).status,409);
  const lookup=await fetch(url+'lookup',{headers:{origin}});
  assert.deepEqual(await lookup.json(),{proof:'match',ip:'127.0.0.1',phase:'restored'});
  const redeem=ticket=>fetch(url+'return',{method:'POST',headers:{origin},body:`ticket=${ticket}`,redirect:'manual'});
  assert.equal((await redeem('wrong')).status,409);
  const ok=await redeem('once');
  assert.equal(ok.status,303);
  assert.equal(ok.headers.get('location'),'/remote#wifi-restored');
  assert.equal((await redeem('once')).status,409);
  await writeFile(runtime+'/raytone-wifi/state',JSON.stringify({device:process.env.RAYTONE_INTERFACE,until:Date.now()/1000+120,phase:'ready',proof:'match',ticket:'joined',origin}));
  const joined=await redeem('joined');
  assert.equal(joined.status,303);
  assert.equal(joined.headers.get('location'),'/remote#wifi-joined');
  assert.equal((await redeem('joined')).status,409);
  const portal='http://box.local';
  await writeFile(runtime+'/raytone-wifi/state',JSON.stringify({device:process.env.RAYTONE_INTERFACE,until:Date.now()/1000+120,phase:'restored',proof:'match',ticket:'retry',origin:portal}));
  function relay(method,path,host){
    return new Promise((resolve,reject)=>{
      const req=request(url+path,{method,headers:{host,origin:portal}},res=>{res.resume();resolve(res)});
      req.on('error',reject);
      req.end(method==='POST'?'ticket=retry':undefined);
    });
  }
  assert.equal((await relay('GET','lookup','other.local')).statusCode,409);
  assert.equal((await relay('GET','lookup','box.local')).statusCode,200);
  const back=await relay('POST','return','box.local');
  assert.equal(back.statusCode,303);
  assert.equal(back.headers['set-cookie'],undefined);
  assert.equal(back.headers.location,'/remote#wifi-restored');

  // Production port 80 is implicit for both the temporary alias and the new address.
  server.removeAllListeners('request');
  server.on('request',handoff('127.0.0.1','',null));
  await writeFile(runtime+'/raytone-wifi/state',JSON.stringify({
    device:process.env.RAYTONE_INTERFACE,until:Date.now()/1000+120,phase:'ready',
    alias:'temporary.local',proof:'match',ticket:'retry',origin:portal
  }));
  assert.equal((await relay('GET','lookup','temporary.local')).statusCode,200);
  const returned=await relay('POST','return','127.0.0.1');
  assert.equal(returned.statusCode,303);
  assert.equal(returned.headers['set-cookie'],undefined);
  assert.equal(returned.headers.location,'/remote#wifi-joined');
});
