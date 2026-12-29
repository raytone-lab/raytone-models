// N1X recipe-planner-v3: estimates in GiB, never a substitute for firmware limits.
const models = {
  q38:['Qwen3.8-27B','文本',48.2,['qwen38-27b-nvfp4'],'q38'],
  img_z:['Z-Image-Turbo','生图',46.2,['z-image-turbo'],'image'],
  asr_sv:['SenseVoice-Small','语音识别',3,['sensevoice-small'],'asr'],
  tts_kok:['Kokoro-82M','语音合成',2.5,['kokoro-82m'],'kokoro'],
  q4ple:['Qwen4-35B-A3B · PLE-SSD','文本',85.2,['qwen4-35b-a3b-ple-ssd'],'ple'],
  nemo:['NemoChonk-Nano-95B-A7B','编程',88.7,['nemochonk-nano-95b-a7b'],'nemo'],
  muse:['Muse-Glimmer 1.5-30B','文本',50,['muse-glimmer-1.5-30b','muse-glimmer-1.5-30b-nvfp4'],'muse'],
  mus_acem:['ACE-Step 1.5','音乐',9.9,['ace-step1.5','ace-step-1.5','acestep-1.5'],'ace'],
  vid_h3:['MiniMax-H3','视频',114.22,['pi-h3','minimax-h3'],'video'],
  emb_gemma:['EmbeddingGemma-2','嵌入',3.1,['embeddinggemma-2'],'embedding'],
  rr:['BGE-Reranker-v2-M3','重排',2.2,['bge-reranker-v2-m3'],'rerank'],
  ocr_pp:['PP-OCRv6','OCR',5.4,['pp-ocrv6'],'ocr'],
};
const engines={q38:'TensorFold',img_z:'ComfyUI',asr_sv:'FunASR',tts_kok:'native',q4ple:'sglang',nemo:'—',muse:'—',mus_acem:'—',vid_h3:'ComfyUI',emb_gemma:'transformers',rr:'vLLM',ocr_pp:'ONNX'};
// Supplied planning totals include shared engines. Never sum rows for the unique footprint.
export const uniqueBudget = {count:12, memory:389.80, disk:472.21};
const plans = [
  ['all','全能','chip',['q38','img_z','asr_sv','tts_kok','ocr_pp','emb_gemma','rr','mus_acem'],99,115.31],
  ['daily','日常工作','dialogue',['q4ple'],88.9,99.30],
  ['code','编程助手','terminal',['nemo'],88.7,137.40],
  ['media','图像与视频','wave',['img_z','vid_h3'],89,87.50],
  ['kb','知识库','storage',['muse','emb_gemma','rr','ocr_pp'],60.7,83.23],
];
export function resolvePlans(recipes, scenes){
  return plans.map(([id,name,symbol,keys,peak,disk])=>{
    const members=keys.map(key=>{
      const [title,type,base,aliases,sceneId]=models[key];
      const gib=id==='media'?({img_z:24,vid_h3:65}[key]??base):base;
      const recipe=recipes.find(r=>aliases.includes(r.id) && r.components.length===1);
      if(!recipe)return {key,title,type,gib,engine:engines[key]};
      const c=recipe.components[0];
      const testable=['chat','vision','coder','embedding'].includes(c.role);
      let scene=scenes.find(s=>s.recipe===recipe.id);
      if(!scene){
        scene={id:sceneId,title:type,model:c.served_name||c.repo,recipe:recipe.id,testable,manualStart:true,
          slot:c.role==='embedding'?'embedding':testable?'chat':'job',summary:recipe.title,
          ready:recipe.state==='ready',running:!!recipe.running,input:'text',label:'输入内容',release:[]};
        scenes.push(scene);
      }
      return {key,title,type,gib,engine:c.engine||recipe.engine||engines[key],sceneId:scene.id,testable,repo:c.repo,disk:recipe.disk_gib,
        conflict:recipe.conflicts?.length?recipe.conflicts.join('、'):'',description:recipe.description};
    });
    const repos=members.map(m=>m.repo).sort();
    const matches=repos.every(Boolean)?recipes.filter(r=>r.components.length===repos.length &&
      r.components.map(c=>c.repo).sort().every((repo,i)=>repo===repos[i])):[];
    const profileId=matches.length===1?matches[0].id:undefined;
    return {id,name,symbol,members,peak,disk,profileId};
  });
}

// Preview has no hardware recipe registry. Match explicit model identities only.
export function standardPlans(scenes){
  const normalize=value=>String(value).toLowerCase().replace(/[^a-z0-9]/g,'');
  return resolvePlans([],[]).map(plan=>({...plan,members:plan.members.map(m=>{
    const aliases=[m.title,...models[m.key][3]].map(normalize);
    const match=scenes.find(s=>aliases.includes(normalize(s.model)) && !s.pipeline &&
      (m.key!=='q38'||s.id!=='code'));
    return match?{...m,sceneId:match.id,testable:true}:m;
  })}));
}
