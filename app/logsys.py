"""Ghi log ra file logs/dklive.log (xoay vòng 2MB x 10 file) + đẩy lên giao diện."""
import logging
import logging.handlers
import queue
import sys
import threading

from .paths import LOG_DIR
from .version import VERSION

log = logging.getLogger("dklive")
gui_queue: "queue.Queue[str]" = queue.Queue()
LOG_FILE = LOG_DIR / "dklive.log"


class _QueueHandler(logging.Handler):
    def emit(self, record):
        try:
            gui_queue.put_nowait(self.format(record))
        except Exception:  # noqa: BLE001
            pass


def setup_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log.setLevel(logging.DEBUG)
    fmt_file = logging.Formatter("%(asctime)s %(levelname)-7s [%(threadName)s] %(message)s")
    fh = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=2_000_000, backupCount=10, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt_file)
    log.addHandler(fh)

    qh = _QueueHandler()
    qh.setLevel(logging.INFO)
    qh.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
    log.addHandler(qh)

    if sys.stderr is not None:  # bản .exe không có console
        sh = logging.StreamHandler()
        sh.setLevel(logging.INFO)
        sh.setFormatter(fmt_file)
        log.addHandler(sh)

    def excepthook(t, v, tb):
        log.critical("Lỗi không bắt được", exc_info=(t, v, tb))

    sys.excepthook = excepthook
    threading.excepthook = lambda a: log.critical(
        f"Lỗi trong luồng {a.thread.name if a.thread else '?'}",
        exc_info=(a.exc_type, a.exc_value, a.exc_traceback),
    )
    log.info(f"===== DK Live OBS v{VERSION} khởi động =====")
