// Dò sản phẩm đang ghim trên "Trình quản lý LIVE" của TikTok Shop.
// Dùng chung cho: (1) cửa sổ Chrome riêng của tool (Playwright) và (2) tiện ích Chrome.
//
// dkStartWatcher(CFG, api)
//   api.ready()             -> false thì bỏ qua lượt này (chưa sẵn sàng gửi)
//   api.pin(text)           -> báo tên sản phẩm đang ghim ('' = không ghim)
//   api.status(s, current)  -> báo trạng thái dò tìm (để ghi log / chẩn đoán)
// Trả về { stop(), debug() }
function dkStartWatcher(CFG, api) {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const priceRe = /\d[\d.,]*\s*(đ|₫)/;

  // Sản phẩm đang ghim là thẻ duy nhất có nút "Bỏ ghim". Tìm nút đó, đi ngược lên
  // thẻ sản phẩm chứa nó (có ảnh + giá), rồi lấy dòng tên sản phẩm (dòng chữ dài nhất).
  function ownText(el) {
    return clean(Array.from(el.childNodes).filter(n => n.nodeType === 3).map(n => n.textContent).join(' '));
  }
  function findCard(btn) {
    let el = btn.parentElement;
    for (let i = 0; el && i < 12; i++, el = el.parentElement) {
      const t = el.innerText || '';
      if (el.querySelector('img') && priceRe.test(t)) return el;
    }
    return null;
  }
  function titleOf(card) {
    const skip = (CFG.skipLines || []).map(s => s.toLowerCase());
    let best = '';
    for (const raw of (card.innerText || '').split('\n')) {
      const line = clean(raw);
      if (line.length < 6) continue;
      if (priceRe.test(line) && line.replace(priceRe, '').trim().length < 4) continue;
      const low = line.toLowerCase();
      if (skip.some(s => low.includes(s))) continue;
      if (line.length > best.length) best = line;
    }
    return best;
  }
  function unpinButtons() {
    const texts = (CFG.unpinTexts || []).map(s => s.toLowerCase());
    const out = [];
    for (const el of document.querySelectorAll('button, [role="button"], span, div, a')) {
      const t = ownText(el).toLowerCase();
      if (t && texts.includes(t)) out.push(el);
    }
    return out;
  }
  function readByUnpinButton() {
    for (const el of unpinButtons()) {
      const card = findCard(el);
      if (card) {
        const title = titleOf(card);
        if (title) return title;
      }
    }
    return '';
  }
  function readBySelectors() {
    for (const sel of CFG.selectors || []) {
      let els;
      try { els = document.querySelectorAll(sel); } catch (e) { continue; }
      for (const el of els) {
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;
        const t = clean(el.innerText);
        if (t) return t.slice(0, 300);
      }
    }
    return '';
  }
  function readPinned() {
    if (!document.body) return '';
    return CFG.mode === 'selectors' ? readBySelectors() : readByUnpinButton();
  }

  // Chỉ báo khi chữ đã ổn định stableMs (stableMs = 0: báo ngay, bên nhận tự chờ ổn định)
  let reported = null, cand = null, candSince = 0, lastRun = 0;
  function tick() {
    if (api.ready && !api.ready()) return;
    lastRun = Date.now();
    let t;
    try { t = readPinned(); } catch (e) { return; }
    const now = Date.now();
    if (t !== cand) { cand = t; candSince = now; }
    const need = t ? CFG.stableMs : CFG.emptyStableMs;
    if (t !== reported && now - candSince >= need) {
      reported = t;
      api.pin(t);
    }
  }

  // Trạng thái: "nut_bo_ghim=1 the_sp=1 url=/streamer/live/product/dashboard"
  let lastStatus = '';
  function statusTick() {
    if (api.ready && !api.ready()) return;
    let n = 0, withCard = 0;
    try {
      for (const el of unpinButtons()) { n++; if (findCard(el)) withCard++; }
    } catch (e) { /* bỏ qua */ }
    const s = `nut_bo_ghim=${n} the_sp=${withCard} url=${location.pathname}`;
    if (CFG.heartbeat || s !== lastStatus) {   // tiện ích: gửi đều đặn làm "nhịp tim"
      lastStatus = s;
      api.status(s, reported === null ? '' : reported);
    }
  }

  const timers = [setInterval(tick, CFG.intervalMs || 400), setInterval(statusTick, CFG.statusMs || 2000)];

  // Tab chạy nền bị Chrome làm chậm bộ đếm giờ -> dò thêm mỗi khi trang thay đổi (chat, số liệu...)
  let mo = null;
  function startObserver() {
    if (!CFG.observe || mo || !document.documentElement) return;
    mo = new MutationObserver(() => { if (Date.now() - lastRun >= 250) tick(); });
    mo.observe(document.documentElement, { subtree: true, childList: true, characterData: true });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', startObserver);
  else startObserver();

  function debug() {
    const out = { url: location.href, title: document.title, unpin: [], pinWords: 0, cfg: CFG };
    for (const el of document.querySelectorAll('button, [role="button"], span, div, a')) {
      const t = ownText(el).toLowerCase();
      if (t && (t.includes('ghim') || t.includes('pin'))) out.pinWords++;
    }
    for (const el of unpinButtons()) {
      const card = findCard(el);
      out.unpin.push({
        tag: el.tagName, cls: String(el.className).slice(0, 120),
        cardFound: !!card, title: card ? titleOf(card) : '',
        cardText: card ? clean(card.innerText).slice(0, 400) : clean((el.parentElement || el).innerText).slice(0, 200),
      });
    }
    out.current = readPinned();
    return out;
  }

  return {
    stop() { timers.forEach(clearInterval); if (mo) mo.disconnect(); },
    debug,
  };
}
