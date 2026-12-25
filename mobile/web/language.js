import { english } from './english.js';

const preference = 'raytone-h5-language';
const button = document.getElementById('language');
const attributes = ['aria-label', 'title', 'placeholder', 'alt'];
const originals = new WeakMap();
const exclude = '[translate="no"],script,style,pre,code,[contenteditable],#result,#result-prompt,#edit-preview dd,#transcript,#choose-model,.model-head h3,.parts-row b,#wifi-list b,#saved-net b,.bt-row b,#wifi-transfer strong,#sheet-body p';

function localize(node, attribute) {
  const value = attribute ? node.getAttribute(attribute) : node.data;
  if (!value) return;
  const previous = originals.get(node)?.get(attribute);
  const source = previous?.output === value ? previous.source : value;
  const output = document.documentElement.lang === 'en' ? english(source) : source;
  if (output === value) return;
  if (!originals.has(node)) originals.set(node, new Map());
  originals.get(node).set(attribute, {source, output});
  if (attribute) node.setAttribute(attribute, output);
  else node.data = output;
}

function render(node) {
  if (node.nodeType === Node.TEXT_NODE) {
    if (!node.parentElement?.matches('textarea,input')) localize(node);
    return;
  }
  if (node.nodeType !== Node.ELEMENT_NODE || node.matches(exclude)) return;
  for (const attribute of attributes) if (node.hasAttribute(attribute)) localize(node, attribute);
  for (const child of node.childNodes) render(child);
}

const observer = new MutationObserver(records => {
  for (const record of records) {
    if (!record.target.isConnected) continue;
    const element = record.target.parentElement;
    if ((record.target.nodeType === Node.TEXT_NODE ? element : record.target)?.closest(exclude)) continue;
    if (record.type === 'attributes') localize(record.target, record.attributeName);
    else if (record.type === 'characterData') render(record.target);
    else for (const child of record.addedNodes) render(child);
  }
});

function apply(language) {
  observer.disconnect();
  const isEnglish = language === 'en';
  document.documentElement.lang = isEnglish ? 'en' : 'zh-CN';
  button.lang = isEnglish ? 'zh-CN' : 'en';
  button.textContent = isEnglish ? '中' : 'EN';
  button.setAttribute('aria-label', isEnglish ? '切换到简体中文' : 'Switch to English');
  render(document.documentElement);
  if (isEnglish) observer.observe(document.documentElement, {
    subtree:true, childList:true, characterData:true, attributeFilter:attributes
  });
}

button.addEventListener('click', () => {
  apply(button.lang);
  try { localStorage.setItem(preference, document.documentElement.lang); } catch {}
});
try { if (localStorage.getItem(preference) === 'en') apply('en'); } catch {}
