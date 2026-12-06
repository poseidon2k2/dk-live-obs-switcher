// Chạy trong tab Trình quản lý LIVE: dò sản phẩm đang ghim, gửi cho background.js -> tool.
(() => {
  if (window.top !== window) return;
  if (typeof window.__dkStop === 'function') { try { window.__dkStop(); } catch (e) { /* bản cũ */ } }

  const CFG = {
    mode: 'unpin_button',
    unpinTexts: ['Bỏ ghim', 'Unpin'],
    skipLines: ['Lựa chọn yêu thích', 'Còn:', 'Lượt nhấp', 'Thêm vào', 'Số món', 'Bỏ ghim', 'Đã ghim'],
    selectors: [],
    intervalMs: 1000,   // tự quét 1 lần/giây (tab nền: background.js nhắc thêm, xem dưới)
    minGapMs: 500,
    statusMs: 3000,     // nhịp tim gửi tool
    stableMs: 0,        // báo ngay khi đổi, tool tự chờ ổn định bằng đồng hồ của nó
    emptyStableMs: 0,
    heartbeat: true,
  };
  function applyCfg(c) {
    if (!c) return;
    for (const k of ['mode', 'unpinTexts', 'skipLines', 'selectors']) if (c[k]) CFG[k] = c[k];
  }

  let dead = false, w = null;
  function stop() { dead = true; if (w) w.stop(); }
  function send(msg) {
    if (dead) return;
    try {
      chrome.runtime.sendMessage(msg, r => {
        void chrome.runtime.lastError;   // tool chưa mở: bỏ qua
        if (r && r.config) applyCfg(r.config);
      });
    } catch (e) {
      stop();   // tiện ích vừa được nạp lại -> bản này ngừng, bản mới tự chạy
    }
  }

  w = dkStartWatcher(CFG, {
    ready: () => !dead,
    pin: t => send({ type: 'pin', text: t }),
    status: (s, cur) => send({ type: 'status', status: s, text: cur }),
  });
  window.__dkStop = stop;

  chrome.runtime.onMessage.addListener((m, _s, resp) => {
    if (m && m.type === 'tick' && !dead) { w.tick(); return; }
    if (m && m.type === 'diag' && !dead) {
      resp({ debug: w.debug(), html: document.documentElement.outerHTML.slice(0, 8000000), url: location.href });
    }
  });

  try { chrome.runtime.sendMessage({ type: 'config' }, r => { void chrome.runtime.lastError; if (r) applyCfg(r.config); }); }
  catch (e) { stop(); }
})();
