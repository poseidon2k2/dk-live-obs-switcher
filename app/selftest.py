"""Tự kiểm tra bản build: mở Chrome/Edge ẩn, dựng trang giả lập Trình quản lý LIVE, xem có bắt đúng SP ghim không."""
import json
import time

from .core import ProductMatcher, build_js, launch_browser, normalize
from .logsys import log
from .paths import BASE_DIR, EXAMPLE_CONFIG

ITEMS = [("Bột Cacao Việt Nam Nguyên Chất 250g", "89.000đ"), ("[Mua 2 tặng 1] Túi 350g Hạt Macca", "165.000đ"),
         ("Yến mạch cán mỏng/ cán vỡ 500g", "60.000đ")]


def _card(n, title, price, pinned):
    btn = '<button><span>Bỏ ghim</span></button>' if pinned else '<button><span>Ghim</span></button>'
    return (f'<div class="item"><div>{n}</div><div class="row"><img src="data:,"><div>'
            f'<div style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;width:120px">{title}</div>'
            f'<div>Lựa chọn yêu thích</div><div>{price} <s>99.000đ</s></div><div>Còn: 155,7K</div>{btn}</div></div>'
            f'<div>Lượt nhấp 993 | Thêm vào giỏ 50 | Số món bán 98</div></div>')


def _html(pin):
    return "".join(_card(i + 1, t, p, i == pin) for i, (t, p) in enumerate(ITEMS))


def run() -> int:
    from playwright.sync_api import sync_playwright

    cfg = json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    tk = dict(cfg["tiktok"], stable_ms=300, empty_stable_ms=800, poll_interval_ms=150)
    assert normalize("Đồng Hồ Nữ") == "dong ho nu"
    m = ProductMatcher(cfg["products"])
    got = []
    with sync_playwright() as pw:
        ctx = launch_browser(pw, tk, str(BASE_DIR / "_selftest_profile"), headless=True)
        ctx.expose_function("__pyPin", lambda t: got.append(t))
        ctx.expose_function("__pyStatus", lambda s: None)
        ctx.add_init_script(build_js(tk))
        page = ctx.new_page()
        page.set_content(_html(0))
        page.wait_for_timeout(1500)
        for pin in (2, -1):
            page.evaluate("h => document.body.innerHTML = h", _html(pin))
            page.wait_for_timeout(2000)
        ctx.close()
    log.info(f"Selftest nhận được: {got}")
    expect = [ITEMS[0][0], ITEMS[2][0], ""]
    targets = [(m.match(t) or {}).get("target") for t in got]
    ok = got == expect and targets[:2] == ["CACAO", "YM CÁN MỎNG"]
    log.info(f"SELFTEST {'OK' if ok else 'THẤT BẠI'}  targets={targets}")
    return 0 if ok else 1
