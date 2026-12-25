import {hostname} from 'node:os';
import {BlockList} from 'node:net';
import {pathToFileURL} from 'node:url';

export function deviceHost(name=hostname()){
  const label=name.toLowerCase().replace(/\.local\.?$/,'');
  if(label==='localhost' || !/^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$/.test(label))return null;
  return label+'.local';
}

// Only the directly connected network may control the box. Never trust proxy headers.
export function localPeers(lan, interfaces){
  const link=interfaces.find(i=>i.address===lan);
  if(!link?.cidr)throw Error('Missing LAN prefix for the mobile gateway');
  const peers=new BlockList();
  peers.addSubnet(lan,Number(link.cidr.split('/')[1]));
  // Older hotspot images relay port 80 through a local socket.
  if(lan==='192.168.50.1')peers.addAddress('127.0.0.1');
  return address=>peers.check(address);
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){
  const host=deviceHost();
  if(!host)throw Error('Set a unique mDNS hostname first');
  const qr=(await import('qrcode')).default;
  process.stdout.write(await qr.toBuffer('http://'+host,{scale:14,margin:4}));
}
