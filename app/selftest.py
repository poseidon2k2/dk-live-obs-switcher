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


def _overlay(n):
    """Thẻ SP ghim nổi trên video (giống trang thật) - dùng khi SP ghim bị cuộn khuất khỏi danh sách."""
    if n is None:
        return '<div><div id="live-stream-video-container"><video></video></div></div>'
    t, p = ITEMS[n]
    video = '<div><div id="live-stream-video-container"><video></video></div></div>' if n == 0 else ''
    return ('<div>' + video +
            '<div class="absolute"><div class="animate-expand"><img src="data:,"><span>' + str(n + 1) + '</span>'
            '<div class="whitespace-nowrap overflow-ellipsis"><span>' + t + '</span></div>'
            '<span>Hot deals</span><div>Auto re-pin effective</div><span>' + p + '</span></div></div></div>')


def _html(pin, overlay=None):
    return _overlay(overlay) + "".join(_card(i + 1, t, p, i == pin) for i, (t, p) in enumerate(ITEMS))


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
        for pin, ov in ((2, None), (-1, 0), (-1, None), (-1, 2), (-1, None)):
            page.evaluate("h => document.body.innerHTML = h", _html(pin, ov))
            page.wait_for_timeout(2000)
        ctx.close()
    log.info(f"Selftest nhận được: {got}")
    ext_ok = _test_extension_receiver(cfg)
    expect = [ITEMS[0][0], ITEMS[2][0], ITEMS[0][0], "", ITEMS[2][0], ""]
    targets = [(m.match(t) or {}).get("target") for t in got]
    ok = got == expect and targets == ["CACAO", "YM CÁN MỎNG", "CACAO", None, "YM CÁN MỎNG", None] and ext_ok
    log.info(f"SELFTEST {'OK' if ok else 'THẤT BẠI'}  targets={targets}")
    return 0 if ok else 1


def _test_extension_receiver(cfg: dict) -> bool:
    """Giả lập tiện ích gửi tín hiệu qua HTTP -> tool phải đổi đúng phông."""
    import urllib.request

    from .extension import EXT_DIR, ExtensionReceiver, export_extension

    class FakeObs:
        def __init__(self):
            self.calls = []

        def show(self, target, all_targets, force=False):
            self.calls.append(target)
            return True

    port = 8799
    path = export_extension(port)
    manifest = json.loads((EXT_DIR / "manifest.json").read_text(encoding="utf-8"))
    files_ok = all((EXT_DIR / f).exists() for f in ["background.js", "content.js", "watcher.js", "icon128.png"])
    bg_ok = f"const DK_PORT = {port};" in (EXT_DIR / "background.js").read_text(encoding="utf-8")
    c = json.loads(json.dumps(cfg))
    c["tiktok"].update(extension_port=port, stable_ms=200, empty_stable_ms=300)
    fake = FakeObs()
    rx = ExtensionReceiver(c, fake, lambda k, v: None)
    rx.start()
    time.sleep(0.5)

    def post(body, header=True):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/event", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **({"X-DK": "1"} if header else {})})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            return {"error": str(e)}

    blocked = "error" in post({"type": "pin", "text": ITEMS[1][0], "tab": 1}, header=False)
    r = post({"type": "pin", "text": ITEMS[0][0], "tab": 1, "ext": "x"})
    time.sleep(0.6)
    post({"type": "status", "status": "nut_bo_ghim=1", "text": ITEMS[2][0], "tab": 1})
    time.sleep(0.6)
    rx.stop()
    time.sleep(1.5)
    ok = (fake.calls == ["CACAO", "YM CÁN MỎNG"] and blocked and r.get("app") == "dklive"
          and files_ok and bg_ok and manifest.get("manifest_version") == 3)
    log.info(f"Selftest tiện ích: calls={fake.calls} chan_trang_la={blocked} manifest_v={manifest.get('version')} "
             f"files={files_ok} port={bg_ok} -> {'OK' if ok else 'THẤT BẠI'}  ({path})")
    return ok
