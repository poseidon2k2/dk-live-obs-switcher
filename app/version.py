# File này được GitHub Actions ghi đè dòng VERSION khi build (VERSION = "1.0.<số lần build>")
VERSION = "0.0.0-dev"
REPO = "poseidon2k2/dk-live-obs-switcher"
ASSET_NAME = "DKLiveOBS.exe"

# Chạy từ mã nguồn có git (vd trên VPS Linux): phiên bản = 1.0.<số commit>-git
if VERSION.endswith("-dev"):
    import subprocess as _sp
    from pathlib import Path as _P

    _root = _P(__file__).resolve().parent.parent
    if (_root / ".git").exists():
        try:
            _n = _sp.run(["git", "rev-list", "--count", "HEAD"], cwd=_root, capture_output=True,
                         text=True, timeout=5).stdout.strip()
            if _n.isdigit():
                VERSION = f"1.0.{_n}-git"
        except Exception:  # noqa: BLE001
            pass
