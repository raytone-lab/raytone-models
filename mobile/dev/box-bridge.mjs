import {createInterface} from 'node:readline';

function channel(worker,box){
 const lines=createInterface({input:worker.stdout})[Symbol.asyncIterator]();
 return async command=>{
  worker.stdin.write(JSON.stringify(command)+'\n');
  const line=await lines.next();
  if(line.done)throw Error('设备连接已断开');
  const result=JSON.parse(line.value);
  if(result.error)throw Error(result.error);
  if(result.address!==box)throw Error('设备地址不符');
  return result;
 };
}

export function boxBridge(box,startWorker,direct){
 const call=channel(startWorker(),box);
 const dispatch=direct?channel(startWorker(),box):call;
 return {call,dispatch};
}

export function desktopSignature(state){
 const chat=state.chat;
 return JSON.stringify({...state,chat:chat && {...chat,seq:undefined}});
}
