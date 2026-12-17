"""Cách 2: nhận tín hiệu từ tiện ích Chrome cài trong Chrome đang dùng hằng ngày.

Tiện ích (thư mục chrome_extension cạnh file exe) đọc sản phẩm đang ghim trên tab
Trình quản lý LIVE rồi gửi về đây qua http://127.0.0.1:<cổng>. Chỉ nhận kết nối từ chính máy này.
"""
from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from . import chrome_restart
from .core import ObsController, PinHandler, make_diag_bundle, watch_cfg
from .logsys import log
from .paths import BASE_DIR, RESOURCE_DIR
from .version import VERSION

EXT_DIR = BASE_DIR / "chrome_extension"
EXT_SRC = RESOURCE_DIR / "extension"
DEFAULT_PORT = 8765
TAB_URL = "https://shop.tiktok.com/streamer/live/*"


def ext_version() -> str:
    """Phiên bản tiện ích = phiên bản tool (Chrome chỉ nhận dạng số 1.2.3)."""
    m = re.match(r"\d+(\.\d+){0,3}", VERSION)   # "1.0.42-git" -> "1.0.42"
    return m.group(0) if m and not VERSION.startswith("0.0.0") else "0.0.1"


def export_extension(port: int) -> str:
    """Ghi thư mục chrome_extension cạnh exe (chỉ ghi file nào thay đổi). Trả về đường dẫn."""
    from .core import WATCHER_JS_PATH

    files = {
        "manifest.json": (EXT_SRC / "manifest.json").read_text(encoding="utf-8").replace("__VERSION__", ext_version()),
        "background.js": (EXT_SRC / "background.js").read_text(encoding="utf-8").replace("__PORT__", str(int(port))),
        "content.js": (EXT_SRC / "content.js").read_text(encoding="utf-8"),
        "watcher.js": WATCHER_JS_PATH.read_text(encoding="utf-8"),
        "icon128.png": None,
    }
    EXT_DIR.mkdir(parents=True, exist_ok=True)
    changed = []
    for name, content in files.items():
        dst = EXT_DIR / name
        if content is None:  # file nhị phân
            data = (EXT_SRC / name).read_bytes()
            if not dst.exists() or dst.read_bytes() != data:
                dst.write_bytes(data)
                changed.append(name)
            continue
        if not dst.exists() or dst.read_text(encoding="utf-8") != content:
            dst.write_text(content, encoding="utf-8")
            changed.append(name)
    if changed:
        log.info(f"Đã cập nhật thư mục tiện ích ({', '.join(changed)}): {EXT_DIR}")
    return str(EXT_DIR)


class ExtensionReceiver(PinHandler, threading.Thread):
    """Máy chủ nhỏ trên 127.0.0.1 nhận tín hiệu từ tiện ích."""

    def __init__(self, cfg: dict, obs_ctl: ObsController, on_event: Callable[[str, object], None]):
        threading.Thread.__init__(self, name="Extension", daemon=True)
        self._init_handler(cfg, obs_ctl, on_event)
        self.port = int(cfg["tiktok"].get("extension_port", DEFAULT_PORT))
        self.lock = threading.Lock()
        self.server: ThreadingHTTPServer | None = None
        self.pending: str | None = None   # chữ vừa nhận, đang chờ ổn định
        self.applied: str | None = None   # chữ đã đổi phông
        self.timer: threading.Timer | None = None
        self.active_tab = None
        self.last_seen: dict = {}         # tab -> thời điểm nhận tín hiệu gần nhất
        self.connected = False
        self.want_diag = False
        self.diag_reply: Callable[[str], None] | None = None
        self._last_raw: dict = {}         # tab -> chữ thô gần nhất (để ghi log khi đổi)
        self._hb_logged = 0.0
        tk = cfg["tiktok"]
        self.restarter = None
        if tk.get("auto_restart_chrome", True) and chrome_restart.supported():
            self.restarter = chrome_restart.ChromeRestarter(
                tk["url"], tk.get("auto_restart_sec", chrome_restart.DEFAULT_AFTER))

    # ---------------------------------------------------------------- vòng đời
    def run(self):
        handler = self._make_handler()
        try:
            self.server = ThreadingHTTPServer(("127.0.0.1", self.port), handler)
        except OSError as e:
            log.error(f"Không mở được cổng {self.port} cho tiện ích ({e}). Có thể đang mở 2 tool cùng lúc, "
                      "hoặc đổi cổng trong tab Cài đặt.")
            self.on_event("tiktok", f"Lỗi cổng {self.port}")
            return
        self.server.timeout = 1
        log.info(f"Đang chờ tiện ích Chrome gửi tín hiệu (cổng {self.port}). "
                 "Mở tab Trình quản lý LIVE trong Chrome có cài tiện ích DK Live OBS.")
        self.on_event("tiktok", "Chờ tiện ích Chrome...")
        while not self._stop_evt.is_set():
            self.server.handle_request()
            self._check_alive()
        self.server.server_close()
        with self.lock:
            if self.timer:
                self.timer.cancel()
        self.on_event("tiktok", "Đã dừng")
        log.info("Đã dừng nhận tín hiệu từ tiện ích.")

    def _check_alive(self):
        # Chỉ tính khi đã từng có tín hiệu kể từ lúc bấm Bắt đầu (chưa có thì có thể bạn đang đăng nhập TikTok)
        newest = max(list(self.last_seen.values()), default=0)
        if newest and self.restarter and self.restarter.check(time.time() - newest):
            self.connected = False
            self.on_event("tiktok", "Mất tín hiệu, đang mở lại Chrome...")
            return
        if not self.connected:
            return
        # Chrome làm chậm tab chạy nền tới ~1 lần/phút -> chỉ báo mất tín hiệu sau 3 phút
        if time.time() - newest > 180:
            self.connected = False
            log.warning("Mất tín hiệu từ tiện ích hơn 3 phút. Tab Trình quản lý LIVE còn mở không?")
            self.on_event("tiktok", "Mất tín hiệu tiện ích")

    def request_diag(self, reply: Callable[[str], None]):
        self.want_diag = True
        self.diag_reply = reply
        log.info("Đang chờ tiện ích gửi dữ liệu trang để tạo gói chẩn đoán...")

        def fallback():
            if self.want_diag and self.diag_reply:
                self.want_diag = False
                log.warning("Tiện ích không gửi dữ liệu trang trong 30 giây, tạo gói chẩn đoán không có trang.")
                r, self.diag_reply = self.diag_reply, None
                r(make_diag_bundle(self.cfg))

        threading.Timer(30, fallback).start()

    # ---------------------------------------------------------------- xử lý tín hiệu
    def _on_raw(self, tab, text: str):
        """Tín hiệu thô từ 1 tab -> chờ ổn định rồi mới đổi phông (đồng hồ của Python, không bị Chrome làm chậm)."""
        now = time.time()
        if text != self._last_raw.get(tab):
            self._last_raw[tab] = text
            log.debug(f"Tab {tab} báo sản phẩm ghim: {text!r}")
        with self.lock:
            self.last_seen[tab] = now
            if text:
                self.active_tab = tab
            elif self.active_tab is not None and tab != self.active_tab and \
                    now - self.last_seen.get(self.active_tab, 0) < 60:
                return  # tab khác không có SP ghim -> bỏ qua, nghe theo tab đang có SP ghim
            if text == self.pending:
                return
            self.pending = text
            if self.timer:
                self.timer.cancel()
            tk = self.cfg["tiktok"]
            delay = (int(tk.get("stable_ms", 800)) if text else int(tk.get("empty_stable_ms", 5000))) / 1000
            self.timer = threading.Timer(delay, self._apply, args=(text,))
            self.timer.daemon = True
            self.timer.start()

    def _apply(self, text: str):
        with self.lock:
            if text != self.pending or text == self.applied:
                return
            self.applied = text
        self._on_pin(text)

    def _reply_payload(self) -> dict:
        tk = self.cfg["tiktok"]
        return {"app": "dklive", "version": VERSION, "ext_version": ext_version(),
                "config": watch_cfg(tk), "want_diag": self.want_diag}

    def _make_handler(self):
        rx = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):  # không in ra console
                pass

            def _json(self, code: int, obj: dict):
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _ok_origin(self) -> bool:
                # Trang web lạ không gửi được header này (bị chặn bởi CORS) -> chỉ tiện ích gọi được
                return self.headers.get("X-DK") == "1"

            def do_GET(self):
                if not self._ok_origin():
                    return self._json(403, {"error": "forbidden"})
                if self.path.startswith("/ping"):
                    return self._json(200, rx._reply_payload())
                self._json(404, {"error": "not found"})

            def do_POST(self):
                if not self._ok_origin():
                    return self._json(403, {"error": "forbidden"})
                n = int(self.headers.get("Content-Length") or 0)
                if n > 20_000_000:
                    return self._json(413, {"error": "too large"})
                try:
                    data = json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    return self._json(400, {"error": "bad json"})
                try:
                    if self.path.startswith("/event"):
                        rx._handle_event(data)
                    elif self.path.startswith("/diag"):
                        rx._handle_diag(data)
                except Exception:  # noqa: BLE001
                    log.exception("Lỗi xử lý tín hiệu từ tiện ích")
                self._json(200, rx._reply_payload())

        return H

    def _handle_event(self, d: dict):
        tab = d.get("tab")
        self.last_seen[tab] = time.time()   # cập nhật TRƯỚC khi đánh dấu đã kết nối (tránh báo nhầm mất tín hiệu)
        if not self.connected:
            self.connected = True
            log.info(f"Tiện ích đã kết nối (tiện ích v{d.get('ext', '?')}, tab {tab}): {str(d.get('url', ''))[:120]}")
            self.on_event("tiktok", "Đang nhận từ tiện ích")
        ev = d.get("ext")
        if ev and ev != getattr(self, "_ext_ver", None):
            if getattr(self, "_ext_ver", None):
                log.info(f"Tiện ích đã tự nạp lại: v{self._ext_ver} -> v{ev}")
            self._ext_ver = ev
        if d.get("type") == "status":
            s = d.get("status", "")
            now = time.time()
            if s != getattr(self, "_last_status", None) or now - self._hb_logged > 60:
                self._last_status = s
                self._hb_logged = now
                log.debug(f"Trang (tab {tab}): {s} | đang ghim: {str(d.get('text', ''))[:60]!r}")
            self.on_event("page_status", s)
        text = d.get("text")
        if isinstance(text, str):
            self._on_raw(tab, text.strip()[:300])

    def _handle_diag(self, d: dict):
        self.want_diag = False
        extra = {"tien_ich.json": {k: v for k, v in d.items() if k != "html"}}
        if d.get("html"):
            extra["trang.html"] = d["html"]
        if d.get("debug"):
            extra["do_tim.json"] = d["debug"]
        path = make_diag_bundle(self.cfg, extra=extra)
        r, self.diag_reply = self.diag_reply, None
        if r:
            r(path)
