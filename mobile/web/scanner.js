import { $ } from './common.js';
import { owner } from './account.js';

const dialog = $('scanner');
const camera = $('camera');
const status = $('scan-status');
const link = $('scan-link');
const canvas = document.createElement('canvas');
const context = canvas.getContext('2d', {willReadFrequently:true});
let timer, generation = 0;

function stop() {
  generation++;
  clearTimeout(timer);
  camera.srcObject?.getTracks().forEach(track => track.stop());
  camera.srcObject = null;
  camera.hidden = true;
  $('take-qr').hidden = false;
  link.hidden = true;
  link.removeAttribute('href');
}

function decode(source, width, height) {
  const scale = Math.min(1, 960 / Math.max(width,height));
  canvas.width = width * scale;
  canvas.height = height * scale;
  context.drawImage(source,0,0,canvas.width,canvas.height);
  const pixels = context.getImageData(0,0,canvas.width,canvas.height);
  const code = window.jsQR(pixels.data, pixels.width, pixels.height);
  if (!code) return false;
  try {
    const url = new URL(code.data);
    const deviceEntry = /^\/join\/[A-Za-z0-9_-]{32}$/.test(url.pathname) && !url.search && !url.hash;
    if (!['http:','https:'].includes(url.protocol) || url.username || url.password || !(deviceEntry || /^\/(remote\/?)?$/.test(url.pathname))) throw new Error();
    stop();
    status.textContent = `设备地址 ${url.host}`;
    link.href = url.href;
    link.hidden = false;
  } catch {
    status.textContent = '请扫描 Raytone 设备入口二维码';
  }
  return true;
}

function readFrame() {
  if (!dialog.open || !camera.srcObject) return;
  if (camera.readyState >= 2) decode(camera,camera.videoWidth,camera.videoHeight);
  if (camera.srcObject) timer = setTimeout(readFrame,250);
}

async function openScanner() {
  stop();
  dialog.showModal();
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    status.textContent = '拍下盒子上的二维码，或从相册选择图片。';
    if (navigator.maxTouchPoints && 'capture' in $('qr-capture')) $('qr-capture').click();
    return;
  }
  const current = generation;
  status.textContent = '对准同一局域网内盒子的二维码';
  try {
    await import('./jsQR.js');
    if (generation !== current) return;
    const stream = await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'}});
    if (generation !== current) return stream.getTracks().forEach(track => track.stop());
    camera.srcObject = stream;
    camera.hidden = false;
    $('take-qr').hidden = true;
    await camera.play();
    if (generation === current) readFrame();
  } catch {
    if (generation !== current) return;
    stop();
    status.textContent = '实时取景不可用，请拍摄二维码或从相册选择。';
  }
}

$('take-qr').onclick = () => $('qr-capture').click();
$('qr-capture').onchange = $('qr-photo').onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = '';
  stop();
  const current = generation;
  status.textContent = '正在识别二维码…';
  try {
    await import('./jsQR.js');
    const image = new Image();
    const url = URL.createObjectURL(file);
    try {
      image.src = url;
      await image.decode();
      if (current === generation && !decode(image,image.naturalWidth,image.naturalHeight)) status.textContent = '未识别二维码，请靠近后重拍';
    } finally { URL.revokeObjectURL(url); }
  } catch { if (current === generation) status.textContent = '无法读取图片，请重新选择'; }
};
$('choose-qr').onclick = () => $('qr-photo').click();
$('pair-scan').onclick = $('scan-device').onclick = openScanner;
$('scan-close').onclick = () => dialog.close();
dialog.onclose = stop;
dialog.onclick = event => {
  const bounds = dialog.getBoundingClientRect();
  if (event.target===dialog && (event.clientX<bounds.left || event.clientX>bounds.right || event.clientY<bounds.top || event.clientY>bounds.bottom)) dialog.close();
};
window.addEventListener('pagehide',stop);

const guide = $('connection-guide');
const offline = location.hostname==='127.0.0.1' && location.port==='4180';
const guides = {
  start: ['连接指南', [
    ['连接同一网络','手机和盒子连同一台路由器，盒子可用网线。'],
    ['设置盒子 Wi-Fi','选择 Wi-Fi 并确认连接，随后自动同步模型和配方。']
  ], '首次用网线连接？'],
  wired: ['用网线首次连接', [
    ['把盒子接到路由器','用网线连接盒子和路由器的 LAN 口，手机连上该路由器的 Wi-Fi。'],
    ['设置盒子 Wi-Fi','选择无线网络，连接成功并确认保留后再拔网线。']
  ], '返回连接指南'],
  lost: ['连接已中断', [
    ['检查网络','确认盒子已开机，手机和盒子仍连着同一台路由器。'],
    ['重新连接','如果盒子的地址变了，请在路由器的设备列表中查看新地址，再用浏览器打开。']
  ], '查看连接指南']
};
export function showGuide(mode='start', onSetup) {
  guide.dataset.mode=mode;
  guide.classList.toggle('setup-guide',Boolean(onSetup));
  $('guide-close').hidden=Boolean(onSetup);
  guide.oncancel=onSetup ? event=>event.preventDefault() : null;
  const [title,steps,alternate]=guides[mode];
  $('guide-title').textContent=title;
  $('guide-steps').replaceChildren(...steps.map(([heading,description])=>{
    const row=document.createElement('li');
    const label=document.createElement('b');
    label.textContent=heading;
    const copy=document.createElement('p');
    copy.textContent=description;
    row.append(label,copy);
    return row;
  }));
  const retry=mode==='lost' || !$('retry-enter').hidden;
  const canSetup=!retry && owner() && (Boolean(onSetup) || !$('controls').hidden);
  if (!canSetup && !retry && mode==='wired') {
    $('guide-steps').lastElementChild.querySelector('p').textContent='请让设备管理员在「设备」中设置盒子 Wi-Fi。';
  }
  $('guide-next').textContent=retry?'重新连接':canSetup?'设置盒子 Wi-Fi':'完成';
  $('guide-next').onclick=()=>{
    if (retry && !offline) return location.reload();
    guide.close();
    if (onSetup) onSetup(mode);
    else if (canSetup) {
      const url=new URL(location.href);
      url.searchParams.set('guide',mode);
      url.hash='wifi-setup';
      location.assign(url);
    }
  };
  $('guide-alternative').textContent=alternate;
  $('guide-alternative').onclick=()=>showGuide(mode==='start'?'wired':'start',onSetup);
  if(!guide.open)guide.showModal();
  guide.scrollTop=0;
}
$('guide-open').onclick=()=>{location.hash='connect/hotspot'};
$('network-help').onclick=()=>showGuide('lost');
$('guide-close').onclick=()=>guide.close();
window.addEventListener('spark-disconnected',()=>{
  if(!offline && !document.querySelector('dialog[open]'))showGuide('lost');
});
window.addEventListener('spark-online',()=>{
  if(!offline && guide.dataset.mode==='lost')guide.close();
});
