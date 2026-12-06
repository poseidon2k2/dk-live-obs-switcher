// Nhận tín hiệu từ tab Trình quản lý LIVE và chuyển cho tool DK Live OBS (http://127.0.0.1).
const DK_PORT = __PORT__;
const BASE = `http://127.0.0.1:${DK_PORT}`;
const MY_VER = chrome.runtime.getManifest().version;
const TAB_URL = 'https://shop.tiktok.com/streamer/live/*';

async function call(path, body) {
  const opt = { headers: { 'X-DK': '1' } };
  if (body !== undefined) {
    opt.method = 'POST';
    opt.headers['Content-Type'] = 'application/json';
    opt.body = JSON.stringify(body);
  }
  const r = await fetch(BASE + path, opt);
  return r.json();
}

function badge(text, color) {
  chrome.action.setBadgeText({ text });
  if (color) chrome.action.setBadgeBackgroundColor({ color });
}

// Tool đã cập nhật thư mục tiện ích sang bản mới -> tự nạp lại (chống lặp: tối đa 1 lần / 10 phút / phiên bản)
async function maybeReload(target) {
  if (!target || target === MY_VER) return false;
  const { lastReload } = await chrome.storage.local.get('lastReload');
  if (lastReload && lastReload.to === target && Date.now() - lastReload.at < 10 * 60 * 1000) {
    badge('!', '#d0342c');   // đã thử nạp lại mà vẫn bản cũ: có thể tiện ích được cài từ thư mục khác
    return false;
  }
  await chrome.storage.local.set({ lastReload: { to: target, at: Date.now() } });
  chrome.runtime.reload();
  return true;
}

async function handleReply(resp, tabId) {
  if (!resp) return;
  if (await maybeReload(resp.ext_version)) return;
  badge('ON', '#1a9c3c');
  if (resp.want_diag && tabId != null) {
    let d;
    try { d = await chrome.tabs.sendMessage(tabId, { type: 'diag' }); }
    catch (e) { d = { error: String(e) }; }
    try { await call('/diag', Object.assign({ ext: MY_VER, tab: tabId }, d)); } catch (e) { /* tool tắt */ }
  }
}

// Tab chạy nền bị Chrome làm chậm bộ đếm giờ (có khi 1 lần/phút) -> background nhắc tab quét mỗi giây.
// Tin nhắn từ tiện ích không bị làm chậm, và việc quét giờ rất nhẹ nên không ảnh hưởng máy.
const liveTabs = new Map();   // tabId -> lần cuối nhận tín hiệu
setInterval(() => {
  const now = Date.now();
  for (const [tabId, at] of liveTabs) {
    if (now - at > 5 * 60 * 1000) { liveTabs.delete(tabId); continue; }
    chrome.tabs.sendMessage(tabId, { type: 'tick' }).catch(() => liveTabs.delete(tabId));
  }
}, 1000);

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  const tabId = sender.tab ? sender.tab.id : null;
  if (tabId != null) liveTabs.set(tabId, Date.now());
  if (msg.type === 'config') {
    call('/ping').then(r => sendResponse(r)).catch(() => sendResponse(null));
    return true;
  }
  if (msg.type === 'pin' || msg.type === 'status') {
    const body = Object.assign({}, msg, { tab: tabId, url: sender.tab ? sender.tab.url : '', ext: MY_VER });
    call('/event', body)
      .then(r => { sendResponse({ ok: true, config: r.config }); handleReply(r, tabId); })
      .catch(() => { badge('OFF', '#888888'); sendResponse({ ok: false }); });
    return true;
  }
  return false;
});

// Cài mới / nạp lại: gắn bộ dò vào các tab Trình quản lý LIVE đang mở sẵn (không cần tải lại trang)
async function injectExisting() {
  const tabs = await chrome.tabs.query({ url: TAB_URL });
  for (const t of tabs) {
    try { await chrome.scripting.executeScript({ target: { tabId: t.id }, files: ['watcher.js', 'content.js'] }); }
    catch (e) { /* tab đang tải */ }
  }
}
chrome.runtime.onInstalled.addListener(injectExisting);
chrome.runtime.onStartup.addListener(() => badge('', null));
