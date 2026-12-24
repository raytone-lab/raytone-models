import test from 'node:test';
import assert from 'node:assert/strict';
import {watch} from '../web/common.js';

test('resuming a stale phone connection replaces it once and detaches the old socket',context=>{
 const sockets=[],events=[];
 let now=0;
 context.mock.method(Date,'now',()=>now);
 const browser={
  location:{protocol:'http:',host:'localhost'},
  window:new EventTarget(),document:new EventTarget(),
  WebSocket:class {
   constructor(){sockets.push(this)}
   close(){this.closed=true}
  }
 };
 for(const [name,value] of Object.entries(browser)){
  const previous=Object.getOwnPropertyDescriptor(globalThis,name);
  Object.defineProperty(globalThis,name,{value,configurable:true});
  context.after(()=>{
   if(previous)Object.defineProperty(globalThis,name,previous);
   else delete globalThis[name];
  });
 }
 const stop=watch(()=>{},online=>events.push(online),12000);
 try{
  sockets[0].onopen();
  now=5000;
  document.dispatchEvent(new Event('visibilitychange'));
  assert.equal(sockets.length,1);
  now=8000;
  window.dispatchEvent(new Event('pageshow'));
  document.dispatchEvent(new Event('visibilitychange'));
  assert.equal(sockets.length,2);
  assert.equal(sockets[0].closed,true);
  assert.equal(sockets[0].onmessage,null);
  sockets[1].onopen();
  assert.deepEqual(events,[true,false,true]);
 }finally{stop()}
 window.dispatchEvent(new Event('online'));
 assert.equal(sockets.length,2);
});
