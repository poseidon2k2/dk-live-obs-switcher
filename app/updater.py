"""Cập nhật nhanh: lấy bản mới nhất từ GitHub Releases, thay file .exe rồi tự mở lại."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Callable

from .logsys import log
from .paths import BASE_DIR, FROZEN
from .version import ASSET_NAME, REPO, VERSION

API = f"https://api.github.com/repos/{REPO}/releases/latest"


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


GIT_SOURCE = (not FROZEN) and (BASE_DIR / ".git").exists()


def _git(*args, timeout=60) -> str:
    r = subprocess.run(["git", *args], cwd=BASE_DIR, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def check_latest() -> dict | None:
    """Trả về {'version','url','notes'} nếu có bản mới hơn bản đang chạy, ngược lại None."""
    if GIT_SOURCE:  # chạy từ mã nguồn (VPS Linux): so với nhánh main trên GitHub
        _git("fetch", "--quiet", "origin", "main")
        n = int(_git("rev-list", "--count", "HEAD..origin/main") or 0)
        if n == 0:
            return None
        notes = _git("log", "--pretty=- %s", "HEAD..origin/main")
        return {"version": f"{n} thay đổi mới", "git": True, "notes": notes}
    req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json", "User-Agent": "dk-live-obs"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.load(r)
    tag = data.get("tag_name", "")
    asset = next((a for a in data.get("assets", []) if a["name"] == ASSET_NAME), None)
    log.debug(f"Bản mới nhất trên GitHub: {tag}, đang chạy: {VERSION}")
    if not asset or _ver(tag) <= _ver(VERSION):
        return None
    return {"version": tag, "url": asset["browser_download_url"], "notes": data.get("body") or "", "size": asset["size"]}


def download_and_restart(info: dict, progress: Callable[[int, int], None]) -> None:
    """Tải .exe mới cạnh .exe cũ, chạy 1 file .bat chờ app tắt -> thay file -> mở lại."""
    if not FROZEN:
        raise RuntimeError("Chỉ cập nhật được khi chạy bản .exe")
    exe = Path(sys.executable).resolve()
    new = exe.with_name(exe.stem + ".new.exe")
    req = urllib.request.Request(info["url"], headers={"User-Agent": "dk-live-obs"})
    with urllib.request.urlopen(req, timeout=60) as r, open(new, "wb") as f:
        total = int(r.headers.get("Content-Length") or info.get("size") or 0)
        done = 0
        while chunk := r.read(256 * 1024):
            f.write(chunk)
            done += len(chunk)
            progress(done, total)
    if total and new.stat().st_size != total:
        new.unlink(missing_ok=True)
        raise RuntimeError("Tải về bị thiếu, thử lại")
    log.info(f"Đã tải {info['version']}, đang thay file và khởi động lại...")

    bat = exe.with_name("_cap_nhat.bat")
    bat.write_text(
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        # Bản exe mới phải chạy như 1 tiến trình độc lập, không dùng thư mục tạm của bản cũ
        "set PYINSTALLER_RESET_ENVIRONMENT=1\r\n"
        "set _MEIPASS2=\r\n"
        "set /a n=0\r\n"
        ":retry\r\n"
        f'move /Y "{new}" "{exe}" >nul 2>&1 && goto ok\r\n'
        "set /a n+=1\r\n"
        "if %n% GEQ 60 goto fail\r\n"
        "timeout /t 1 /nobreak >nul\r\n"
        "goto retry\r\n"
        ":ok\r\n"
        f'start "" "{exe}"\r\n'
        'del "%~f0"\r\n'
        "exit\r\n"
        ":fail\r\n"
        f'start "" "{exe}"\r\n'
        "exit\r\n",
        encoding="utf-8",  # chcp 65001 -> đường dẫn có dấu tiếng Việt vẫn chạy
    )
    flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI_") and k != "_MEIPASS2"}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen(["cmd", "/c", str(bat)], creationflags=flags, close_fds=True, cwd=str(exe.parent), env=env)
    os._exit(0)


def git_update_and_restart() -> None:
    """Bản chạy từ mã nguồn: git pull + cài thư viện + khởi động lại chính nó."""
    log.info("Đang tải mã nguồn mới (git pull)...")
    _git("pull", "--ff-only", "origin", "main", timeout=120)
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(BASE_DIR / "requirements.txt")],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        log.warning(f"pip install lỗi (vẫn khởi động lại): {r.stderr.strip()[-500:]}")
    log.info("Đã cập nhật mã nguồn, đang khởi động lại...")
    os.execv(sys.executable, [sys.executable, *sys.argv])
