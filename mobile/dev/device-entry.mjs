import {randomBytes} from 'node:crypto';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {hostname,homedir} from 'node:os';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const directory=join(process.env.XDG_STATE_HOME || join(homedir(),'.local/state'),'raytone-mobile');

export async function deviceEntry(port,{create=false,root=directory,name=hostname()}={}){
  const label=name.split('.')[0].toLowerCase();
  if(!/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label) || label==='localhost')return null;
  const file=join(root,`device-${port}.key`);
  if(create){
    await mkdir(root,{recursive:true,mode:0o700});
    try{await writeFile(file,randomBytes(24).toString('base64url'),{flag:'wx',mode:0o600})}
    catch(error){if(error.code!=='EEXIST')throw error}
  }
  let key;
  try{key=await readFile(file,'utf8')}
  catch(error){if(error.code==='ENOENT')return null;throw error}
  if(!/^[A-Za-z0-9_-]{32}$/.test(key))throw Error('Invalid device pairing file');
  return {host:`${label}.local:${port}`,path:`/join/${key}`};
}

export async function gatewayEntry(port,options={}){
  try{
    return await deviceEntry(port,{...options,create:port==='4197'});
  }catch(error){
    console.warn('Device pairing unavailable; using IP pairing',error.code ?? 'invalid configuration');
    return null;
  }
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){
  const port=process.argv[2] || '4197';
  if(!/^\d{1,5}$/.test(port) || Number(port)<1 || Number(port)>65535)throw Error('Invalid port');
  const entry=await deviceEntry(port,{create:true});
  if(!entry)throw Error('Set a unique mDNS hostname first');
  const qr=(await import('qrcode')).default;
  process.stdout.write(await qr.toBuffer(`http://${entry.host}${entry.path}`,{scale:14,margin:4}));
}
