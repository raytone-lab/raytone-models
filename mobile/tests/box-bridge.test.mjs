import test from 'node:test';
import assert from 'node:assert/strict';
import {PassThrough} from 'node:stream';
import {boxBridge,desktopSignature} from '../dev/box-bridge.mjs';
import {desktopWake} from '../dev/wake.mjs';

test('concurrent wake requests activate only the desktop accepting the probe',async()=>{
 const requests=[];
 const wake=desktopWake(async activate=>{
  requests.push(activate);
  return true;
 });
 await Promise.all([wake(),wake()]);
 assert.deepEqual(requests,[true]);
});

function fixture(context,direct){
 const workers=[];
 const address='192.168.1.2';
 function startWorker(){
  const stdin=new PassThrough(),stdout=new PassThrough();
  context.after(()=>{stdin.end();stdout.end()});
  workers.push({stdin,reply:result=>stdout.write(JSON.stringify({address,...result})+'\n')});
  return {stdin,stdout};
 }
 return {...boxBridge(address,startWorker,direct),workers};
}

test('local desktop commands complete in order while inventory is blocked',async context=>{
 const {call,dispatch,workers}=fixture(context,true);
 const inventory=call(null);
 const first=dispatch({desktop:{op:'page',page:'chat'}});
 const second=dispatch({desktop:{op:'state'}});
 assert.equal(workers[0].stdin.read().toString(),'null\n');
 assert.equal(workers.length,2);
 workers[1].reply({desktop:{seq:1}});
 workers[1].reply({desktop:{seq:2}});
 assert.equal((await first).desktop.seq,1);
 assert.equal((await second).desktop.seq,2);
 workers[0].reply({models:[]});
 assert.deepEqual((await inventory).models,[]);
});

test('remote bridge retains one channel and validates every response',async context=>{
 const {call,dispatch,workers}=fixture(context,false);
 assert.equal(workers.length,1);
 const inventory=call(null);
 const desktop=dispatch({desktop:{op:'state'}});
 workers[0].reply({error:'busy'});
 workers[0].reply({address:'192.168.1.3'});
 await assert.rejects(inventory,/busy/);
 await assert.rejects(desktop,/设备地址不符/);
});

test('only the chat read counter is ignored when detecting desktop changes',()=>{
 const state={desktopLinked:true,listMode:false,chat:{seq:1,draft:'',playback:null}};
 const before=desktopSignature(state);
 const next={...state,chat:{...state.chat,seq:2}};
 assert.equal(desktopSignature(next),before);
 assert.equal(next.chat.seq,2);
 for(const change of [{desktopLinked:false},{listMode:true},{sceneLoad:{progress:12}},
  {chat:{...next.chat,draft:'你好'}},{chat:{...next.chat,playback:{playing:true}}}]){
  assert.notEqual(desktopSignature({...next,...change}),before);
 }
});
