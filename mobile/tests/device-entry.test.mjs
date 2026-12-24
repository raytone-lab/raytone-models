import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm,stat} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {deviceEntry} from '../dev/device-entry.mjs';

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
