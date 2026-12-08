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
from pathlib import Path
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

    def _already_showing(self, target: str, all_targets: list[str]) -> bool:
        try:
            resp = self._call(lambda: self.client.get_scene_item_list(self.scene))
        except Exception as e:  # noqa: BLE001
            log.debug(f"Không đọc được trạng thái nguồn OBS: {e}")
            return False
        on = {it["sourceName"]: it["sceneItemEnabled"] for it in resp.scene_items}
        others = [n for n in all_targets if n != target and on.get(n)]
        if others:
            log.debug(f"Đang bật cùng lúc: {others}")
        return bool(on.get(target)) and not others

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
            # Không tin bộ nhớ của tool: phông có thể đã bị bấm tay trong OBS / OBS vừa mở lại.
            # Hỏi OBS trạng thái thật (1 lệnh), chỉ bỏ qua khi đúng là phông này đang bật một mình.
            if self.mode != "source" or self._already_showing(target, all_targets):
                log.info(f"   -> Phông {target} đang bật sẵn, giữ nguyên.")
                return True
            log.info(f"   -> OBS đang không hiện {target} (có thể đã bị đổi tay trong OBS) -> bật lại.")
        t0 = time.perf_counter()
        if self.mode == "scene":
            self._call(lambda: self.client.set_current_program_scene(target))
        else:
            def do():
                # 1 lệnh đọc trạng thái, rồi chỉ gửi lệnh cho nguồn cần đổi (thay vì ~50 lệnh mỗi lần)
                items = self.client.get_scene_item_list(self.scene).scene_items
                self.item_ids = {it["sourceName"]: it["sceneItemId"] for it in items}
                on = {it["sourceName"]: it["sceneItemEnabled"] for it in items}
                if target not in self.item_ids:
                    raise KeyError(target)
                # Bật cái mới TRƯỚC rồi mới tắt cái cũ -> không nháy khung đen
                if not on.get(target):
                    self.client.set_scene_item_enabled(self.scene, self.item_ids[target], True)
                for name in all_targets:
                    if name != target and on.get(name):
                        self.client.set_scene_item_enabled(self.scene, self.item_ids[name], False)

            try:
                self._call(do)
            except KeyError:
                log.error(f"Không thấy nguồn '{target}' trong scene '{self.scene}'. Vào tab Sản phẩm chọn lại tên nguồn.")
                return False
        self.current = target
        log.info(f">>> ĐÃ BẬT PHÔNG: {target}  ({(time.perf_counter() - t0) * 1000:.0f} ms)")
        if self.mode == "source":
            with self.lock:
                self._studio_transition()
        return True

    def _studio_transition(self) -> None:
        """Chế độ Studio: phông vừa đổi nằm ở khung Xem trước -> tự bấm 'Chuyển cảnh' để lên Chương trình."""
        if not self.cfg.get("studio_transition", True) or self.client is None:
            return
        try:
            if not self.client.get_studio_mode_enabled().studio_mode_enabled:
                return
            program = self.client.get_current_program_scene().current_program_scene_name
            if program != self.scene:
                log.info(f"Chế độ Studio: đang phát scene '{program}', không phải '{self.scene}' -> không tự chuyển cảnh.")
                return
            preview = self.client.get_current_preview_scene().current_preview_scene_name
            if preview != self.scene:
                log.info(f"Chế độ Studio: đưa '{self.scene}' vào Xem trước (trước đó là '{preview}').")
                self.client.set_current_preview_scene(self.scene)
            self.client.trigger_studio_mode_transition()
            log.info("Chế độ Studio: đã tự bấm Chuyển cảnh -> phông mới lên Chương trình.")
        except Exception as e:  # noqa: BLE001
            log.warning(f"Không tự bấm Chuyển cảnh được (Chế độ Studio): {e!r}")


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


WATCHER_JS_PATH = Path(__file__).with_name("watcher.js")

# Bọc watcher.js cho cửa sổ Chrome riêng (Playwright): báo về Python qua window.__pyPin / __pyStatus
PLAYWRIGHT_WRAPPER = r"""
(() => {
  if (window.top !== window) return;          // chỉ trang chính, bỏ qua iframe
  if (window.__dkW) return;
__WATCHER__
  const CFG = __CFG__;
  window.__dkW = dkStartWatcher(CFG, {
    ready: () => typeof window.__pyPin === 'function',
    pin: t => window.__pyPin(t),
    status: s => { if (typeof window.__pyStatus === 'function') window.__pyStatus(s); },
  });
  window.__pinDebug = window.__dkW.debug;
})();
"""


def watch_cfg(tk: dict) -> dict:
    """Phần cấu hình dò tìm dùng chung cho Playwright và tiện ích."""
    return {
        "mode": tk.get("detect_mode", "unpin_button"),
        "unpinTexts": tk.get("unpin_texts", ["Bỏ ghim", "Unpin"]),
        "skipLines": tk.get("skip_lines", []),
        "selectors": tk.get("pinned_selectors", []),
    }


def build_js(tk: dict) -> str:
    js_cfg = dict(
        watch_cfg(tk),
        intervalMs=max(500, int(tk.get("poll_interval_ms", 800))),
        minGapMs=300,
        stableMs=int(tk.get("stable_ms", 800)),
        emptyStableMs=int(tk.get("empty_stable_ms", 5000)),
        heartbeat=False,
    )
    return (PLAYWRIGHT_WRAPPER.replace("__WATCHER__", WATCHER_JS_PATH.read_text(encoding="utf-8"))
            .replace("__CFG__", json.dumps(js_cfg, ensure_ascii=False)))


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
class PinHandler:
    """Xử lý tên sản phẩm ghim -> đổi phông. Dùng chung cho Watcher và ExtensionReceiver."""

    def _init_handler(self, cfg: dict, obs_ctl: ObsController, on_event: Callable[[str, object], None]):
        self.cfg = cfg
        self.obs = obs_ctl
        self.matcher = ProductMatcher(cfg["products"])
        self.on_event = on_event
        self._stop_evt = threading.Event()

    def stop(self):
        self._stop_evt.set()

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


class Watcher(PinHandler, threading.Thread):
    """Cách 1: cửa sổ Chrome riêng của tool (Playwright)."""

    def __init__(self, cfg: dict, obs_ctl: ObsController, on_event: Callable[[str, object], None]):
        threading.Thread.__init__(self, name="Watcher", daemon=True)
        self._init_handler(cfg, obs_ctl, on_event)
        self.cmds: "queue.Queue[tuple]" = queue.Queue()

    def request_diag(self, reply: Callable[[str], None]):
        self.cmds.put(("diag", reply))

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


def make_diag_bundle(cfg: dict, page=None, extra: dict | None = None) -> str:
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
    for name, content in (extra or {}).items():
        (d / name).write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    for f in sorted(LOG_DIR.glob("dklive.log*")):
        shutil.copy(f, d / f.name)
    zpath = LOG_DIR / f"chan_doan_{stamp}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in d.iterdir():
            z.write(f, f.name)
    shutil.rmtree(d, ignore_errors=True)
    log.info(f"Đã tạo gói chẩn đoán: {zpath}")
    return str(zpath)
