import { $, api } from './common.js';

let picture,
  previewUrl,
  generation = 0;
const maxBytes = 5 * 1024 ** 2;

function reset() {
  generation++;
  picture = null;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  $('ocr-preview').hidden = true;
  $('ocr-preview').removeAttribute('src');
  $('ocr-status').textContent = '';
}

export function clearPicture() {
  reset();
  $('ocr-file').value = '';
  $('remove-picture').hidden = true;
}

export function hasPicture() {
  return Boolean(picture);
}

export async function preparePicture() {
  const file = $('ocr-file').files[0];
  reset();
  $('remove-picture').hidden = !file;
  if (!file) return;
  if (!['image/png', 'image/jpeg'].includes(file.type)) {
    $('ocr-status').textContent = '请选择 JPEG 或 PNG 图片。';
    return;
  }
  const request = generation;
  const url = URL.createObjectURL(file);
  $('ocr-status').textContent = '正在处理图片…';
  try {
    const source = new Image();
    source.src = url;
    await source.decode();
    if (request !== generation) return;
    // Browsers apply EXIF orientation when drawing an image to Canvas.
    const scale = Math.min(
      1,
      2560 / Math.max(source.naturalWidth, source.naturalHeight),
    );
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(source.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(source.naturalHeight * scale));
    const ctx = canvas.getContext('2d', { alpha: false });
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
    const encode = (quality) =>
      new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', quality));
    let blob = await encode(0.9);
    if (blob?.size > maxBytes) blob = await encode(0.75);
    if (request !== generation) return;
    if (!blob || blob.size > maxBytes) {
      $('ocr-status').textContent = '图片处理后仍超过 5 MiB，请裁剪后重试。';
      return;
    }
    picture = blob;
    previewUrl = URL.createObjectURL(blob);
    $('ocr-preview').src = previewUrl;
    $('ocr-preview').hidden = false;
    $('ocr-status').textContent =
      canvas.width +
      ' × ' +
      canvas.height +
      ' · ' +
      Math.ceil(blob.size / 1024) +
      ' KiB';
  } catch {
    if (request === generation)
      $('ocr-status').textContent = '图片无法读取，请换一张再试。';
  } finally {
    URL.revokeObjectURL(url);
  }
}

export async function askPicture(prompt, release) {
  if (!picture) throw new Error('请先选择图片。');
  const submitted = picture;
  const image = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('无法读取这张图片。'));
    reader.readAsDataURL(submitted);
  });
  if (submitted !== picture) throw new Error('图片已更换，请重新提交。');
  await api('/api/vision', { prompt, release, image });
  if (submitted === picture) clearPicture();
}

export async function recognize() {
  if (!picture) throw new Error('请先选择图片。');
  const submitted = picture;
  const response = await api('/api/ocr', submitted);
  if (submitted === picture) clearPicture();
  return response;
}
