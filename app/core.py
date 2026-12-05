"""Lõi: khớp sản phẩm, điều khiển OBS, theo dõi Trình quản lý LIVE bằng Playwright."""
from __future__ import annotations

import json
import queue
import shutil
import threading
import time
import unicodedata
import zipfile
from datetime import datetime
from typing import Callable

from .logsys import LOG_DIR, LOG_FILE, log
from .version import VERSION


def normalize(text: str) -> str:
    """Bỏ dấu tiếng Việt, chữ thường, gộp khoảng trắng."""
    text = (text or "").replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return " ".join(text.lower().split())


# ---------------------------------------------------------------------------
def explain_obs_error(e: Exception, host: str, port: int) -> str:
    """Đổi lỗi kỹ thuật thành hướng dẫn dễ hiểu."""
    raw = repr(e)
    low = raw.lower()
    if isinstance(e, ConnectionRefusedError) or "10061" in raw or "refused" in low:
        return (f"Không có OBS nào mở cổng {port} trên máy '{host}'. Kiểm tra: "
                "(1) OBS đã mở chưa; "
                "(2) OBS → Công cụ → Cài đặt máy chủ WebSocket → đã tick 'Bật máy chủ WebSocket' và bấm Áp dụng chưa; "
                "(3) cổng trong OBS có đúng là " + str(port) + " không; "
                "(4) nếu OBS chạy ở MÁY KHÁC thì phải chạy tool trên máy đó, hoặc nhập IP máy đó vào ô Máy (host). "
                f"[{raw}]")
    if "auth" in low or "password" in low or "identify" in low or "4009" in raw:
        return f"Sai mật khẩu WebSocket. Copy lại mật khẩu trong OBS → Show Connect Info, dán vào tab Cài đặt rồi Lưu. [{raw}]"
    if "timed out" in low or "timeout" in low or "10060" in raw:
        return f"Không tới được máy '{host}' (hết thời gian chờ). Kiểm tra IP và tường lửa. [{raw}]"
    if "getaddrinfo" in low or "11001" in raw:
        return f"Địa chỉ máy '{host}' không hợp lệ. [{raw}]"
    return f"Lỗi kết nối OBS: {raw}"


class ObsController:
    """Bật/tắt con mắt nguồn trong OBS qua WebSocket (OBS 28+)."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.mode = cfg.get("mode", "source")
        self.scene = cfg.get("scene", "")
        self.client = None
        self.item_ids: dict[str, int] = {}
        self.current: str | None = None
        self.lock = threading.RLock()

    def connect(self) -> None:
        import obsws_python as obs

        host = self.cfg.get("host", "localhost").strip() or "localhost"
        port = int(self.cfg.get("port", 4455))
        # Địa chỉ IPv6 (vd 2405:4803:...::5) phải đặt trong [ ]; luôn thử thêm 127.0.0.1 dự phòng
        h0 = f"[{host}]" if ":" in host and not host.startswith("[") else host
        hosts = [h0] + (["127.0.0.1"] if h0 != "127.0.0.1" else [])
        with self.lock:
            err = None
            for h in hosts:
                try:
                    self.client = obs.ReqClient(host=h, port=port, password=self.cfg.get("password", ""), timeout=5)
                    err = None
                    break
                except Exception as e:  # noqa: BLE001
                    err = e
                    log.debug(f"Kết nối {h}:{port} lỗi: {e!r}")
            if err is not None:
                self.client = None
                raise ConnectionError(explain_obs_error(err, host, port)) from err
            ver = self.client.get_version()
            log.info(f"Đã kết nối OBS {ver.obs_version} ({h}:{port})")
            if h != h0:
                log.warning(f"Không kết nối được bằng '{host}', đã dùng 127.0.0.1. Nên đổi ô Máy (host) thành localhost.")
            if self.mode == "source":
                try:
                    self.refresh_items()
                except Exception as e:  # noqa: BLE001
                    log.error(f"Đã kết nối OBS nhưng không thấy scene '{self.scene}' ({e}). "
                              "Vào tab Cài đặt → Lấy danh sách scene → chọn đúng scene → Lưu.")

    def disconnect(self) -> None:
        with self.lock:
            try:
                if self.client:
                    self.client.disconnect()
            except Exception:  # noqa: BLE001
                pass
            self.client = None

    def refresh_items(self) -> None:
        resp = self.client.get_scene_item_list(self.scene)
        self.item_ids = {it["sourceName"]: it["sceneItemId"] for it in resp.scene_items}
        log.debug(f"Nguồn trong scene: {list(self.item_ids)}")

    def list_scenes(self) -> list[str]:
        with self.lock:
            if self.client is None:
                self.connect()
            return [s["sceneName"] for s in self.client.get_scene_list().scenes]

    def list_sources(self) -> list[str]:
        with self.lock:
            if self.client is None:
                self.connect()
            self.refresh_items()
            return list(self.item_ids)

    def _call(self, fn):
        with self.lock:
            try:
                if self.client is None:
                    self.connect()
                return fn()
            except KeyError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning(f"Lỗi OBS ({e!r}), đang kết nối lại...")
                self.connect()
                return fn()

    def show(self, target: str, all_targets: list[str], force: bool = False) -> bool:
        if target == self.current and not force:
            return True
        t0 = time.perf_counter()
        if self.mode == "scene":
            self._call(lambda: self.client.set_current_program_scene(target))
        else:
            def do():
                if target not in self.item_ids:
                    self.refresh_items()
                if target not in self.item_ids:
                    raise KeyError(target)
                # Bật cái mới TRƯỚC rồi mới tắt cái cũ -> không nháy khung đen
                self.client.set_scene_item_enabled(self.scene, self.item_ids[target], True)
                for name in all_targets:
                    if name != target and name in self.item_ids:
                        self.client.set_scene_item_enabled(self.scene, self.item_ids[name], False)

            try:
                self._call(do)
            except KeyError:
                log.error(f"Không thấy nguồn '{target}' trong scene '{self.scene}'. Vào tab Sản phẩm chọn lại tên nguồn.")
                return False
        self.current = target
        log.info(f">>> ĐÃ BẬT PHÔNG: {target}  ({(time.perf_counter() - t0) * 1000:.0f} ms)")
        return True


# ---------------------------------------------------------------------------
class ProductMatcher:
    def __init__(self, products: list[dict]):
        self.products = []
        for p in products:
            kws = [normalize(k) for k in p.get("keywords", []) if k.strip()]
            self.products.append({"target": p["target"], "keywords": kws, "name": p.get("name") or p["target"]})

    def match(self, pinned_text: str) -> dict | None:
        text = normalize(pinned_text)
        best, best_len = None, 0
        for p in self.products:
            for kw in p["keywords"]:
                if kw in text and len(kw) > best_len:  # từ khóa dài nhất thắng
                    best, best_len = p, len(kw)
        return best

    @property
    def all_targets(self) -> list[str]:
        return [p["target"] for p in self.products]


WATCH_JS = r"""
(() => {
  if (window.top !== window) return;          // chỉ chạy ở trang chính, bỏ qua iframe
  if (window.__pinWatchInstalled) return;
  window.__pinWatchInstalled = true;
  const CFG = __CFG__;
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();

  // --- Cách 1: Trình quản lý LIVE (shop.tiktok.com/streamer/live/product/dashboard) ---
  // Sản phẩm đang ghim là thẻ duy nhất có nút "Bỏ ghim". Tìm nút đó, đi ngược lên
  // thẻ sản phẩm chứa nó, rồi lấy dòng tên sản phẩm (dòng chữ dài nhất).
  const priceRe = /\d[\d.,]*\s*(đ|₫)/;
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
    const skip = CFG.skipLines.map(s => s.toLowerCase());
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
  function readByUnpinButton() {
    const texts = CFG.unpinTexts.map(s => s.toLowerCase());
    const nodes = document.querySelectorAll('button, [role="button"], span, div, a');
    for (const el of nodes) {
      const t = ownText(el).toLowerCase();
      if (!t || !texts.includes(t)) continue;
      const card = findCard(el);
      if (card) {
        const title = titleOf(card);
        if (title) return title;
      }
    }
    return '';
  }

  function readPinned() {
    if (CFG.mode === 'unpin_button') return readByUnpinButton();
    for (const sel of CFG.selectors) {
      let els;
      try { els = document.querySelectorAll(sel); } catch (e) { continue; }
      for (const el of els) {
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;   // bỏ phần tử ẩn
        const t = clean(el.innerText);
        if (t) return t.slice(0, 300);
      }
    }
    return '';
  }

  // Chỉ báo về Python khi chữ đã ổn định stableMs -> tránh nháy khi trang đang render
  let reported = null, cand = null, candSince = 0;
  setInterval(() => {
    if (typeof window.__pyPin !== 'function') return;
    const t = readPinned();
    const now = Date.now();
    if (t !== cand) { cand = t; candSince = now; return; }
    const need = t ? CFG.stableMs : CFG.emptyStableMs;   // bỏ ghim / trang đang tải: chờ lâu hơn
    if (t !== reported && now - candSince >= need) {
      reported = t;
      window.__pyPin(t);
    }
  }, CFG.intervalMs);

  // ---- Chẩn đoán: Python gọi window.__pinDebug() khi bấm "Tạo gói chẩn đoán" ----
  window.__pinDebug = () => {
    const texts = CFG.unpinTexts.map(s => s.toLowerCase());
    const out = { url: location.href, title: document.title, unpin: [], pinWords: 0 };
    for (const el of document.querySelectorAll('button, [role="button"], span, div, a')) {
      const t = ownText(el).toLowerCase();
      if (!t) continue;
      if (t.includes('ghim') || t.includes('pin')) out.pinWords++;
      if (!texts.includes(t)) continue;
      const card = findCard(el);
      out.unpin.push({
        tag: el.tagName, cls: String(el.className).slice(0, 120),
        cardFound: !!card, title: card ? titleOf(card) : '',
        cardText: card ? clean(card.innerText).slice(0, 400) : clean((el.parentElement || el).innerText).slice(0, 200),
      });
    }
    out.current = readPinned();
    return out;
  };

  // Báo trạng thái tìm kiếm khi nó đổi (để log biết vì sao không bắt được)
  let lastStatus = '';
  setInterval(() => {
    if (typeof window.__pyStatus !== 'function') return;
    const texts = CFG.unpinTexts.map(s => s.toLowerCase());
    let n = 0, withCard = 0;
    for (const el of document.querySelectorAll('button, [role="button"], span')) {
      if (texts.includes(ownText(el).toLowerCase())) { n++; if (findCard(el)) withCard++; }
    }
    const s = `nut_bo_ghim=${n} the_sp=${withCard} url=${location.pathname}`;
    if (s !== lastStatus) { lastStatus = s; window.__pyStatus(s); }
  }, 2000);
})();
"""

def build_js(tk: dict) -> str:
    js_cfg = {
        "mode": tk.get("detect_mode", "unpin_button"),
        "unpinTexts": tk.get("unpin_texts", ["Bỏ ghim", "Unpin"]),
        "skipLines": tk.get("skip_lines", []),
        "selectors": tk.get("pinned_selectors", []),
        "intervalMs": int(tk.get("poll_interval_ms", 400)),
        "stableMs": int(tk.get("stable_ms", 800)),
        "emptyStableMs": int(tk.get("empty_stable_ms", 5000)),
    }
    return WATCH_JS.replace("__CFG__", json.dumps(js_cfg, ensure_ascii=False))


def launch_browser(pw, tk: dict, user_data_dir: str, headless: bool = False):
    """Mở Chrome đã cài trên máy; không có thì dùng Edge (Windows luôn có)."""
    args = [
        "--disable-background-timer-throttling",
        "--disable-renderer-backgrounding",
        "--disable-backgrounding-occluded-windows",
        "--disable-blink-features=AutomationControlled",
    ]
    if not headless:
        args.append("--start-maximized")
    last = None
    for channel in [tk.get("browser", "chrome"), "chrome", "msedge"]:
        try:
            ctx = pw.chromium.launch_persistent_context(
                user_data_dir=user_data_dir, channel=channel, headless=headless, viewport=None, args=args,
                # Chạy như Chrome bình thường: không hiện thanh "controlled by automated test software"
                ignore_default_args=["--enable-automation"],
            )
            log.info(f"Đã mở trình duyệt: {channel}")
            return ctx
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning(f"Không mở được '{channel}': {str(e).splitlines()[0]}")
    raise RuntimeError(f"Không mở được Chrome/Edge: {last}")


# ---------------------------------------------------------------------------
class Watcher(threading.Thread):
    """Luồng chạy Playwright. Gửi sự kiện cho giao diện qua on_event(kind, value)."""

    def __init__(self, cfg: dict, obs_ctl: ObsController, on_event: Callable[[str, object], None]):
        super().__init__(name="Watcher", daemon=True)
        self.cfg = cfg
        self.obs = obs_ctl
        self.matcher = ProductMatcher(cfg["products"])
        self.on_event = on_event
        self._stop_evt = threading.Event()
        self.cmds: "queue.Queue[tuple]" = queue.Queue()

    def stop(self):
        self._stop_evt.set()

    def request_diag(self, reply: Callable[[str], None]):
        self.cmds.put(("diag", reply))

    # --- xử lý tín hiệu từ trang ---
    def _targets(self) -> list[str]:
        d = self.cfg.get("default_target") or ""
        return self.matcher.all_targets + ([d] if d else [])

    def _on_pin(self, text: str) -> None:
        self.on_event("pin", text)
        default_target = self.cfg.get("default_target") or ""
        if not text:
            log.info("Không có sản phẩm nào đang ghim.")
            if default_target:
                ok = self.obs.show(default_target, self._targets())
                self.on_event("target", default_target if ok else "LỖI")
            return
        log.info(f"Sản phẩm ghim: {text!r}")
        p = self.matcher.match(text)
        if p is None:
            log.warning("   -> KHÔNG khớp từ khóa nào. Vào tab Sản phẩm thêm từ khóa.")
            self.on_event("target", "(không khớp)")
            return
        log.info(f"   -> Khớp: {p['name']}")
        try:
            ok = self.obs.show(p["target"], self._targets())
        except Exception as e:  # noqa: BLE001
            log.exception(f"Lỗi khi đổi phông OBS: {e}")
            self.on_event("obs", False)
            return
        self.on_event("obs", True)
        self.on_event("target", p["target"] if ok else "LỖI")

    def _on_status(self, s: str) -> None:
        log.debug(f"Trang: {s}")
        self.on_event("page_status", s)

    def run(self):
        while not self._stop_evt.is_set():
            try:
                self._run_once()
            except Exception as e:  # noqa: BLE001
                log.exception(f"Trình duyệt lỗi: {e}")
            if self._stop_evt.is_set():
                break
            self.on_event("tiktok", "Mở lại sau 5s...")
            log.info("Mở lại trình duyệt sau 5 giây...")
            self._stop_evt.wait(5)
        self.on_event("tiktok", "Đã dừng")
        log.info("Đã dừng theo dõi.")

    def _run_once(self):
        from playwright.sync_api import sync_playwright

        from .paths import BASE_DIR

        tk = self.cfg["tiktok"]
        self.on_event("tiktok", "Đang mở trình duyệt...")
        with sync_playwright() as pw:
            ctx = launch_browser(pw, tk, str(BASE_DIR / tk.get("profile_dir", "chrome_profile")))
            try:
                ctx.expose_function("__pyPin", self._on_pin)
                ctx.expose_function("__pyStatus", self._on_status)
                ctx.add_init_script(build_js(tk))
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.on("framenavigated", lambda f: f == page.main_frame and log.info(f"Trang chuyển tới: {f.url[:150]}"))
                page.on("pageerror", lambda e: log.debug(f"Lỗi JS trên trang: {e}"))
                page.goto(tk["url"], wait_until="domcontentloaded", timeout=60000)
                self.on_event("tiktok", "Đang theo dõi")
                log.info("Đang theo dõi. Lần đầu hãy đăng nhập TikTok Shop trong cửa sổ trình duyệt.")
                while not self._stop_evt.is_set():
                    if not ctx.pages:
                        log.warning("Cửa sổ trình duyệt đã bị đóng.")
                        return
                    page = ctx.pages[0]
                    page.wait_for_timeout(300)  # phải chờ bằng Playwright để nhận tín hiệu từ trang
                    try:
                        cmd, arg = self.cmds.get_nowait()
                    except queue.Empty:
                        continue
                    if cmd == "diag":
                        arg(self._make_diag(page))
            finally:
                try:
                    ctx.close()
                except Exception:  # noqa: BLE001
                    pass

    def _make_diag(self, page) -> str:
        return make_diag_bundle(self.cfg, page)


def make_diag_bundle(cfg: dict, page=None) -> str:
    """Gói chẩn đoán: log + config (ẩn mật khẩu) + ảnh chụp + HTML trang + kết quả dò tìm."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    d = LOG_DIR / f"chan_doan_{stamp}"
    d.mkdir(parents=True, exist_ok=True)
    safe = json.loads(json.dumps(cfg))
    if safe.get("obs", {}).get("password"):
        safe["obs"]["password"] = "***"
    (d / "config.json").write_text(json.dumps(safe, ensure_ascii=False, indent=2), encoding="utf-8")
    (d / "version.txt").write_text(VERSION, encoding="utf-8")
    if page is not None:
        for name, fn in [
            ("trang.png", lambda: page.screenshot(path=str(d / "trang.png"))),
            ("trang.html", lambda: (d / "trang.html").write_text(page.content(), encoding="utf-8")),
            ("do_tim.json", lambda: (d / "do_tim.json").write_text(
                json.dumps(page.evaluate("window.__pinDebug ? window.__pinDebug() : null"), ensure_ascii=False, indent=2),
                encoding="utf-8")),
        ]:
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                log.warning(f"Chẩn đoán: không lấy được {name}: {e}")
    for f in sorted(LOG_DIR.glob("dklive.log*")):
        shutil.copy(f, d / f.name)
    zpath = LOG_DIR / f"chan_doan_{stamp}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in d.iterdir():
            z.write(f, f.name)
    shutil.rmtree(d, ignore_errors=True)
    log.info(f"Đã tạo gói chẩn đoán: {zpath}")
    return str(zpath)
