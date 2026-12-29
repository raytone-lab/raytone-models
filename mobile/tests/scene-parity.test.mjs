import test from 'node:test';
import assert from 'node:assert/strict';
import {mapBox} from '../dev/map-box.mjs';

test('mobile preserves signed IDs and distinguishes blocked from missing scenes',()=>{
 const id='device-qwen4-35b-a3b';
 const recipe={id,base_id:'qwen4-35b-a3b',state:'ready',components:[{role:'chat',served_name:'Qwen4'}]};
 const group={id:'daily',parts:[['Qwen4','chat','llamacpp',56]],missing:[]};
 const load=fields=>mapBox({models:[],instances:[],recipes:[recipe],nativeScenes:[{...group,...fields}]},'localhost')['/api/state'];
 const ready=load({});
 assert.equal(ready.scenes.find(s=>s.id==='qwen4').recipe,id);
 const daily=state=>state.plansV3.find(p=>p.id==='daily');
 assert.equal(daily(ready).available,true);
 const blocked=daily(load({blocked:'A valid GPU permit for this model is required.'}));
 assert.equal(blocked.available,false);
 assert.match(blocked.problem,/GPU/);
 assert.match(daily(load({missing:[id]})).problem,/device-qwen4/);
});
