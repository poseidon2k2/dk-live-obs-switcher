"""DK Live OBS: tự đổi phông nền OBS theo sản phẩm đang ghim trên TikTok Shop LIVE."""
import sys

from app.logsys import log, setup_logging


def main() -> int:
    setup_logging()
    if "--selftest" in sys.argv:
        from app.selftest import run
        try:
            return run()
        except Exception:  # noqa: BLE001
            log.exception("SELFTEST lỗi")
            return 2
    if "--version" in sys.argv:
        from app.version import VERSION
        log.info(VERSION)
        return 0
    from app.gui import run_gui
    run_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
