"""Tự tắt rồi mở lại Chrome khi tiện ích mất tín hiệu (chỉ dùng trên VPS Linux).

Chỉ chạy khi có lệnh dk-chrome do deploy/setup_vps.sh tạo: trên VPS, Chrome chỉ dùng cho tab Trình quản lý LIVE.
Trên Windows thì KHÔNG làm, vì sẽ tắt luôn Chrome cá nhân của người dùng.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from .logsys import log

LAUNCHER = Path("/usr/local/bin/dk-chrome")
PROC_NAME = "chrome"
DEFAULT_AFTER = 60       # mất tín hiệu bao nhiêu giây thì mở lại
MIN_AFTER = 30
GRACE = 180              # chờ Chrome mở + tải trang xong rồi mới xét lần tiếp theo
MAX_TRIES = 3            # số lần mở lại liên tiếp mà vẫn chưa ổn định
STABLE = 300             # có tín hiệu liên tục chừng này giây -> coi là ổn, đếm lại từ đầu
CONFIRM = 5              # phải thấy mất tín hiệu nhiều lượt liên tiếp (tránh nhầm khi cả VPS vừa bị khựng)


def supported() -> bool:
    return sys.platform.startswith("linux") and LAUNCHER.exists()


def _pids(name: str) -> list[str]:
    r = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", name], capture_output=True, text=True, timeout=10)
    return r.stdout.split()


def restart_chrome(url: str, launcher: str = str(LAUNCHER), name: str = PROC_NAME, wait_s: float = 10) -> None:
    """Tắt Chrome của user hiện tại (nhẹ nhàng trước để kịp lưu đăng nhập, treo thì tắt hẳn) rồi mở lại."""
    uid = str(os.getuid())
    if _pids(name):
        subprocess.run(["pkill", "-TERM", "-u", uid, "-x", name], timeout=10)
        end = time.monotonic() + wait_s
        while _pids(name) and time.monotonic() < end:
            time.sleep(0.5)
        if _pids(name):
            log.warning("Chrome bị treo, không tự thoát -> tắt hẳn.")
            subprocess.run(["pkill", "-KILL", "-u", uid, "-x", name], timeout=10)
            time.sleep(2)
    p = subprocess.Popen([launcher, "--hide-crash-restore-bubble", url], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=p.wait, daemon=True).start()   # dọn tiến trình con khi Chrome thoát


class ChromeRestarter:
    """Quyết định khi nào mở lại. Gọi check() khoảng 1 lần/giây."""

    def __init__(self, url: str, after_s: int = DEFAULT_AFTER, restart=restart_chrome, clock=time.monotonic):
        self.url, self.after = url, max(MIN_AFTER, int(after_s))
        self._restart, self._clock = restart, clock
        self.tries = 0
        self.gave_up = False
        self._lost_checks = 0
        self._last_restart = float("-inf")
        self._healthy_since: float | None = None
        self._thread: threading.Thread | None = None

    def check(self, silent_s: float) -> bool:
        """silent_s: đã bao nhiêu giây không có tín hiệu. Trả về True nếu vừa bắt đầu mở lại Chrome."""
        now = self._clock()
        if silent_s < self.after:
            self._lost_checks = 0
            if self._healthy_since is None:
                self._healthy_since = now
            elif self.tries and now - self._healthy_since >= STABLE:
                self.tries, self.gave_up = 0, False
            return False
        self._healthy_since = None
        self._lost_checks += 1
        if self._lost_checks < CONFIRM or now - self._last_restart < GRACE:
            return False
        if self._thread and self._thread.is_alive():
            return False
        if self.tries >= MAX_TRIES:
            if not self.gave_up:
                self.gave_up = True
                log.error(f"Đã mở lại Chrome {MAX_TRIES} lần mà vẫn chưa ổn định -> tạm ngưng tự mở lại. "
                          "Vào VPS xem TikTok có bị đăng xuất không.")
            return False
        self.tries += 1
        self._last_restart = now
        log.warning(f"Mất tín hiệu tiện ích {silent_s:.0f} giây -> tự tắt và mở lại Chrome (lần {self.tries}/{MAX_TRIES}).")
        self._thread = threading.Thread(target=self._run, name="ChromeRestart", daemon=True)
        self._thread.start()
        return True

    def _run(self):
        try:
            self._restart(self.url)
            log.info("Đã mở lại Chrome, đang chờ trang Trình quản lý LIVE tải xong...")
        except Exception as e:  # noqa: BLE001
            log.error(f"Không mở lại được Chrome: {e}")
