import test from 'node:test';
import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';
import {mkdtemp,readFile,rm,stat} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {pairingPanel,panelEntry} from '../dev/pairing-panel.mjs';

test('hotspot and LAN share one port-specific device entry, never a bare portal',async()=>{
 const fixed={host:'box.local:4197',path:'/join/example'};
 const portal={host:'box.local',path:'/'};
 const lookup=async port=>port==='4197'?fixed:null;
 const lan=await panelEntry('4197',fixed,'unused');
 assert.equal(lan,'http://box.local:4197/join/example');
 assert.equal(await panelEntry('4197',portal,'unused',lookup),lan);
 await assert.rejects(panelEntry('4197',{...portal,host:'other.local'},'unused',lookup));
 await assert.rejects(panelEntry('4196',portal,'unused',lookup));
 assert.equal(await panelEntry('4197',null,'legacy'),'legacy');
});

test('pair only after a live connection, deduplicate tabs and keep QR data private',async context=>{
 const root=await mkdtemp(join(tmpdir(),'raytone-panel-'));
 context.after(()=>rm(root,{recursive:true,force:true}));
 const device={host:'test.local:4197',path:'/join/example'};
 const panel=await pairingPanel(root,'4197',device,'http://192.168.1.2:4197/join/example',{toBuffer:url=>Buffer.from(url)});
 context.after(()=>panel.stop());
 const directory=join(root,'raytone-pairing-4197');
 const status=async()=>JSON.parse(await readFile(join(directory,'status.json'),'utf8'));
 assert.equal((await stat(join(directory,'code.png'))).mode & 0o777,0o600);
 assert.equal(await readFile(join(directory,'code.png'),'utf8'),'http://test.local:4197/join/example');
 assert.equal((await status()).name,'test.local');
 assert.doesNotMatch(JSON.stringify(await status()),/example/);
 const first=new EventEmitter(),second=new EventEmitter(),other=new EventEmitter();
 panel.joined('phone');
 panel.connected('other',other);
 assert.equal((await status()).paired,0);
 panel.connected('phone',first);
 assert.ok((await status()).paired>0);
 panel.connected('phone',second);
 assert.equal((await status()).count,2);
 first.emit('close');
 assert.equal((await status()).count,2);
 second.emit('close');
 other.emit('close');
 assert.equal((await status()).count,0);
});
