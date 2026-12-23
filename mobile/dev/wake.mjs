import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {setTimeout as delay} from 'node:timers/promises';
const run=(cmd,args)=>promisify(execFile)(cmd,args,{timeout:3500});

// Start at most one app even when two phones arrive together. Never accept shell
// commands, paths or window selectors from the browser.
export function desktopWake(probe){
  let pending;
  async function launch(){
    if(!await probe()){
      await run('systemctl',['--user','start','raytone-mobile-desktop.service']);
      const end=Date.now()+16000;
      while(!await probe()){
        if(Date.now()>end)throw Error('desktop timeout');
        await delay(500);
      }
    }
    const selector='class:^raytone-models$';
    if(process.env.HYPRLAND_INSTANCE_SIGNATURE){
      await run('hyprctl',['dispatch',`hl.dsp.focus({ window = "${selector}" })`])
        .catch(()=>run('hyprctl',['dispatch','focuswindow',selector]));
    }
  }
  return ()=>pending??=launch().finally(()=>{pending=null});
}
