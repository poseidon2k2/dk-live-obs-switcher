"""Giao diện tkinter: Điều khiển / Sản phẩm / Cài đặt."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import updater
from .core import ObsController, ProductMatcher, Watcher, make_diag_bundle
from . import chrome_restart
from .extension import DEFAULT_PORT, EXT_DIR, ExtensionReceiver, export_extension
from .logsys import LOG_DIR, gui_queue, log
from .paths import FROZEN, load_config, save_config
from .version import REPO, VERSION

GREEN, RED, GRAY, ORANGE = "#1a9c3c", "#d0342c", "#888888", "#e08a00"


def open_path(path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # noqa: S606
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def bg(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"DK Live OBS - tự đổi phông theo sản phẩm ghim  (v{VERSION})")
        self.geometry("1000x700")
        self.minsize(860, 560)
        self.report_callback_exception = lambda *a: log.error("Lỗi giao diện", exc_info=a)

        self.cfg = load_config()
        self.obs = ObsController(self.cfg["obs"])
        self.watcher: Watcher | None = None
        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.update_info: dict | None = None

        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Big.TButton", font=("Segoe UI", 11, "bold"), padding=8)
        style.configure("Status.TLabel", font=("Segoe UI", 10))
        style.configure("Pin.TLabel", font=("Segoe UI", 12, "bold"))

        self._build_header()
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.tab_ctrl = ttk.Frame(nb, padding=8)
        self.tab_prod = ttk.Frame(nb, padding=8)
        self.tab_set = ttk.Frame(nb, padding=8)
        nb.add(self.tab_ctrl, text="  Điều khiển  ")
        nb.add(self.tab_prod, text="  Sản phẩm & phông nền  ")
        nb.add(self.tab_set, text="  Cài đặt  ")
        self._build_control()
        self._build_products()
        self._build_settings()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self._pump)
        self.after(10_000, self._auto_reconnect)
        bg(self._connect_obs)
        bg(self._check_update, False)
        bg(self._export_ext)

    # ------------------------------------------------------------------ header
    def _build_header(self):
        h = ttk.Frame(self, padding=(8, 8, 8, 4))
        h.pack(fill="x")
        ttk.Label(h, text="DK Live OBS", font=("Segoe UI", 14, "bold")).pack(side="left")
        ttk.Label(h, text=f"  phiên bản {VERSION}", foreground=GRAY).pack(side="left")
        self.btn_update = ttk.Button(h, text="⟳ Cập nhật nhanh", command=self.on_update)
        self.btn_update.pack(side="right")
        self.lbl_update = ttk.Label(h, text="", foreground=GRAY)
        self.lbl_update.pack(side="right", padx=8)

    # ------------------------------------------------------------------ tab Điều khiển
    def _build_control(self):
        f = self.tab_ctrl
        st = ttk.LabelFrame(f, text="Trạng thái", padding=8)
        st.pack(fill="x")
        self.lbl_obs = self._status_row(st, 0, "OBS:", "Đang kết nối...", ORANGE)
        self.lbl_tt = self._status_row(st, 1, "TikTok:", "Chưa chạy", GRAY)
        self.lbl_page = self._status_row(st, 2, "Dò trang:", "-", GRAY)
        ttk.Label(st, text="Đang ghim:", style="Status.TLabel").grid(row=0, column=2, sticky="w", padx=(30, 6))
        self.lbl_pin = ttk.Label(st, text="-", style="Pin.TLabel", wraplength=420)
        self.lbl_pin.grid(row=0, column=3, sticky="w")
        ttk.Label(st, text="Phông đang bật:", style="Status.TLabel").grid(row=1, column=2, sticky="w", padx=(30, 6))
        self.lbl_target = ttk.Label(st, text="-", style="Pin.TLabel", foreground=GREEN)
        self.lbl_target.grid(row=1, column=3, sticky="w")
        st.columnconfigure(3, weight=1)

        bar = ttk.Frame(f, padding=(0, 8))
        bar.pack(fill="x")
        self.btn_start = ttk.Button(bar, text="▶  BẮT ĐẦU THEO DÕI", style="Big.TButton", command=self.on_start)
        self.btn_start.pack(side="left")
        self.btn_stop = ttk.Button(bar, text="■  Dừng", style="Big.TButton", command=self.on_stop, state="disabled")
        self.btn_stop.pack(side="left", padx=6)
        ttk.Button(bar, text="Kết nối lại OBS", command=lambda: bg(self._connect_obs)).pack(side="left", padx=6)
        ttk.Button(bar, text="Mở thư mục log", command=lambda: open_path(LOG_DIR)).pack(side="right")
        ttk.Button(bar, text="Cài tiện ích Chrome", command=self.on_install_ext).pack(side="right", padx=6)
        ttk.Button(bar, text="Tạo gói chẩn đoán", command=self.on_diag).pack(side="right", padx=6)

        self.manual = ttk.LabelFrame(f, text="Đổi phông bằng tay (dự phòng)", padding=8)
        self.manual.pack(fill="x")
        self._render_manual()

        lf = ttk.LabelFrame(f, text="Nhật ký", padding=4)
        lf.pack(fill="both", expand=True, pady=(8, 0))
        self.txt_log = ScrolledText(lf, height=10, font=("Consolas", 9), state="disabled", wrap="word")
        self.txt_log.pack(fill="both", expand=True)
        for tag, color in [("warn", ORANGE), ("err", RED), ("ok", GREEN)]:
            self.txt_log.tag_configure(tag, foreground=color)

    def _status_row(self, parent, row, label, text, color):
        ttk.Label(parent, text=label, style="Status.TLabel").grid(row=row, column=0, sticky="w", padx=(0, 6))
        lbl = ttk.Label(parent, text="● " + text, foreground=color, style="Status.TLabel")
        lbl.grid(row=row, column=1, sticky="w")
        return lbl

    def _set(self, lbl, text, color):
        lbl.configure(text="● " + text, foreground=color)

    def _render_manual(self):
        for w in self.manual.winfo_children():
            w.destroy()
        items = [(p.get("name") or p["target"], p["target"]) for p in self.cfg["products"]]
        if self.cfg.get("default_target"):
            items.append(("Mặc định", self.cfg["default_target"]))
        if not items:
            ttk.Label(self.manual, text="Chưa có sản phẩm. Vào tab Sản phẩm để thêm.").pack()
        for i, (name, target) in enumerate(items):
            ttk.Button(self.manual, text=name, width=18, command=lambda t=target: self.manual_switch(t)).grid(
                row=i // 6, column=i % 6, padx=3, pady=3, sticky="ew")

    def _all_targets(self):
        t = [p["target"] for p in self.cfg["products"]]
        return t + ([self.cfg["default_target"]] if self.cfg.get("default_target") else [])

    def manual_switch(self, target):
        log.info(f"Đổi tay: {target}")

        def run():
            try:
                ok = self.obs.show(target, self._all_targets(), force=True)
                self.events.put(("obs", True))
                self.events.put(("target", target if ok else "LỖI"))
            except Exception as e:  # noqa: BLE001
                log.error(f"Không đổi được phông: {e}")
                self.events.put(("obs", False))

        bg(run)

    # ------------------------------------------------------------------ tab Sản phẩm
    def _build_products(self):
        f = self.tab_prod
        top = ttk.Frame(f)
        top.pack(fill="both", expand=True)
        cols = ("name", "target", "keywords")
        self.tree = ttk.Treeview(top, columns=cols, show="headings", height=12, selectmode="browse")
        for c, t, w in [("name", "Tên sản phẩm", 200), ("target", "Nguồn (phông) trong OBS", 220),
                        ("keywords", "Từ khóa (có trong tên SP trên TikTok)", 380)]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(top, orient="vertical", command=self.tree.yview)
        sb.pack(side="left", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self._on_select_product)
        side = ttk.Frame(top, padding=(8, 0))
        side.pack(side="left", fill="y")
        ttk.Button(side, text="▲ Lên", command=lambda: self._move(-1)).pack(fill="x")
        ttk.Button(side, text="▼ Xuống", command=lambda: self._move(1)).pack(fill="x", pady=4)
        ttk.Button(side, text="Xóa", command=self._delete_product).pack(fill="x", pady=(16, 0))

        form = ttk.LabelFrame(f, text="Thêm / sửa sản phẩm", padding=8)
        form.pack(fill="x", pady=8)
        self.v_name, self.v_target, self.v_kw = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Label(form, text="Tên:").grid(row=0, column=0, sticky="w")
        ttk.Entry(form, textvariable=self.v_name, width=28).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(form, text="Nguồn OBS:").grid(row=0, column=2, sticky="w", padx=(12, 0))
        self.cb_target = ttk.Combobox(form, textvariable=self.v_target, width=30)
        self.cb_target.grid(row=0, column=3, sticky="w", padx=4)
        ttk.Button(form, text="Lấy nguồn từ OBS", command=lambda: bg(self._load_sources)).grid(row=0, column=4, padx=4)
        ttk.Label(form, text="Từ khóa:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(form, textvariable=self.v_kw, width=80).grid(row=1, column=1, columnspan=4, sticky="we", padx=4, pady=(6, 0))
        ttk.Label(form, text="Nhiều từ khóa cách nhau bằng dấu phẩy. Không cần dấu, không phân biệt hoa thường. "
                             "Ví dụ: cacao, bot ca cao", foreground=GRAY).grid(row=2, column=1, columnspan=4, sticky="w", padx=4)
        btns = ttk.Frame(form)
        btns.grid(row=3, column=1, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Button(btns, text="+ Thêm mới", command=self._add_product).pack(side="left", padx=4)
        ttk.Button(btns, text="✓ Cập nhật dòng đang chọn", command=self._update_product).pack(side="left", padx=4)

        bottom = ttk.Frame(f)
        bottom.pack(fill="x")
        ttk.Label(bottom, text="Phông khi bỏ ghim hết:").pack(side="left")
        self.v_default = tk.StringVar(value=self.cfg.get("default_target", ""))
        self.cb_default = ttk.Combobox(bottom, textvariable=self.v_default, width=26)
        self.cb_default.pack(side="left", padx=4)
        ttk.Label(bottom, text="(để trống = giữ nguyên)", foreground=GRAY).pack(side="left")
        ttk.Button(bottom, text="💾  LƯU SẢN PHẨM", style="Big.TButton", command=self._save_products).pack(side="right")

        test = ttk.LabelFrame(f, text="Thử từ khóa: dán tên sản phẩm trên TikTok vào đây", padding=8)
        test.pack(fill="x", pady=(8, 0))
        self.v_test = tk.StringVar()
        e = ttk.Entry(test, textvariable=self.v_test, width=70)
        e.pack(side="left", fill="x", expand=True)
        self.lbl_test = ttk.Label(test, text="", width=30)
        self.lbl_test.pack(side="left", padx=8)
        self.v_test.trace_add("write", lambda *_: self._test_kw())
        self._fill_tree()

    def _rows(self) -> list[dict]:
        out = []
        for iid in self.tree.get_children():
            name, target, kws = self.tree.item(iid, "values")
            out.append({"name": name, "target": target,
                        "keywords": [k.strip() for k in str(kws).split(",") if k.strip()]})
        return out

    def _fill_tree(self):
        self.tree.delete(*self.tree.get_children())
        for p in self.cfg["products"]:
            self.tree.insert("", "end", values=(p.get("name", ""), p["target"], ", ".join(p.get("keywords", []))))

    def _on_select_product(self, _=None):
        sel = self.tree.selection()
        if sel:
            n, t, k = self.tree.item(sel[0], "values")
            self.v_name.set(n), self.v_target.set(t), self.v_kw.set(k)

    def _form_values(self):
        t = self.v_target.get().strip()
        if not t or not self.v_kw.get().strip():
            messagebox.showwarning("Thiếu thông tin", "Cần chọn Nguồn OBS và nhập ít nhất 1 từ khóa.")
            return None
        return (self.v_name.get().strip() or t, t, self.v_kw.get().strip())

    def _add_product(self):
        v = self._form_values()
        if v:
            self.tree.insert("", "end", values=v)

    def _update_product(self):
        sel = self.tree.selection()
        v = self._form_values()
        if sel and v:
            self.tree.item(sel[0], values=v)

    def _delete_product(self):
        sel = self.tree.selection()
        if sel and messagebox.askyesno("Xóa", "Xóa sản phẩm đang chọn?"):
            self.tree.delete(sel[0])

    def _move(self, d):
        sel = self.tree.selection()
        if sel:
            self.tree.move(sel[0], "", self.tree.index(sel[0]) + d)

    def _test_kw(self):
        p = ProductMatcher(self._rows()).match(self.v_test.get())
        if not self.v_test.get().strip():
            self.lbl_test.configure(text="")
        elif p:
            self.lbl_test.configure(text=f"→ {p['target']}", foreground=GREEN)
        else:
            self.lbl_test.configure(text="→ không khớp", foreground=RED)

    def _save_products(self):
        self.cfg["products"] = self._rows()
        self.cfg["default_target"] = self.v_default.get().strip()
        save_config(self.cfg)
        if self.watcher:  # áp dụng ngay, không cần dừng
            self.watcher.matcher = ProductMatcher(self.cfg["products"])
        self._render_manual()
        log.info(f"Đã lưu {len(self.cfg['products'])} sản phẩm.")
        messagebox.showinfo("Đã lưu", "Đã lưu và áp dụng ngay.")

    def _load_sources(self):
        try:
            names = self.obs.list_sources()
            self.events.put(("sources", names))
            log.info(f"Lấy được {len(names)} nguồn từ scene '{self.obs.scene}'.")
        except Exception as e:  # noqa: BLE001
            log.error(f"Không lấy được nguồn từ OBS: {e}")

    # ------------------------------------------------------------------ tab Cài đặt
    def _build_settings(self):
        f = self.tab_set
        o, t = self.cfg["obs"], self.cfg["tiktok"]
        self.s = {
            "host": tk.StringVar(value=o.get("host", "localhost")),
            "port": tk.StringVar(value=str(o.get("port", 4455))),
            "password": tk.StringVar(value=o.get("password", "")),
            "scene": tk.StringVar(value=o.get("scene", "")),
            "mode": tk.StringVar(value=o.get("mode", "source")),
            "url": tk.StringVar(value=t.get("url", "")),
            "browser": tk.StringVar(value=t.get("browser", "chrome")),
            "stable_ms": tk.StringVar(value=str(t.get("stable_ms", 800))),
            "empty_stable_ms": tk.StringVar(value=str(t.get("empty_stable_ms", 5000))),
            "source": tk.StringVar(value=t.get("source", "extension")),
            "ext_port": tk.StringVar(value=str(t.get("extension_port", DEFAULT_PORT))),
            "restart_sec": tk.StringVar(value=str(t.get("auto_restart_sec", chrome_restart.DEFAULT_AFTER))),
        }
        lf = ttk.LabelFrame(f, text="OBS  (OBS → Công cụ → WebSocket Server Settings → Show Connect Info)", padding=10)
        lf.pack(fill="x")
        self._field(lf, 0, "Máy (host):", "host", hint="localhost nếu OBS chạy cùng máy")
        self._field(lf, 1, "Cổng (port):", "port")
        self._field(lf, 2, "Mật khẩu:", "password", show="•")
        ttk.Label(lf, text="Scene:").grid(row=3, column=0, sticky="w", pady=3)
        self.cb_scene = ttk.Combobox(lf, textvariable=self.s["scene"], width=40)
        self.cb_scene.grid(row=3, column=1, sticky="w", padx=4)
        ttk.Button(lf, text="Lấy danh sách scene", command=lambda: bg(self._load_scenes)).grid(row=3, column=2, sticky="w")
        ttk.Label(lf, text="Cách đổi:").grid(row=4, column=0, sticky="w", pady=3)
        m = ttk.Frame(lf)
        m.grid(row=4, column=1, columnspan=2, sticky="w")
        ttk.Radiobutton(m, text="Bật/tắt nguồn (con mắt)", value="source", variable=self.s["mode"]).pack(side="left")
        ttk.Radiobutton(m, text="Đổi scene", value="scene", variable=self.s["mode"]).pack(side="left", padx=10)
        self.v_studio = tk.BooleanVar(value=o.get("studio_transition", True))
        ttk.Checkbutton(lf, text="Chế độ Studio: tự bấm 'Chuyển cảnh' sau khi đổi phông (để phông lên Chương trình)",
                        variable=self.v_studio).grid(row=5, column=1, columnspan=2, sticky="w", padx=4, pady=(4, 0))

        lf2 = ttk.LabelFrame(f, text="TikTok", padding=10)
        lf2.pack(fill="x", pady=8)
        ttk.Label(lf2, text="Cách theo dõi:").grid(row=0, column=0, sticky="w", pady=3)
        src = ttk.Frame(lf2)
        src.grid(row=0, column=1, columnspan=2, sticky="w")
        ttk.Radiobutton(src, text="Tiện ích Chrome (dùng Chrome đang đăng nhập sẵn)", value="extension",
                        variable=self.s["source"]).pack(anchor="w")
        ttk.Radiobutton(src, text="Cửa sổ Chrome riêng của tool (phải đăng nhập trong cửa sổ đó)", value="browser",
                        variable=self.s["source"]).pack(anchor="w")
        self._field(lf2, 1, "Cổng tiện ích:", "ext_port", width=10, hint="để mặc định 8765")
        self._field(lf2, 2, "Trang theo dõi:", "url", width=70)
        ttk.Label(lf2, text="Trình duyệt:").grid(row=3, column=0, sticky="w", pady=3)
        ttk.Combobox(lf2, textvariable=self.s["browser"], values=["chrome", "msedge"], width=12,
                     state="readonly").grid(row=3, column=1, sticky="w", padx=4)
        self._field(lf2, 4, "Chờ ổn định (ms):", "stable_ms", hint="tăng lên 1500 nếu phông bị nháy")
        self._field(lf2, 5, "Chờ khi bỏ ghim (ms):", "empty_stable_ms")
        ttk.Label(lf2, text="(Trang theo dõi, Trình duyệt, Xóa đăng nhập: chỉ dùng cho Cửa sổ Chrome riêng)",
                  foreground=GRAY).grid(row=6, column=1, columnspan=2, sticky="w", padx=4)
        ttk.Button(lf2, text="Xóa đăng nhập TikTok (đăng nhập lại từ đầu)", command=self._reset_profile).grid(
            row=7, column=1, sticky="w", padx=4, pady=(8, 0))
        self.v_restart = tk.BooleanVar(value=t.get("auto_restart_chrome", True))
        if chrome_restart.supported():   # chỉ trên VPS
            ttk.Checkbutton(lf2, text="Tự tắt và mở lại Chrome khi tiện ích mất tín hiệu",
                            variable=self.v_restart).grid(row=8, column=1, columnspan=2, sticky="w", padx=4, pady=(8, 0))
            self._field(lf2, 9, "Mở lại sau (giây):", "restart_sec", width=10,
                        hint=f"mặc định {chrome_restart.DEFAULT_AFTER}, ít nhất {chrome_restart.MIN_AFTER}")

        ttk.Button(f, text="💾  LƯU CÀI ĐẶT", style="Big.TButton", command=self._save_settings).pack(anchor="e")
        ttk.Label(f, text=f"Thư mục dữ liệu: {LOG_DIR.parent}\nKho cập nhật: github.com/{REPO}",
                  foreground=GRAY).pack(anchor="w", pady=(12, 0))

    def _field(self, parent, row, label, key, show=None, width=40, hint=""):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(parent, textvariable=self.s[key], width=width, show=show or "").grid(row=row, column=1, sticky="w", padx=4)
        if hint:
            ttk.Label(parent, text=hint, foreground=GRAY).grid(row=row, column=2, sticky="w")

    def _load_scenes(self):
        try:
            names = self.obs.list_scenes()
            self.events.put(("scenes", names))
        except Exception as e:  # noqa: BLE001
            log.error(f"Không lấy được danh sách scene: {e}")

    def _reset_profile(self):
        if self.watcher:
            messagebox.showwarning("Đang chạy", "Bấm Dừng ở tab Điều khiển trước, rồi mới xóa đăng nhập.")
            return
        prof = LOG_DIR.parent / self.cfg["tiktok"].get("profile_dir", "chrome_profile")
        if not messagebox.askyesno("Xóa đăng nhập", "Xóa toàn bộ cookie / đăng nhập TikTok trong trình duyệt của tool?\n"
                                   "Lần Bắt đầu theo dõi tới sẽ phải đăng nhập lại.\n"
                                   "(Không ảnh hưởng Chrome thường của bạn.)"):
            return
        import shutil
        try:
            shutil.rmtree(prof)
            log.info(f"Đã xóa dữ liệu đăng nhập: {prof}")
            messagebox.showinfo("Xong", "Đã xóa. Bấm Bắt đầu theo dõi để đăng nhập lại.")
        except FileNotFoundError:
            messagebox.showinfo("Xong", "Chưa có dữ liệu đăng nhập nào.")
        except Exception as e:  # noqa: BLE001
            log.error(f"Không xóa được {prof}: {e}")
            messagebox.showwarning("Lỗi", f"Không xóa được (trình duyệt còn mở?):\n{e}")

    def _save_settings(self):
        try:
            port = int(self.s["port"].get())
            stable, empty = int(self.s["stable_ms"].get()), int(self.s["empty_stable_ms"].get())
            ext_port = int(self.s["ext_port"].get())
            restart_sec = max(chrome_restart.MIN_AFTER, int(self.s["restart_sec"].get()))
        except ValueError:
            messagebox.showwarning("Sai giá trị", "Cổng và thời gian chờ phải là số.")
            return
        o, t = self.cfg["obs"], self.cfg["tiktok"]
        o.update(host=self.s["host"].get().strip(), port=port, password=self.s["password"].get(),
                 scene=self.s["scene"].get().strip(), mode=self.s["mode"].get(),
                 studio_transition=bool(self.v_studio.get()))
        t.update(url=self.s["url"].get().strip(), browser=self.s["browser"].get(),
                 stable_ms=stable, empty_stable_ms=empty, source=self.s["source"].get(), extension_port=ext_port,
                 auto_restart_chrome=bool(self.v_restart.get()), auto_restart_sec=restart_sec)
        save_config(self.cfg)
        bg(self._export_ext)
        log.info("Đã lưu cài đặt.")
        self.obs.disconnect()
        self.obs.scene, self.obs.mode, self.obs.current = o["scene"], o["mode"], None
        bg(self._connect_obs_then_scenes)
        msg = "Đã lưu. Đang kết nối lại OBS."
        if self.watcher:
            msg += "\nThay đổi phần TikTok sẽ có hiệu lực sau khi Dừng rồi Bắt đầu lại."
        messagebox.showinfo("Đã lưu", msg)

    # ------------------------------------------------------------------ hành động
    def _connect_obs(self, quiet: bool = False):
        if getattr(self, "_obs_connecting", False):
            return
        self._obs_connecting = True
        if not quiet:
            self.events.put(("obs_state", ("Đang kết nối...", ORANGE)))
        try:
            self.obs.connect()
            self._obs_err = None
            self.events.put(("obs_state", (f"Đã kết nối  •  scene: {self.obs.scene}", GREEN)))
            self._load_sources()
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if msg != getattr(self, "_obs_err", None) or not quiet:
                log.error(f"Không kết nối được OBS: {msg}  (tool tự thử lại mỗi 10 giây)")
            else:
                log.debug(f"Tự kết nối lại OBS chưa được: {msg[:80]}")
            self._obs_err = msg
            self.events.put(("obs_state", ("Chưa kết nối  •  tự thử lại mỗi 10 giây", RED)))
        finally:
            self._obs_connecting = False

    def _obs_health(self):
        """Chạy nền mỗi 10 giây: chưa kết nối -> thử kết nối; đang kết nối -> kiểm tra OBS còn sống."""
        if self.obs.client is None:
            self._connect_obs(quiet=True)
            return
        try:
            with self.obs.lock:
                self.obs.client.get_version()
        except Exception as e:  # noqa: BLE001
            log.warning(f"Mất kết nối OBS ({e!r}). OBS bị tắt? Tool sẽ tự kết nối lại khi OBS mở.")
            self.obs.disconnect()
            self._obs_err = None
            self.events.put(("obs_state", ("Mất kết nối  •  tự thử lại mỗi 10 giây", RED)))

    def _auto_reconnect(self):
        if not getattr(self, "_obs_connecting", False):
            bg(self._obs_health)
        self.after(10_000, self._auto_reconnect)

    def _connect_obs_then_scenes(self):
        self._connect_obs()
        if self.obs.client is not None:
            self._load_scenes()

    def on_start(self):
        if self.watcher:
            return
        cb = lambda k, v: self.events.put((k, v))  # noqa: E731
        if self.cfg["tiktok"].get("source", "extension") == "extension":
            self._export_ext()
            self.watcher = ExtensionReceiver(self.cfg, self.obs, cb)
        else:
            self.watcher = Watcher(self.cfg, self.obs, cb)
        self.watcher.start()
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")

    def _export_ext(self):
        try:
            return export_extension(int(self.cfg["tiktok"].get("extension_port", DEFAULT_PORT)))
        except Exception as e:  # noqa: BLE001
            log.error(f"Không tạo được thư mục tiện ích: {e}")
            return None

    def on_install_ext(self):
        path = self._export_ext()
        if not path:
            return
        open_path(path)
        try:
            self.clipboard_clear()
            self.clipboard_append(path)
        except Exception:  # noqa: BLE001
            pass
        messagebox.showinfo(
            "Cài tiện ích Chrome (làm 1 lần)",
            "1. Mở Chrome đang đăng nhập TikTok Shop, gõ vào thanh địa chỉ:  chrome://extensions\n"
            "2. Bật 'Chế độ dành cho nhà phát triển' (Developer mode) ở góc trên bên phải.\n"
            "3. Bấm 'Tải tiện ích đã giải nén' (Load unpacked), chọn thư mục:\n"
            f"    {path}\n"
            "    (đường dẫn đã được copy sẵn, dán vào ô địa chỉ của hộp chọn thư mục)\n"
            "4. Mở / tải lại tab Trình quản lý LIVE.\n"
            "5. Quay lại tool, bấm BẮT ĐẦU THEO DÕI.\n\n"
            "Không xóa hay di chuyển thư mục chrome_extension. Khi tool cập nhật, tiện ích tự nạp bản mới.")

    def on_stop(self):
        self._page_status = None
        self._set(self.lbl_page, "-", GRAY)
        if self.watcher:
            self.watcher.stop()
            self.watcher = None
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")

    def on_diag(self):
        def done(path):
            self.events.put(("diag_done", path))

        if self.watcher and self.watcher.is_alive():
            log.info("Đang tạo gói chẩn đoán (chụp trang TikTok)...")
            self.watcher.request_diag(done)
        else:
            bg(lambda: done(make_diag_bundle(self.cfg)))

    def _check_update(self, manual: bool):
        try:
            info = updater.check_latest()
        except Exception as e:  # noqa: BLE001
            log.warning(f"Không kiểm tra được bản cập nhật: {e}")
            if manual:
                self.events.put(("msg", ("Lỗi", f"Không kiểm tra được bản cập nhật:\n{e}")))
            return
        self.events.put(("update_info", (info, manual)))

    def on_update(self):
        if not self.update_info:
            self.lbl_update.configure(text="Đang kiểm tra...", foreground=GRAY)
            bg(self._check_update, True)
            return
        info = self.update_info
        if info.get("git"):
            if not messagebox.askyesno("Cập nhật nhanh", f"Có {info['version']} trên GitHub:\n\n{info['notes'][:600]}\n\n"
                                       "Tool sẽ tải mã nguồn mới và tự mở lại."):
                return
            self.on_stop()
            self.btn_update.configure(state="disabled")

            def run_git():
                try:
                    updater.git_update_and_restart()
                except Exception as e:  # noqa: BLE001
                    log.exception(f"Cập nhật lỗi: {e}")
                    self.events.put(("msg", ("Cập nhật lỗi", str(e))))
                    self.events.put(("update_failed", None))

            bg(run_git)
            return
        if not FROZEN:
            messagebox.showinfo("Cập nhật", f"Có bản {info['version']}, nhưng đang chạy từ mã nguồn: hãy git pull.")
            return
        notes = info["notes"][:600]
        if not messagebox.askyesno("Cập nhật nhanh", f"Cập nhật lên {info['version']}?\n\n{notes}\n\n"
                                   "Tool sẽ đóng trình duyệt, tải bản mới và tự mở lại."):
            return
        self.on_stop()
        self.btn_update.configure(state="disabled")

        def run():
            try:
                updater.download_and_restart(
                    info, lambda d, t: self.events.put(("update_progress", (d, t))))
            except Exception as e:  # noqa: BLE001
                log.exception(f"Cập nhật lỗi: {e}")
                self.events.put(("msg", ("Cập nhật lỗi", str(e))))
                self.events.put(("update_failed", None))

        bg(run)

    def on_close(self):
        if self.watcher and not messagebox.askyesno("Thoát", "Tool đang theo dõi live. Thoát hẳn?"):
            return
        self.on_stop()
        log.info("Thoát.")
        self.after(300, self.destroy)

    # ------------------------------------------------------------------ vòng nhận sự kiện
    def _pump(self):
        try:
            while True:
                line = gui_queue.get_nowait()
                tag = "err" if " ERROR " in line or "Lỗi" in line or "KHÔNG" in line else \
                      "ok" if "ĐÃ BẬT" in line else "warn" if "Không" in line else None
                self.txt_log.configure(state="normal")
                self.txt_log.insert("end", line + "\n", tag or ())
                if int(self.txt_log.index("end-1c").split(".")[0]) > 2000:
                    self.txt_log.delete("1.0", "500.0")
                self.txt_log.see("end")
                self.txt_log.configure(state="disabled")
        except queue.Empty:
            pass
        try:
            while True:
                self._handle(*self.events.get_nowait())
        except queue.Empty:
            pass
        now = time.time()
        if now - getattr(self, "_last_age_refresh", 0) >= 1:
            self._last_age_refresh = now
            self._refresh_page_status()
        self.after(150, self._pump)

    def _refresh_page_status(self):
        """Dò trang: trạng thái + tín hiệu cuối cách đây bao lâu (để biết tiện ích/trang còn sống)."""
        s, at = getattr(self, "_page_status", None), getattr(self, "_page_status_at", 0)
        if not self.watcher or not s:
            return
        age = int(time.time() - at)
        if age >= 60:
            self._set(self.lbl_page, f"MẤT TÍN HIỆU {age}s — tab Trình quản lý LIVE còn mở? thử F5 tab đó", RED)
        elif age >= 15:
            self._set(self.lbl_page, f"{s}  •  tín hiệu cuối {age}s trước", ORANGE)
        else:
            ok = "nut_bo_ghim=0" not in s
            self._set(self.lbl_page, f"{s}  •  {age}s trước", GREEN if ok else ORANGE)

    def _handle(self, kind, v):
        if kind == "obs_state":
            self._set(self.lbl_obs, *v)
        elif kind == "obs":
            if not v:
                self._set(self.lbl_obs, "Mất kết nối", RED)
        elif kind == "tiktok":
            color = GREEN if v in ("Đang theo dõi", "Đang nhận từ tiện ích") else GRAY if v == "Đã dừng" \
                else RED if v.startswith(("Lỗi", "Mất")) else ORANGE
            self._set(self.lbl_tt, v, color)
            if v == "Đã dừng" and not self.watcher:
                self.btn_start.configure(state="normal")
        elif kind == "page_status":
            self._page_status = v
            self._page_status_at = time.time()
            self._refresh_page_status()
        elif kind == "pin":
            self.lbl_pin.configure(text=v or "(không ghim sản phẩm nào)")
        elif kind == "target":
            self.lbl_target.configure(text=v, foreground=RED if v in ("LỖI", "(không khớp)") else GREEN)
        elif kind == "sources":
            self.cb_target.configure(values=v)
            self.cb_default.configure(values=[""] + v)
        elif kind == "scenes":
            self.cb_scene.configure(values=v)
        elif kind == "diag_done":
            messagebox.showinfo("Gói chẩn đoán", f"Đã tạo:\n{v}\n\nGửi file .zip này cho người sửa tool.")
            open_path(LOG_DIR)
        elif kind == "msg":
            messagebox.showwarning(*v)
        elif kind == "update_info":
            info, manual = v
            self.update_info = info
            if info:
                self.lbl_update.configure(text=f"Có bản mới {info['version']}!", foreground=RED)
                self.btn_update.configure(text=f"⟳ Cập nhật lên {info['version']}")
                if manual:
                    self.on_update()
            else:
                self.lbl_update.configure(text="Đang dùng bản mới nhất", foreground=GREEN)
                if manual:
                    messagebox.showinfo("Cập nhật", f"Đang dùng bản mới nhất (v{VERSION}).")
        elif kind == "update_progress":
            d, t = v
            pct = f"{d * 100 // t}%" if t else f"{d // 1_000_000} MB"
            self.lbl_update.configure(text=f"Đang tải bản mới... {pct}", foreground=ORANGE)
        elif kind == "update_failed":
            self.btn_update.configure(state="normal")
            self.lbl_update.configure(text="Cập nhật lỗi", foreground=RED)


def run_gui():
    App().mainloop()
