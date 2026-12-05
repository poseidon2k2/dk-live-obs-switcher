"""Đường dẫn: khi chạy bản .exe thì mọi dữ liệu (config, log, profile Chrome) nằm cạnh file .exe."""
import json
import shutil
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
BASE_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))

CONFIG_PATH = BASE_DIR / "config.json"
LOG_DIR = BASE_DIR / "logs"
EXAMPLE_CONFIG = RESOURCE_DIR / "config.example.json"


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        shutil.copyfile(EXAMPLE_CONFIG, CONFIG_PATH)
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def save_config(cfg: dict) -> None:
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CONFIG_PATH)
