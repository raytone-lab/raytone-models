import {resolvePlans} from './v3.mjs';

const bindings={chat:'minicpm5-2b',qwen4:'qwen4-35b-a3b',reason:'inkling2-mini',code:'qwen38-27b-coder',embedding:'embeddinggemma-2',tts:'qwen3-tts',image:'z-image-turbo',music:'yue2-3b',video:'pi-h3'};
const titles={chat:'轻量问答',qwen4:'通用问答',reason:'深度分析',code:'代码助手',embedding:'语义检索',tts:'中文朗读',image:'图像创作',music:'音乐创作',video:'视频生成'};
const sceneNames={all:'通用模式',daily:'日常工作',code:'编程助手',media:'图像与视频',kb:'知识库'};
export function mapBox(d,host){
 const routes={};
 const running=new Set(d.instances.filter(i=>i.ready).flatMap(i=>[i.repo,i.model,i.served_name]).filter(Boolean));
 const scenes=[];
 for(const r of d.recipes)for(const c of r.components)if(c.served_name && running.has(c.served_name))running.add(c.repo);
 for(const [id,key] of Object.entries(bindings)){
  const r=d.recipes.find(r=>(r.base_id || r.id)===key);if(!r)continue;
  const c=r.components[0];if(!c)continue;
  const slot=id==='embedding'?id:['chat','reason','code','qwen4'].includes(id)?'chat':'job';
  scenes.push({id,title:titles[id],model:c.served_name||c.repo,recipe:r.id,manualStart:true,slot,summary:r.title,ready:r.state==='ready',running:running.has(c.served_name)||!!r.running,testable:['chat','coder','vision','embedding'].includes(c.role),input:'text',label:'输入内容',release:[]});
 }
 const plansV3=resolvePlans(d.recipes,scenes);
 const native=Array.isArray(d.nativeScenes);
 if(native)for(const plan of plansV3){
   const group=d.nativeScenes.find(g=>g.id===plan.id);
   const parts=group?.parts || [];
   plan.native=true;
   plan.name=sceneNames[plan.id] || plan.name;
   plan.parts=parts;
   plan.profileId=group ? 'scene:'+plan.id : null;
   const reasons={
     'A valid GPU permit for this model is required.':'当前 GPU 许可未覆盖此模型或已过期',
     'The current GPU configuration allows only one model at a time.':'当前 GPU 配置一次只能运行一个 GPU 模型，此场景需要同时运行多个。',
     'Check the model and engine configuration.':'请检查模型和引擎配置',
   };
   plan.problem=group?.missing?.length ? '缺少配方或模型文件（'+group.missing.join('、')+'）'
     : reasons[group?.blocked] || group?.blocked || '';
   plan.available=!!parts.length && !plan.problem;
   plan.registered=!!group?.registered;
   plan.members=parts.map(([title,type,engine,gib])=>{
     const scene=scenes.find(s=>s.model===title);
     return {title,type,engine,gib,sceneId:scene?.id,testable:scene?.testable};
   });
   plan.peak=parts.reduce((sum,part)=>sum+part[3],0);
   plan.disk=null;
 }
 for(const scene of scenes){
  const recipe=d.recipes.find(r=>r.id===scene.recipe);
  scene.running=!!recipe.running || running.has(recipe.components[0].repo);
  scene.canStop=!!recipe.running;
 }
 const profiles=d.recipes.map(r=>({id:r.id,title:r.id==='raytone-studio'?'Raytone 文本与视频':r.title,running:!!r.running,disk_gib:r.disk_gib,conflicts:r.conflicts,summary:r.components.map(c=>c.served_name||c.repo).join(' · '),ready:r.state==='ready',peak_gib:r.memory_gib,scenes:scenes.filter(s=>s.recipe===r.id).map(s=>s.id),warm:[],release:[],stages:r.components.map(c=>({title:c.served_name||c.repo,models:c.repo})),policy:'按需加载'}));
 const models=d.models.map(m=>{
  const instance=d.instances.find(i=>i.ready && (i.repo===m.repo || i.model===m.repo || d.recipes.some(r=>r.components.some(c=>c.repo===m.repo && c.served_name && c.served_name===i.served_name))));
  const linked=d.recipes.filter(r=>r.components.some(c=>c.repo===m.repo));
  return {repo:m.repo,complete:m.complete,format:m.format,role:m.role,quant:m.quant,name:m.name||m.repo.split('/').pop(),
   revision:m.revision,engine:instance?.engine||m.engine,port:instance?.port,context_length:instance?.context_length??m.context_length??m.context,
   files:Array.isArray(m.files)?m.files.length:m.files,first_token_s:instance?.first_token_s,percent:m.percent,
   disk_gib:Number.isFinite(m.size)?m.size/2**30:null,status:instance||running.has(m.repo)?'running':m.status==='downloading'?'downloading':m.complete?'ready':'incomplete',
   plans:native?plansV3.filter(p=>p.parts.some(([name])=>linked.some(r=>r.components.some(c=>c.repo===m.repo && c.served_name===name)))).map(p=>p.id):undefined,
   profiles:profiles.filter(p=>linked.some(r=>r.id===p.id)).map(p=>p.id),scenes:scenes.filter(s=>linked.some(r=>r.id===s.recipe)).map(s=>s.id)};
 });
 const live=profiles.filter(p=>p.running);
 const current=native?plansV3.find(p=>p.registered && p.parts.length && p.parts.every(([name])=>d.instances.some(i=>i.ready && i.served_name===name))):live.find(p=>live.every(q=>q.stages.every(c=>p.stages.some(t=>t.title===c.title))));
 routes['/api/account']={claimed:true,user:{id:d.device,role:'owner'}};
 routes['/api/state']={recipeControls:true,plansV3,profile:(native?current?.profileId:current?.id)??null,modelInventory:models,modelUsage:d.modelUsage,memory:d.memory,scenes,profiles,recipes:[],active:{},external:d.instances.map(({id,role,ready})=>({id,role,ready})),busy:false};
 routes['/api/models']={models};
 routes['/api/network/status']={ssid:d.ssid,ip:d.address,networks:[],profiles:{}};
 routes['/api/invite']={url:`http://${host}/remote`};
 return routes;
}
