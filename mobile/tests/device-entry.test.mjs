import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,rm,stat,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {deviceEntry,gatewayEntry} from '../dev/device-entry.mjs';

test('4197 gateway initializes once per box and reuses the exported entry',async context=>{
  const root=await mkdtemp(join(tmpdir(),'raytone-gateway-'));
  context.after(()=>rm(root,{recursive:true,force:true}));
  const options={root,name:'Raytone-Test'};
  assert.equal(await gatewayEntry('4196',options),null);
  assert.equal(await gatewayEntry('4197',{root,name:'localhost'}),null);
  const first=await gatewayEntry('4197',options);
  assert.equal(first.host,'raytone-test.local:4197');
  assert.deepEqual(await gatewayEntry('4197',options),first);
  assert.deepEqual(await deviceEntry('4197',{...options,create:true}),first);
  const second=await gatewayEntry('4197',{root:join(root,'second'),name:'Raytone-Other'});
  assert.notEqual(second.path,first.path);
});

test('unusable device state leaves IP pairing available without replacing the key',async context=>{
  const root=await mkdtemp(join(tmpdir(),'raytone-gateway-'));
  context.after(()=>rm(root,{recursive:true,force:true}));
  const file=join(root,'device-4197.key');
  await writeFile(file,'invalid');
  assert.equal(await gatewayEntry('4197',{root,name:'raytone-test'}),null);
  assert.equal(await readFile(file,'utf8'),'invalid');
  assert.equal(await gatewayEntry('4197',{root:file,name:'raytone-test'}),null);
});

test('device pairing is opt-in, stable across exports and private to the user',async context=>{
  const root=await mkdtemp(join(tmpdir(),'raytone-device-'));
  context.after(()=>rm(root,{recursive:true,force:true}));
  const options={root,name:'Raytone-Test.local'};
  assert.equal(await deviceEntry('4197',options),null);
  const entry=await deviceEntry('4197',{...options,create:true});
  assert.equal(entry.host,'raytone-test.local:4197');
  assert.match(entry.path,/^\/join\/[a-zA-Z0-9_-]{32}$/);
  assert.deepEqual(await deviceEntry('4197',options),entry);
  assert.deepEqual(await deviceEntry('4197',{...options,create:true}),entry);
  assert.equal((await stat(join(root,'device-4197.key'))).mode & 0o777,0o600);
  assert.equal(await deviceEntry('4196',options),null);
  assert.equal(await deviceEntry('4197',{root,name:'localhost'}),null);
});
