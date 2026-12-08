// Dò sản phẩm đang ghim trên "Trình quản lý LIVE" của TikTok Shop.
// Dùng chung cho: (1) cửa sổ Chrome riêng của tool (Playwright) và (2) tiện ích Chrome.
//
// Tối ưu để không làm nặng máy:
//  - Tìm nút "Bỏ ghim" bằng XPath (trình duyệt tự tìm, nhanh hơn duyệt từng phần tử bằng JS).
//  - Nhớ thẻ sản phẩm đang ghim: lần sau chỉ kiểm tra lại đúng thẻ đó (vài micro-giây).
//  - Không dùng innerText (bắt Chrome tính lại bố cục trang), chỉ dùng textContent.
//  - Quét ~1 lần/giây, không theo dõi từng thay đổi nhỏ của trang.
//  - Danh sách sản phẩm chỉ giữ các dòng đang hiện trên màn hình: khi sản phẩm ghim bị cuộn khuất,
//    đọc thẻ sản phẩm nổi trên khung video (luôn hiện khi đang ghim).
//
// dkStartWatcher(CFG, api)
//   api.ready()             -> false thì bỏ qua lượt này
//   api.pin(text)           -> báo tên sản phẩm đang ghim ('' = không ghim)
//   api.status(s, current)  -> báo trạng thái dò tìm (log / chẩn đoán / nhịp tim)
// Trả về { tick(), stop(), debug() }
function dkStartWatcher(CFG, api) {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const priceRe = /\d[\d.,]*\s*(đ|₫)/;

  function xpathLiteral(s) {
    if (!s.includes("'")) return `'${s}'`;
    return `concat('${s.split("'").join(`', "'", '`)}')`;
  }
  let xpathExpr = '', xpathFor = '';
  function unpinXPath() {
    const key = JSON.stringify(CFG.unpinTexts || []);
    if (key !== xpathFor) {
      const conds = (CFG.unpinTexts || []).map(t => `normalize-space(text())=${xpathLiteral(t)}`);
      xpathExpr = conds.length ? `//body//*[${conds.join(' or ')}]` : '';
      xpathFor = key;
    }
    return xpathExpr;
  }
  function findUnpinButtons() {
    const xp = unpinXPath();
    if (!xp || !document.body) return [];
    const r = document.evaluate(xp, document, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
    const out = [];
    for (let i = 0; i < r.snapshotLength; i++) out.push(r.snapshotItem(i));
    return out;
  }
  function isUnpin(el) {
    const t = clean(el.textContent).toLowerCase();
    return (CFG.unpinTexts || []).some(u => u.toLowerCase() === t);
  }
  // Đi ngược từ nút lên thẻ sản phẩm: phần tử đầu tiên có ảnh + giá
  function findCard(btn) {
    let el = btn.parentElement;
    for (let i = 0; el && i < 12; i++, el = el.parentElement) {
      if (el.querySelector('img') && priceRe.test(el.textContent || '')) return el;
    }
    return null;
  }
  // Tên sản phẩm = đoạn chữ dài nhất trong thẻ (bỏ giá, nhãn, số liệu)
  function titleOf(card) {
    const skip = (CFG.skipLines || []).map(s => s.toLowerCase());
    const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
    let best = '', node;
    while ((node = walker.nextNode())) {
      const line = clean(node.data);
      if (line.length < 6 || line.length <= best.length) continue;
      if (priceRe.test(line) && line.replace(priceRe, '').trim().length < 4) continue;
      const low = line.toLowerCase();
      if (skip.some(s => low.includes(s))) continue;
      best = line;
    }
    return best;
  }

  // Thẻ sản phẩm ghim nổi trên khung video xem trước
  let ovRoot = null, lastOv = 0;
  function visible(el) { return el.getClientRects().length > 0; }
  function overlayCard() {
    const v = document.getElementById('live-stream-video-container');
    if (!v) {
      // Đã tắt công tắc Video: không còn khung video -> tìm thẻ ghim trên toàn trang
      ovRoot = null;
      for (const card of document.querySelectorAll('.animate-expand')) {
        if (card.querySelector('img') && visible(card)) return card;
      }
      return null;
    }
    if (!ovRoot || !ovRoot.isConnected || !ovRoot.contains(v)) {
      ovRoot = null;
      let el = v;
      for (let i = 0; i < 6 && el.parentElement; i++) {
        el = el.parentElement;
        if (el.querySelector('.animate-expand')) { ovRoot = el; break; }
      }
      if (!ovRoot) return null;
    }
    for (const card of ovRoot.querySelectorAll('.animate-expand')) {
      if (!v.contains(card) && card.querySelector('img') && visible(card)) return card;
    }
    return null;
  }
  function overlayTitle() {
    const card = overlayCard();
    if (!card) return '';
    const span = card.querySelector('.whitespace-nowrap > span, .overflow-ellipsis > span');
    const t = span ? clean(span.textContent) : '';
    return t.length >= 6 ? t : titleOf(card);
  }

  // Bộ nhớ: nút "Bỏ ghim" + thẻ sản phẩm lần trước
  let cacheBtn = null, cacheCard = null, lastN = 0, lastC = 0;
  function readPinned() {
    if (!document.body) return '';
    if (CFG.mode === 'selectors') return readBySelectors();
    if (cacheBtn && cacheCard && cacheBtn.isConnected && cacheCard.isConnected && isUnpin(cacheBtn)) {
      const t = titleOf(cacheCard);
      if (t) return t;
    }
    cacheBtn = cacheCard = null;
    const btns = findUnpinButtons();
    let found = '', c = 0;
    for (const b of btns) {
      const card = findCard(b);
      if (!card) continue;
      c++;
      if (!found) {
        const t = titleOf(card);
        if (t) { found = t; cacheBtn = b; cacheCard = card; }
      }
    }
    lastN = btns.length;
    lastC = c;
    lastOv = 0;
    if (!found) {
      found = overlayTitle();
      lastOv = found ? 1 : 0;
    }
    return found;
  }
  function readBySelectors() {
    for (const sel of CFG.selectors || []) {
      let els;
      try { els = document.querySelectorAll(sel); } catch (e) { continue; }
      for (const el of els) {
        const t = clean(el.textContent);
        if (t) return t.slice(0, 300);
      }
    }
    return '';
  }

  // stableMs = 0: báo ngay khi đổi (tool tự chờ ổn định bằng đồng hồ của nó)
  let reported = null, cand = null, candSince = 0, lastRun = 0;
  let lastStatus = '', lastStatusAt = 0;
  function tick() {
    if (api.ready && !api.ready()) return;
    const now = Date.now();
    if (now - lastRun < (CFG.minGapMs || 300)) return;   // chống quét dồn dập
    lastRun = now;
    let t;
    try { t = readPinned(); } catch (e) { return; }
    if (t !== cand) { cand = t; candSince = now; }
    const need = t ? CFG.stableMs : CFG.emptyStableMs;
    if (t !== reported && now - candSince >= need) {
      reported = t;
      api.pin(t);
    }
    const n = cacheBtn ? Math.max(lastN, 1) : lastN, c = cacheCard ? Math.max(lastC, 1) : lastC;
    const s = `nut_bo_ghim=${n} the_sp=${c} the_noi=${lastOv} url=${location.pathname}`;
    const due = CFG.heartbeat && now - lastStatusAt >= (CFG.statusMs || 3000);
    if (s !== lastStatus || due) {
      lastStatus = s;
      lastStatusAt = now;
      api.status(s, reported === null ? '' : reported);
    }
  }

  const timer = setInterval(tick, CFG.intervalMs || 1000);

  // Chỉ chạy khi bấm "Tạo gói chẩn đoán" (quét kỹ, chậm hơn cũng không sao)
  function debug() {
    const out = { url: location.href, title: document.title, unpin: [], cfg: CFG };
    for (const el of findUnpinButtons()) {
      const card = findCard(el);
      out.unpin.push({
        tag: el.tagName, cls: String(el.className).slice(0, 120),
        cardFound: !!card, title: card ? titleOf(card) : '',
        cardText: clean((card || el.parentElement || el).textContent).slice(0, 400),
      });
    }
    const oc = overlayCard();
    out.overlay = oc ? clean(oc.textContent).slice(0, 300) : null;
    cacheBtn = cacheCard = null;
    out.current = readPinned();
    out.domSize = document.getElementsByTagName('*').length;
    return out;
  }

  return { tick, stop() { clearInterval(timer); }, debug };
}
