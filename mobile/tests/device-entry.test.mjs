import test from 'node:test';
import assert from 'node:assert/strict';
import {deviceHost,localPeers} from '../dev/device-entry.mjs';

test('one stable mDNS name, independent of the address and session',()=>{
  assert.equal(deviceHost('Raytone-test'),'raytone-test.local');
  assert.equal(deviceHost('raytone-test.local'),'raytone-test.local');
  assert.equal(deviceHost('raytone-other'),'raytone-other.local');
  for(const invalid of ['localhost','','-box','box/foo','name:4197','x'.repeat(33)])
    assert.equal(deviceHost(invalid),null);
});

test('only accept clients on the selected subnet, with loopback for the hotspot relay',()=>{
  const peers=(address,prefix)=>localPeers(address,[{address,cidr:address+'/'+prefix}]);
  const lan=peers('192.168.23.10',24);
  assert.ok(lan('192.168.23.11'));
  for(const other of ['192.168.4.10','10.0.0.2','127.0.0.1','203.0.113.1'])assert.ok(!lan(other));
  const hotspot=peers('192.168.50.1',24);
  assert.ok(hotspot('127.0.0.1'));
  assert.ok(hotspot('192.168.50.80'));
  assert.ok(!hotspot('192.168.23.11'));
  assert.throws(()=>localPeers('192.168.23.10',[]));
});
