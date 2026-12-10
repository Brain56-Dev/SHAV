#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""shav-gui 1.0 — лёгкий GTK3-интерфейс shav.

Только GTK3/PyGObject и stdlib. Вся работа с системой — через CLI `shav`,
поэтому GUI не дублирует логику ядер и работает с любым установленным ядром.

Запуск:  shav gui  ·  shav-gui  ·  python3 gui/shav_gui.py
Флаги:   --version  --smoke  --shots DIR
"""

import base64
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

VERSION = "1.3"
APP_ID = "org.shav.Gui"
UI_FONT = '"Inter", "Cantarell", "Noto Sans", sans-serif'

try:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango
except Exception as exc:  # pragma: no cover - зависит от системы
    sys.stderr.write(
        "shav-gui: нужен GTK3 и PyGObject.\n"
        "  Debian/Ubuntu: sudo apt install python3-gi gir1.2-gtk-3.0\n"
        "  Arch Linux:    sudo pacman -S python-gobject gtk3\n"
        f"  Ошибка: {exc}\n"
    )
    sys.exit(2)


HOME = Path(os.path.expanduser("~"))


def _path_env(name: str, default: Path) -> Path:
    return Path(os.environ.get(name) or str(default)).expanduser()


CONF = _path_env("SHAV_CONF", HOME / ".config" / "shav" / "shav.conf")
DB_DIR = _path_env("SHAV_DB", HOME / ".local" / "share" / "shav" / "db")
DB_FILE = DB_DIR / "signatures.db"
STATE = _path_env("SHAV_STATE", HOME / ".local" / "state" / "shav")
LOGFILE = STATE / "logs" / "scan.jsonl"


def find_shav() -> str:
    env = os.environ.get("SHAV_BIN")
    if env and os.access(env, os.X_OK):
        return env
    local = Path(__file__).resolve().parent.parent / "shav"
    if os.access(str(local), os.X_OK):
        return str(local)
    return shutil.which("shav") or "shav"


SHAV = find_shav()

SEV_COLORS = {
    "critical": "#b91c1c",
    "high": "#dc2626",
    "medium": "#b45309",
    "low": "#0369a1",
}

# Логотип: пиксельная морда волка в бейдже (24×24), PNG 96×96 в base64 —
# чтобы не зависеть от librsvg и наличия файлов рядом со скриптом.
LOGO_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAC40lEQVR42u2dQXbDIAxEc4Mue4fe"
    "/37tNoviIKSRRmh4L5s824j5CAuB7ddLRUWlcfn6/vmVCoXiCwABAEEQgFlDxbvwCAhXQY0UaSV8"
    "JAwUVArxTxtkER5R1zXiZ3kBm810ACIalA32KvERgmXY3PrGi/QClDe1BLAyGukFyJC2HYSVscih"
    "CH3TbQPgk7BM46vVlhYQdoxkuNGd1N8KAGvI5613DABEIyPqbAEAnV5A/Xbb1ApAlDdUiX8FgKeo"
    "ohoCqlNRANgN66oBWEPPljNi9vtA69DTYrx1clYhvsWLWybkGLxhZxi9bj1gJ45mGXKuBGDNt1SP"
    "+W1T0acAGMb+nePbpCKsIlQCsBzfJht6808ABGAuhPbRjwAIgAAIgMS/D8IU8WkhCIDEnwsBvVrF"
    "dC06AFlLhmzi00DIaFzV+fQAMo1nunY5BITBkesFuza3BeEdAk5XzhC5/p1OQOkJXhFWOw+Qgv5X"
    "x66H0N4LTl17tZL26f8TAKvl0uh2tAVgXZONPC7CRmrxrYbvbGWx9v7T4dTT5rK9PxGNfNptEQ3g"
    "dPNWOQCv0d4t4jsAkPZQzgUiIyeUN0XYQQkgC6L3XNRLPagAnBjkFRJRh2UYpAEQ8cYSNABPe6kB"
    "ZD/97omkvB5Kn5CLuH6nVT8ZJAD+iIQ5grvWA7yRiTfiGg/ACqHqlQMCAMhLjQGA6JURD+JF5J/o"
    "AUQPC5FPQnomXrQZUSSA6EdRowBQxsaI2Sri7SeemS8NgJ3URJShWUNBCwDvPSp720bmtZ92V7SZ"
    "qmd5QMZbdJUvCZw/jAKA/IiDAAAAROzPQWzUHZW2zd5CPuIx1ahrnnjE1b0f3Qi0ENd+P6ADhKs+"
    "4JAJAf0NgfYf8okep7M6ykkuqyWAysa1f0MWosETbaFy+Wl2jIQwWnxkNMNapyBIfA5hJH6hOBK/"
    "MNUg4Q8Fk/gXQJD4heJJ/CAIFeeqOHuxen+xF0h8FZUO5Q/hh4ISLspDFAAAAABJRU5ErkJggg=="
)


def logo_pixbuf(size=None):
    """GdkPixbuf с логотипом; size — сторона в пикселях (соседние, без сглаживания)."""
    data = base64.b64decode(LOGO_PNG_B64)
    loader = GdkPixbuf.PixbufLoader()
    loader.write(data)
    loader.close()
    pb = loader.get_pixbuf()
    if size and size != pb.get_width():
        pb = pb.scale_simple(size, size, GdkPixbuf.InterpType.NEAREST)
    return pb

CSS = b"""
* { font-family: %s; }
window, .background { background-color: #f3f5f8; color: #0f172a; }
headerbar {
    background: #ffffff; border-bottom: 1px solid #e5e8ee;
    box-shadow: none; min-height: 46px; padding: 0 8px;
}
headerbar .title { font-weight: 700; font-size: 15px; color: #0f172a; }
headerbar .subtitle { color: #8a94a6; font-size: 11px; }
headerbar button { border-radius: 8px; }
.sidebar { background-color: #ffffff; border-right: 1px solid #e7eaf0; padding: 10px 6px; }
.sidebar row { border-radius: 9px; padding: 9px 10px; margin: 1px 4px; color: #475569; }
.sidebar row:hover { background: #f1f5f9; }
.sidebar row:selected { background: #e8f0fe; color: #1a56db; }
.sidebar row:selected label { color: #1a56db; }
.sidebar .section { color: #9aa4b2; font-size: 10px; font-weight: 700; padding: 14px 14px 4px; }
.sidebar .brand { padding: 8px 6px 12px; }
.brand-name { font-size: 17px; font-weight: 800; color: #0f172a; letter-spacing: 0.4px; }
.brand-ver { font-size: 10px; color: #9aa4b2; }
.side-toggle { border-radius: 8px; padding: 2px; min-width: 0; min-height: 0; color: #64748b; }
.side-toggle:hover { background: #eef2f7; }
.sidebar.compact { padding: 10px 4px; }
.sidebar.compact .brand { padding: 6px 2px 10px; }
.sidebar.compact row { padding: 9px 2px; margin: 1px 2px; }
.card { background: #ffffff; border: 1px solid #e6eaf0; border-radius: 14px; padding: 18px; }
.card:hover { border-color: #d7dde8; }
.card-title { color: #64748b; font-size: 12px; font-weight: 600; }
.stat { font-size: 30px; font-weight: 800; color: #0f172a; }
.stat-sub { color: #94a3b8; font-size: 11px; }
.h1 { font-size: 22px; font-weight: 800; color: #0f172a; }
.h2 { font-size: 15px; font-weight: 700; color: #0f172a; }
.muted { color: #7b8798; }
.mono { font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace; font-size: 11px; }
.pill { border-radius: 999px; padding: 2px 9px; font-size: 11px; font-weight: 700; }
.pill-ok { background: #dcfce7; color: #166534; }
.pill-neutral { background: #eef2f7; color: #475569; }
.sev-high { background: #fee2e2; color: #b91c1c; }
.sev-medium { background: #fef3c7; color: #b45309; }
.sev-low { background: #e0f2fe; color: #0369a1; }
.sev-critical { background: #7f1d1d; color: #ffffff; }
.ok { color: #15803d; }
.warn { color: #b45309; }
.bad { color: #b91c1c; }
.suggested-action { background: #1a56db; color: #ffffff; border-radius: 9px; padding: 7px 16px; font-weight: 600; }
.suggested-action:hover { background: #1748bd; }
.destructive-action { background: #dc2626; color: #ffffff; border-radius: 9px; }
entry, spinbutton, combobox button { border-radius: 8px; }
treeview { background: #ffffff; }
treeview:selected { background: #e8f0fe; color: #0f172a; }
.toast { background: #0f172a; color: #ffffff; border-radius: 10px; padding: 9px 16px; margin: 8px 18px; }
.toast.ok { background: #14532d; }
.toast.warn { background: #78350f; }
.toast.bad { background: #7f1d1d; }
.footer { background: #ffffff; border-top: 1px solid #e7eaf0; padding: 6px 16px; }
""".replace(b"%s", UI_FONT.encode())


def run(args, timeout=180):
    """Синхронный вызов shav. Возвращает (rc, stdout, stderr)."""
    try:
        p = subprocess.run(
            [SHAV] + list(args),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=os.environ.copy(),
        )
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 2, "", f"не найден пускач shav: {SHAV}"
    except subprocess.TimeoutExpired:
        return 2, "", "команда не успела за отведённое время"
    except Exception as exc:  # pragma: no cover
        return 2, "", str(exc)


def async_run(args, callback, timeout=180):
    def worker():
        result = run(args, timeout)

        def deliver():
            callback(*result)
            return False

        GLib.idle_add(deliver)

    threading.Thread(target=worker, daemon=True).start()


def label(text="", cls=None, xalign=0.0, wrap=False, selectable=False):
    lab = Gtk.Label(label=text, xalign=xalign)
    if cls:
        lab.get_style_context().add_class(cls)
    if wrap:
        lab.set_line_wrap(True)
        lab.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if selectable:
        lab.set_selectable(True)
    return lab


def card(spacing=8):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    box.get_style_context().add_class("card")
    return box


def scrolled(widget, height=None):
    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    sw.set_shadow_type(Gtk.ShadowType.NONE)
    if height:
        sw.set_size_request(-1, height)
    sw.add(widget)
    return sw


def human_time(iso: str) -> str:
    if not iso or iso == "-":
        return "—"
    try:
        clean = iso.replace("Z", "").replace("T", " ")
        return clean[:16]
    except Exception:
        return iso


def sev_style(sev: str) -> str:
    return {"critical": "sev-critical", "high": "sev-high",
            "medium": "sev-medium", "low": "sev-low"}.get(sev, "muted")


class ShavWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="shav")
        self.app = app
        self.set_default_size(1180, 760)
        self.set_size_request(940, 620)
        self.set_icon_name("security-high")
        try:
            self.set_icon(logo_pixbuf(64))
        except Exception:
            pass
        self.scan_proc = None
        self.pulse_id = None
        self.toast_id = None
        self._smoke_queue = []
        self._smoke_name = ""
        self.shots = None
        self.smoke = False
        self.pages = {}
        self.settings_widgets = {}
        self.settings_original = {}
        self.find_rows = []
        self.header = self._build_header()
        self.set_titlebar(self.header)
        self._build_ui()
        self.add_accel_group(self._build_accels())
        rc, out, _err = run(["conf", "get", "gui_sidebar"], 20)
        self._apply_sidebar(out.strip() if rc == 0 else "full")
        self.refresh_all()

    def _build_accels(self):
        ag = Gtk.AccelGroup()
        key, mod = Gtk.accelerator_parse("<Control>r")
        ag.connect(key, mod, Gtk.AccelFlags.VISIBLE,
                   lambda *_: (self.refresh_all(), True)[1])
        pages = ("dashboard", "scan", "threats", "quarantine",
                 "database", "log", "settings", "about")
        for i, name in enumerate(pages, start=1):
            key, mod = Gtk.accelerator_parse(f"<Control>{i}")
            ag.connect(key, mod, Gtk.AccelFlags.VISIBLE,
                       lambda *_a, n=name: (self.show_page(n), True)[1])
        key, mod = Gtk.accelerator_parse("<Control>b")
        ag.connect(key, mod, Gtk.AccelFlags.VISIBLE,
                   lambda *_: (self.toggle_sidebar(), True)[1])
        return ag

    # ---------------------------------------------------------------- header
    def _build_header(self):
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.set_title("shav")
        hb.set_subtitle(f"антивирус · GTK3 · {VERSION}")
        hb.set_has_subtitle(True)

        menu_btn = Gtk.MenuButton()
        menu_btn.set_relief(Gtk.ReliefStyle.NONE)
        menu_btn.set_image(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON))
        menu_btn.set_tooltip_text("Меню")
        pop = Gtk.Popover()
        pop.set_relative_to(menu_btn)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        for text, cb in (
            ("Обновить данные", self.refresh_all),
            ("Проверить обновления", self.check_updates),
            ("О программе", lambda: self.show_page("about")),
        ):
            b = Gtk.ModelButton(text=text)
            b.connect("clicked", lambda _w, f=cb: (pop.popdown(), f()))
            box.pack_start(b, False, False, 0)
        box.pack_start(Gtk.Separator(), False, False, 4)
        q = Gtk.ModelButton(text="Выход")
        q.connect("clicked", lambda _w: self.app.quit())
        box.pack_start(q, False, False, 0)
        box.show_all()
        pop.add(box)
        menu_btn.set_popover(pop)
        hb.pack_end(menu_btn)

        refresh = Gtk.Button()
        refresh.set_relief(Gtk.ReliefStyle.NONE)
        refresh.set_image(Gtk.Image.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON))
        refresh.set_tooltip_text("Обновить (Ctrl+R)")
        refresh.connect("clicked", lambda _w: self.refresh_all())
        hb.pack_start(refresh)
        return hb

    # ------------------------------------------------------------------- ui
    def _build_ui(self):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.body_paned = body
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(140)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)

        sidebar = self._build_sidebar()
        body.pack1(sidebar, False, False)
        body.pack2(self.stack, True, True)
        body.set_wide_handle(False)
        body.set_position(220)
        body.set_hexpand(True)
        body.set_vexpand(True)
        root.pack_start(body, True, True, 0)

        self.toast_label = label("", xalign=0.5)
        self.toast_label.get_style_context().add_class("toast")
        self.toast_revealer = Gtk.Revealer()
        self.toast_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        self.toast_revealer.add(self.toast_label)
        root.pack_start(self.toast_revealer, False, False, 0)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.get_style_context().add_class("footer")
        self.status = label("Готово", "muted")
        footer.pack_start(self.status, True, True, 0)
        footer.pack_end(label(f"GUI {VERSION}", "muted"), False, False, 0)
        root.pack_start(footer, False, False, 0)
        self.add(root)

        # Страницы строятся по требованию: запуск и переключение вкладок не ждут,
        # пока соберутся все таблицы и формы.
        self._builders = {
            "dashboard": self._page_dashboard,
            "scan": self._page_scan,
            "threats": self._page_threats,
            "quarantine": self._page_quarantine,
            "database": self._page_database,
            "log": self._page_log,
            "settings": self._page_settings,
            "about": self._page_about,
        }
        self._loaders = {
            "quarantine": self.load_quarantine,
            "database": self.load_db,
            "log": self.load_log,
            "settings": self.load_settings,
            "about": self.load_about,
        }
        self._shown = set()
        self._holders = {}
        self._ensure_page("dashboard")
        self._ensure_page("scan")
        self._runlog("gui", "окно открыто")

    def _runlog(self, kind, text):
        """Строка в журнал запуска (logs/ДДММГГГГ-runN.log): shav logs line."""
        if getattr(self, "smoke", False):
            return
        async_run(["logs", "line", kind, text], lambda *_a: None, 20)

    def _build_sidebar(self):
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        side.get_style_context().add_class("sidebar")
        side.set_size_request(220, -1)
        self.sidebar = side
        self.sidebar_mode = "full"
        self._nav_rows = []      # (row, box, label, title)
        self._section_rows = []

        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        brand.get_style_context().add_class("brand")
        self.brand = brand
        self.brand_logo = Gtk.Image.new_from_pixbuf(logo_pixbuf(28))
        self.brand_logo.set_valign(Gtk.Align.CENTER)
        brand.pack_start(self.brand_logo, False, False, 0)
        self.brand_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.brand_text.set_valign(Gtk.Align.CENTER)
        self.brand_text.pack_start(label("shav", "brand-name"), False, False, 0)
        self.brand_text.pack_start(label("антивирус · " + VERSION, "brand-ver"), False, False, 0)
        brand.pack_start(self.brand_text, True, True, 0)
        self.side_toggle = Gtk.Button()
        self.side_toggle.get_style_context().add_class("side-toggle")
        self.side_toggle.set_relief(Gtk.ReliefStyle.NONE)
        self.side_toggle.set_valign(Gtk.Align.CENTER)
        self.side_toggle.connect("clicked", lambda *_: self.toggle_sidebar())
        brand.pack_end(self.side_toggle, False, False, 0)
        side.pack_start(brand, False, False, 0)

        self.nav = Gtk.ListBox()
        self.nav.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.nav.set_activate_on_single_click(True)
        self.nav.connect("row-selected", self._on_nav)
        side.pack_start(self.nav, True, True, 0)

        def section(title):
            row = Gtk.ListBoxRow()
            row.set_selectable(False)
            row.set_activatable(False)
            row.add(label(title.upper(), "section"))
            self.nav.add(row)
            self._section_rows.append(row)

        def item(name, title, icon, key=""):
            row = Gtk.ListBoxRow()
            row.page_name = name
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            img = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU)
            img.set_pixel_size(16)
            box.pack_start(img, False, False, 0)
            lab = label(title)
            box.pack_start(lab, True, True, 0)
            row.add(box)
            self.nav.add(row)
            self._nav_rows.append((row, box, lab, title, key, img))
            return row

        section("Обзор")
        item("dashboard", "Сводка", "view-grid-symbolic", "^1")
        item("scan", "Скан", "system-search-symbolic", "^2")
        section("Защита")
        item("threats", "Угрозы", "security-high-symbolic", "^3")
        item("quarantine", "Карантин", "user-trash-symbolic", "^4")
        item("database", "База", "drive-harddisk-symbolic", "^5")
        item("log", "Журнал", "document-open-recent-symbolic", "^6")
        section("Система")
        item("settings", "Настройки", "preferences-system-symbolic", "^7")
        item("about", "О программе", "help-about-symbolic", "^8")
        return side

    def _apply_sidebar(self, mode, persist=False):
        """full — иконки и текст, compact — только иконки."""
        mode = "compact" if mode == "compact" else "full"
        self.sidebar_mode = mode
        compact = mode == "compact"
        self.sidebar.set_size_request(-1, -1)
        self.body_paned.set_position(48 if compact else 220)
        ctx = self.sidebar.get_style_context()
        (ctx.add_class if compact else ctx.remove_class)("compact")
        self.brand_text.set_visible(not compact)
        self.brand.set_orientation(Gtk.Orientation.VERTICAL if compact
                                   else Gtk.Orientation.HORIZONTAL)
        self.brand.set_halign(Gtk.Align.CENTER if compact else Gtk.Align.FILL)
        self.brand_logo.set_from_pixbuf(logo_pixbuf(22 if compact else 28))
        self.side_toggle.set_image(Gtk.Image.new_from_icon_name(
            "pan-end-symbolic" if compact else "pan-start-symbolic", Gtk.IconSize.MENU))
        self.side_toggle.set_tooltip_text(
            "Развернуть панель (Ctrl+B)" if compact else "Свернуть панель (Ctrl+B)")
        for row, box, lab, title, key, img in self._nav_rows:
            lab.set_visible(not compact)
            img.set_hexpand(compact)
            img.set_halign(Gtk.Align.CENTER if compact else Gtk.Align.START)
            box.set_halign(Gtk.Align.FILL)
            row.set_tooltip_text("%s — %s" % (title, key) if compact else None)
        for row in self._section_rows:
            row.set_visible(not compact)
        if persist:
            async_run(["conf", "set", f"gui_sidebar={mode}"], lambda *_a: None, 30)

    def toggle_sidebar(self):
        self._apply_sidebar("full" if self.sidebar_mode == "compact" else "compact", persist=True)

    def _make_page(self, name, scroll=True):
        if scroll:
            sw = Gtk.ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
            box.set_margin_top(24)
            box.set_margin_bottom(24)
            box.set_margin_start(26)
            box.set_margin_end(26)
            sw.add(box)
            self.stack.add_named(sw, name)
            self._holders[name] = sw
        else:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
            box.set_margin_top(24)
            box.set_margin_bottom(24)
            box.set_margin_start(26)
            box.set_margin_end(26)
            self.stack.add_named(box, name)
            self._holders[name] = box
        self.pages[name] = box
        return box

    def _page_dashboard(self):
        box = self._make_page("dashboard")
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title.pack_start(label("Сводка", "h1"), False, False, 0)
        title.pack_start(label("Состояние защиты и последние события", "muted"), False, False, 0)
        top.pack_start(title, True, True, 0)
        go = Gtk.Button(label="Сканировать")
        go.get_style_context().add_class("suggested-action")
        go.connect("clicked", lambda _w: self.show_page("scan"))
        top.pack_end(go, False, False, 0)
        box.pack_start(top, False, False, 0)

        hero = card(12)
        hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        icon = Gtk.Image.new_from_icon_name("security-high-symbolic", Gtk.IconSize.DIALOG)
        icon.set_pixel_size(48)
        hb.pack_start(icon, False, False, 0)
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        txt.pack_start(label("Сигнатурная защита включена", "h2"), False, False, 0)
        self.hero_sub = label("Ядро и база проверяются…", "muted", wrap=True)
        txt.pack_start(self.hero_sub, False, False, 0)
        hb.pack_start(txt, True, True, 0)
        self.hero_badge = label("—", "pill pill-neutral")
        hb.pack_end(self.hero_badge, False, False, 0)
        hero.pack_start(hb, False, False, 0)
        box.pack_start(hero, False, False, 0)

        grid = Gtk.Grid(column_homogeneous=True, column_spacing=14, row_spacing=14)
        self.stat_widgets = {}
        specs = [
            ("db", "Сигнатур в базе", "0", "H 0 · R 0 · F 0"),
            ("quar", "В карантине", "0", "объектов"),
            ("scans", "Сканов в журнале", "0", "последний: —"),
            ("threats", "Находок за всё время", "0", "по журналу"),
        ]
        for i, (key, title, value, sub) in enumerate(specs):
            c = card(6)
            c.pack_start(label(title, "card-title"), False, False, 0)
            val = label(value, "stat")
            sub_lab = label(sub, "stat-sub")
            c.pack_start(val, False, False, 0)
            c.pack_start(sub_lab, False, False, 0)
            grid.attach(c, i, 0, 1, 1)
            self.stat_widgets[key] = (val, sub_lab)
        box.pack_start(grid, False, False, 0)

        recent = card(10)
        rh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rh.pack_start(label("Последний скан", "h2"), True, True, 0)
        j = Gtk.Button(label="Журнал")
        j.connect("clicked", lambda _w: self.show_page("log"))
        rh.pack_end(j, False, False, 0)
        recent.pack_start(rh, False, False, 0)
        self.dash_last = label("Сканов ещё не было", "muted", wrap=True)
        recent.pack_start(self.dash_last, False, False, 0)
        self.dash_core = label("", "muted")
        recent.pack_start(self.dash_core, False, False, 0)
        box.pack_start(recent, False, False, 0)

    def _page_scan(self):
        box = self._make_page("scan")
        box.pack_start(label("Скан", "h1"), False, False, 0)
        box.pack_start(label("Файлы и каталоги проверяются ядром shav; результаты — ниже.",
                             "muted"), False, False, 0)

        path_card = card(10)
        path_card.pack_start(label("Что проверяем", "h2"), False, False, 0)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.scan_path = Gtk.Entry()
        self.scan_path.set_placeholder_text("/home/пользователь или /путь/к/файлу")
        self.scan_path.set_hexpand(True)
        row.pack_start(self.scan_path, True, True, 0)
        folder = Gtk.Button(label="Обзор папки…")
        folder.set_image(Gtk.Image.new_from_icon_name("folder-open-symbolic", Gtk.IconSize.BUTTON))
        folder.set_always_show_image(True)
        folder.connect("clicked", self._choose_folder)
        fileb = Gtk.Button(label="Обзор файла…")
        fileb.set_image(Gtk.Image.new_from_icon_name("document-open-symbolic", Gtk.IconSize.BUTTON))
        fileb.set_always_show_image(True)
        fileb.connect("clicked", self._choose_file)
        row.pack_start(folder, False, False, 0)
        row.pack_start(fileb, False, False, 0)
        path_card.pack_start(row, False, False, 0)

        chips = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        chips.pack_start(label("Быстро:", "muted"), False, False, 0)
        for text, path in (("Домашний каталог", str(HOME)), ("Загрузки", str(HOME / "Downloads")),
                           ("/tmp", "/tmp"), ("/etc", "/etc")):
            b = Gtk.Button(label=text)
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.get_style_context().add_class("muted")
            b.connect("clicked", lambda _w, p=path: self.scan_path.set_text(p))
            chips.pack_start(b, False, False, 0)
        path_card.pack_start(chips, False, False, 0)

        opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.quar_cb = Gtk.CheckButton(label="Помещать находки в карантин")
        opts.pack_start(self.quar_cb, False, False, 0)
        opts.pack_start(label("Порог:", "muted"), False, False, 0)
        self.failon_combo = Gtk.ComboBoxText()
        for item in ("не задан", "low", "medium", "high", "critical"):
            self.failon_combo.append_text(item)
        self.failon_combo.set_active(0)
        opts.pack_start(self.failon_combo, False, False, 0)
        self.progress_cb = Gtk.CheckButton(label="Подробный прогресс")
        self.progress_cb.set_active(True)
        opts.pack_start(self.progress_cb, False, False, 0)
        path_card.pack_start(opts, False, False, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.scan_btn = Gtk.Button(label="Сканировать")
        self.scan_btn.get_style_context().add_class("suggested-action")
        self.scan_btn.connect("clicked", lambda _w: self.start_scan())
        self.cancel_btn = Gtk.Button(label="Отмена")
        self.cancel_btn.set_sensitive(False)
        self.cancel_btn.connect("clicked", lambda _w: self.cancel_scan())
        actions.pack_start(self.scan_btn, False, False, 0)
        actions.pack_start(self.cancel_btn, False, False, 0)
        path_card.pack_start(actions, False, False, 0)
        box.pack_start(path_card, False, False, 0)

        prog_card = card(8)
        self.scan_status = label("Готов к сканированию", "muted")
        prog_card.pack_start(self.scan_status, False, False, 0)
        self.progress = Gtk.ProgressBar()
        self.progress.set_show_text(False)
        prog_card.pack_start(self.progress, False, False, 0)
        box.pack_start(prog_card, False, False, 0)

        res_card = card(8)
        res_head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        res_head.pack_start(label("Находки", "h2"), True, True, 0)
        self.scan_summary = label("", "muted")
        res_head.pack_end(self.scan_summary, False, False, 0)
        res_card.pack_start(res_head, False, False, 0)
        self.find_store = Gtk.ListStore(str, str, str, str)
        self.find_view = self._findings_view(self.find_store)
        self.find_empty = label("Пока пусто — запустите скан.", "muted", xalign=0.5)
        self.find_empty.set_margin_top(18)
        self.find_empty.set_margin_bottom(18)
        self.find_scroll = scrolled(self.find_view, 260)
        self.find_scroll.set_no_show_all(True)
        res_card.pack_start(self.find_empty, False, False, 0)
        res_card.pack_start(self.find_scroll, True, True, 0)
        box.pack_start(res_card, True, True, 0)

    def _findings_view(self, store):
        view = Gtk.TreeView(model=store)
        view.set_grid_lines(Gtk.TreeViewGridLines.NONE)
        view.set_headers_visible(True)
        for title, idx, width, ell in (
            ("Файл", 0, 360, Pango.EllipsizeMode.MIDDLE),
            ("Угроза", 1, 190, Pango.EllipsizeMode.END),
            ("Уровень", 2, 90, Pango.EllipsizeMode.NONE),
            ("Тип", 3, 80, Pango.EllipsizeMode.NONE),
        ):
            r = Gtk.CellRendererText()
            r.set_property("ellipsize", ell)
            col = Gtk.TreeViewColumn(title, r, text=idx)
            col.set_resizable(True)
            col.set_fixed_width(width)
            if idx == 2:
                col.set_cell_data_func(r, self._sev_cell)
            view.append_column(col)
        return view

    @staticmethod
    def _sev_cell(_col, cell, model, it, _data):
        sev = model.get_value(it, 2)
        cell.set_property("text", sev)
        cell.set_property("foreground", SEV_COLORS.get(sev, "#475569"))

    def _choose_folder(self, _btn=None):
        dlg = Gtk.FileChooserDialog(title="Каталог для скана", transient_for=self,
                                    action=Gtk.FileChooserAction.SELECT_FOLDER)
        dlg.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Выбрать", Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK and dlg.get_filename():
            self.scan_path.set_text(dlg.get_filename())
        dlg.destroy()

    def _choose_file(self, _btn=None):
        dlg = Gtk.FileChooserDialog(title="Файл для проверки", transient_for=self,
                                    action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Выбрать", Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK and dlg.get_filename():
            self.scan_path.set_text(dlg.get_filename())
        dlg.destroy()

    # --------------------------------------------------------------- threats
    def _page_threats(self):
        box = self._make_page("threats")
        box.pack_start(label("Угрозы", "h1"), False, False, 0)
        box.pack_start(label("Находки последнего скана в этом сеансе.", "muted"), False, False, 0)
        c = card(8)
        self.threat_summary = label("Скан ещё не запускался.", "muted")
        c.pack_start(self.threat_summary, False, False, 0)
        self.threat_store = Gtk.ListStore(str, str, str, str)
        view = self._findings_view(self.threat_store)
        c.pack_start(scrolled(view, 420), True, True, 0)
        box.pack_start(c, True, True, 0)

    # ------------------------------------------------------------ quarantine
    def _page_quarantine(self):
        box = self._make_page("quarantine")
        box.pack_start(label("Карантин", "h1"), False, False, 0)
        box.pack_start(label("Изолированные файлы можно вернуть на место или удалить.",
                             "muted"), False, False, 0)
        c = card(8)
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.quar_count = label("", "muted")
        bar.pack_start(self.quar_count, True, True, 0)
        rb = Gtk.Button(label="Обновить")
        rb.connect("clicked", lambda _w: self.load_quarantine())
        bar.pack_end(rb, False, False, 0)
        self.quar_restore = Gtk.Button(label="Восстановить")
        self.quar_restore.connect("clicked", lambda _w: self.restore_quarantine())
        self.quar_restore.set_sensitive(False)
        bar.pack_end(self.quar_restore, False, False, 0)
        purge = Gtk.Button(label="Очистить всё")
        purge.get_style_context().add_class("destructive-action")
        purge.connect("clicked", lambda _w: self.purge_quarantine())
        bar.pack_end(purge, False, False, 0)
        c.pack_start(bar, False, False, 0)

        self.quar_store = Gtk.ListStore(str, str, str, str)
        view = Gtk.TreeView(model=self.quar_store)
        view.set_grid_lines(Gtk.TreeViewGridLines.NONE)
        for title, idx, width, ell in (
            ("ID", 0, 210, Pango.EllipsizeMode.END),
            ("Оригинал", 1, 360, Pango.EllipsizeMode.MIDDLE),
            ("Угроза", 2, 180, Pango.EllipsizeMode.END),
            ("Когда", 3, 150, Pango.EllipsizeMode.NONE),
        ):
            r = Gtk.CellRendererText()
            r.set_property("ellipsize", ell)
            col = Gtk.TreeViewColumn(title, r, text=idx)
            col.set_resizable(True)
            col.set_fixed_width(width)
            view.append_column(col)
        self.quar_view = view
        sel = view.get_selection()
        sel.connect("changed", lambda s: self.quar_restore.set_sensitive(
            s.get_selected()[1] is not None))
        self.quar_empty = label("Карантин пуст.", "muted", xalign=0.5)
        self.quar_empty.set_margin_top(26)
        self.quar_empty.set_margin_bottom(26)
        c.pack_start(self.quar_empty, True, True, 0)
        self.quar_scroll = scrolled(view, 360)
        c.pack_start(self.quar_scroll, True, True, 0)
        box.pack_start(c, True, True, 0)

    def load_quarantine(self):
        rc, out, err = run(["quarantine", "list"])
        self.quar_store.clear()
        count = 0
        if rc == 0:
            for line in out.splitlines():
                if not line.startswith("QITEM\t"):
                    continue
                parts = line.split("\t")
                if len(parts) < 5:
                    continue
                self.quar_store.append([parts[1], parts[2], parts[3], parts[4]])
                count += 1
        self.quar_count.set_text(f"{count} объект(ов)" if count else "объектов нет")
        self.quar_empty.set_visible(count == 0)
        self.quar_scroll.set_visible(count > 0)
        self.quar_restore.set_sensitive(False)
        if rc != 0 and err:
            self.status.set_text(err.strip().splitlines()[-1])

    def restore_quarantine(self):
        model, it = self.quar_view.get_selection().get_selected()
        if it is None:
            return
        qid = model.get_value(it, 0)
        dlg = Gtk.MessageDialog(transient_for=self, modal=True,
                                message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.OK_CANCEL,
                                text="Вернуть файл из карантина?")
        dlg.format_secondary_text(qid)
        ok = dlg.run() == Gtk.ResponseType.OK
        dlg.destroy()
        if not ok:
            return
        rc, out, err = run(["quarantine", "restore", qid])
        if rc == 0:
            self.toast(out.strip() or "Файл восстановлен", "ok")
            self.load_quarantine()
            self.refresh_stats()
        else:
            self.toast(err.strip() or "Не удалось восстановить", "bad")

    def purge_quarantine(self):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True,
                                message_type=Gtk.MessageType.WARNING,
                                buttons=Gtk.ButtonsType.OK_CANCEL,
                                text="Очистить карантин полностью?")
        dlg.format_secondary_text("Файлы будут удалены безвозвратно.")
        ok = dlg.run() == Gtk.ResponseType.OK
        dlg.destroy()
        if not ok:
            return
        rc, out, err = run(["quarantine", "purge"])
        if rc == 0:
            self.toast("Карантин очищен", "ok")
            self.load_quarantine()
            self.refresh_stats()
        else:
            self.toast(err.strip() or "Ошибка очистки", "bad")

    # --------------------------------------------------------------- database
    def _page_database(self):
        box = self._make_page("database")
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        head.pack_start(label("База сигнатур", "h1"), True, True, 0)
        verify = Gtk.Button(label="Проверить")
        verify.connect("clicked", lambda _w: self.db_action(["db", "verify"]))
        update = Gtk.Button(label="Обновить базу")
        update.get_style_context().add_class("suggested-action")
        update.connect("clicked", lambda _w: self.db_action(["db", "update"]))
        head.pack_end(update, False, False, 0)
        head.pack_end(verify, False, False, 0)
        box.pack_start(head, False, False, 0)

        grid = Gtk.Grid(column_homogeneous=True, column_spacing=14, row_spacing=14)
        self.db_widgets = {}
        specs = (("total", "Всего сигнатур"), ("kinds", "Типы"),
                 ("severity", "Severity"), ("dups", "Дубликаты"))
        for i, (key, title) in enumerate(specs):
            c = card(6)
            c.pack_start(label(title, "card-title"), False, False, 0)
            val = label("—", "stat" if key == "total" else "h2")
            c.pack_start(val, False, False, 0)
            grid.attach(c, i, 0, 1, 1)
            self.db_widgets[key] = val
        box.pack_start(grid, False, False, 0)

        c = card(8)
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.pack_start(label("Сигнатуры", "h2"), False, False, 0)
        self.db_search = Gtk.SearchEntry()
        self.db_search.set_placeholder_text("Поиск по имени, значению, типу…")
        self.db_search.set_hexpand(True)
        self.db_search.connect("search-changed", lambda _e: self.filter_db())
        bar.pack_end(self.db_search, False, False, 0)
        c.pack_start(bar, False, False, 0)
        self.db_store = Gtk.ListStore(str, str, str, str)
        self.db_filter = self.db_store.filter_new()
        self.db_filter.set_visible_func(self._db_visible)
        view = Gtk.TreeView(model=self.db_filter)
        view.set_grid_lines(Gtk.TreeViewGridLines.NONE)
        for title, idx, width, ell in (
            ("Тип", 0, 50, Pango.EllipsizeMode.NONE),
            ("Имя", 1, 230, Pango.EllipsizeMode.END),
            ("Уровень", 2, 90, Pango.EllipsizeMode.NONE),
            ("Значение", 3, 520, Pango.EllipsizeMode.MIDDLE),
        ):
            r = Gtk.CellRendererText()
            r.set_property("ellipsize", ell)
            col = Gtk.TreeViewColumn(title, r, text=idx)
            col.set_resizable(True)
            col.set_fixed_width(width)
            view.append_column(col)
        c.pack_start(scrolled(view, 330), True, True, 0)
        self.db_path = label("", "mono muted", selectable=True)
        c.pack_start(self.db_path, False, False, 0)
        box.pack_start(c, True, True, 0)

    def load_db(self):
        self.db_store.clear()
        rows = []
        try:
            text = DB_FILE.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            parts = s.rsplit("|", 2)
            if len(parts) != 3:
                continue
            head, name, sev = parts
            typ, _, val = head.partition("|")
            if typ not in ("H", "R", "F"):
                continue
            rows.append((typ, name, sev, val))
        for row in rows:
            self.db_store.append(list(row))
        self.db_filter.refilter()
        self.db_path.set_text(str(DB_FILE))
        self.db_widgets["total"].set_text(str(len(rows)))
        kinds = {k: sum(1 for r in rows if r[0] == k) for k in ("H", "R", "F")}
        self.db_widgets["kinds"].set_text(f"H {kinds['H']} · R {kinds['R']} · F {kinds['F']}")
        sev = {k: sum(1 for r in rows if r[2] == k) for k in ("critical", "high", "medium", "low")}
        self.db_widgets["severity"].set_text(
            f"crit {sev['critical']} · high {sev['high']}\nmed {sev['medium']} · low {sev['low']}")
        rc, out, _err = run(["db", "stats"])
        dup = "—"
        for line in out.splitlines():
            if "дубликаты:" in line:
                dup = line.split(":", 1)[1].strip()
        self.db_widgets["dups"].set_text(dup)

    def filter_db(self):
        self.db_filter.refilter()

    def _db_visible(self, model, it, _data):
        q = self.db_search.get_text().strip().lower()
        if not q:
            return True
        return any(q in str(model.get_value(it, i)).lower() for i in range(4))

    def db_action(self, args):
        self.toast("Выполняю: shav " + " ".join(args), "warn")
        async_run(args, lambda rc, out, err: self._db_done(args, rc, out, err), 300)

    def _db_done(self, args, rc, out, err):
        if rc == 0:
            msg = (out.strip().splitlines() or ["Готово"])[-1]
            self.toast(msg, "ok")
            self.load_db()
            self.refresh_stats()
        else:
            msg = (err.strip() or out.strip() or "Ошибка").splitlines()[-1]
            self.toast(msg, "bad")

    # -------------------------------------------------------------------- log
    def _page_log(self):
        box = self._make_page("log")
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        head.pack_start(label("Журнал сканов", "h1"), True, True, 0)
        b = Gtk.Button(label="Обновить")
        b.connect("clicked", lambda _w: self.load_log())
        head.pack_end(b, False, False, 0)
        box.pack_start(head, False, False, 0)
        box.pack_start(label("Каждый скан дописывает строку в scan.jsonl.", "muted"),
                       False, False, 0)
        c = card(8)
        self.log_store = Gtk.ListStore(str, str, str, str, str)
        view = Gtk.TreeView(model=self.log_store)
        view.set_grid_lines(Gtk.TreeViewGridLines.NONE)
        for title, idx, width in (("Когда", 0, 150), ("Путей", 1, 70),
                                  ("Находок", 2, 80), ("Ядро", 3, 70),
                                  ("Секунд", 4, 80)):
            r = Gtk.CellRendererText()
            col = Gtk.TreeViewColumn(title, r, text=idx)
            col.set_fixed_width(width)
            col.set_resizable(True)
            view.append_column(col)
        self.log_empty = label("Журнал пуст.", "muted", xalign=0.5)
        self.log_empty.set_margin_top(26)
        self.log_empty.set_margin_bottom(26)
        c.pack_start(self.log_empty, True, True, 0)
        self.log_scroll = scrolled(view, 400)
        c.pack_start(self.log_scroll, True, True, 0)
        self.log_path = label(str(LOGFILE), "mono muted", selectable=True)
        c.pack_start(self.log_path, False, False, 0)
        box.pack_start(c, True, True, 0)
        self.log_view = view

    def load_log(self):
        self.log_store.clear()
        count = 0
        try:
            lines = LOGFILE.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        for line in lines[-500:]:
            try:
                item = json.loads(line)
            except Exception:
                continue
            self.log_store.append([
                human_time(item.get("ts", "")),
                str(item.get("scanned", 0)),
                str(item.get("threats", 0)),
                str(item.get("core", "?")),
                f"{float(item.get('seconds', 0)):.2f}",
            ])
            count += 1
        self.log_empty.set_visible(count == 0)
        self.log_scroll.set_visible(count > 0)

    # --------------------------------------------------------------- settings
    SETTINGS_GROUPS = ("Общие", "Скан", "База и сеть", "Уведомления", "Журналы", "Интерфейс", "Прочее")
    SETTINGS_HINTS = {
        "on_detect_action": "report — только сообщать, quarantine — сразу в карантин",
        "color": "auto/yes/no — цветной вывод в терминале",
        "scan_max_file_mb": "файлы больше этого размера пропускаются",
        "scan_exclude": "каталоги через запятую, которые не сканируются",
        "scan_heuristics": "набор эвристик: entropy, elf, zip, tar, dbl",
        "scan_cache": "1 — запоминать вердикты по sha256 между сканами",
        "regex_max_kb": "сколько КБ файла читать для regex-сигнатур",
        "db_update_url": "адрес сборки базы; пусто — обновление выключено",
        "db_update_mirrors": "зеркала через запятую на случай недоступности",
        "db_update_pubkey": "публичный ключ ed25519 для проверки подписи",
        "db_update_sha256": "ожидаемый sha256 файла базы (необязательно)",
        "manifest_url": "адрес manifest.json с версией базы",
        "notify_on": "threats — только при находках, always — всегда, never — никогда",
        "notify_cmd": "команда уведомления (notify-send и т.п.)",
        "engine_default": "py / rs / custom:/путь — какое ядро скана запускать",
        "log_enabled": "1 — вести журнал запусков в state/logs",
        "log_level": "info — команды и итог, debug — ещё и xtrace каждой команды",
        "log_keep": "сколько файлов запусков хранить",
        "tui_theme": "тема TUI (midnight, graphite, …)",
        "gui_last_path": "последний путь скана в GUI",
    }
    SETTINGS_MAP = {
        "on_detect_action": "Общие", "color": "Общие",
        "scan_max_file_mb": "Скан", "scan_exclude": "Скан", "scan_heuristics": "Скан",
        "scan_cache": "Скан", "regex_max_kb": "Скан", "engine_default": "Скан",
        "db_update_url": "База и сеть", "db_update_mirrors": "База и сеть",
        "db_update_pubkey": "База и сеть", "db_update_sha256": "База и сеть",
        "manifest_url": "База и сеть",
        "notify_on": "Уведомления", "notify_cmd": "Уведомления",
        "log_enabled": "Журналы", "log_level": "Журналы", "log_keep": "Журналы",
        "tui_theme": "Интерфейс", "gui_last_path": "Интерфейс",
    }

    def _page_settings(self):
        box = self._make_page("settings")
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        head.pack_start(label("Настройки", "h1"), True, True, 0)
        save = Gtk.Button(label="Сохранить")
        save.get_style_context().add_class("suggested-action")
        save.connect("clicked", lambda _w: self.save_settings())
        head.pack_end(save, False, False, 0)
        reload_btn = Gtk.Button(label="Перезагрузить")
        reload_btn.connect("clicked", lambda _w: self.load_settings())
        head.pack_end(reload_btn, False, False, 0)
        box.pack_start(head, False, False, 0)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.settings_search = Gtk.SearchEntry()
        self.settings_search.set_placeholder_text("Фильтр по ключу или описанию…")
        self.settings_search.set_hexpand(True)
        self.settings_search.connect("search-changed", lambda _e: self._filter_settings())
        bar.pack_start(self.settings_search, True, True, 0)
        self.settings_count = label("", "muted")
        bar.pack_end(self.settings_count, False, False, 0)
        box.pack_start(bar, False, False, 0)

        self.settings_notebook = Gtk.Notebook()
        self.settings_notebook.set_scrollable(True)
        box.pack_start(self.settings_notebook, True, True, 0)
        self.settings_tabs = {}
        for group in self.SETTINGS_GROUPS:
            grid = Gtk.Grid(column_spacing=14, row_spacing=6)
            grid.set_margin_top(12)
            grid.set_margin_bottom(12)
            grid.set_margin_start(12)
            grid.set_margin_end(12)
            sw = Gtk.ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            sw.add(grid)
            self.settings_notebook.append_page(sw, Gtk.Label(label=group))
            self.settings_tabs[group] = grid
        box.pack_start(label("Правки пишутся в shav.conf через `shav conf set`; "
                             "подсказка — в подсказке к ключу.", "muted"), False, False, 0)
        self.conf_path = label(str(CONF), "mono muted", selectable=True)
        box.pack_start(self.conf_path, False, False, 0)

    def _filter_settings(self):
        q = (self.settings_search.get_text() or "").lower().strip()
        visible = 0
        for group, rows in self._settings_rows.items():
            for key, box in rows:
                show = not q or q in key.lower() or q in self.SETTINGS_HINTS.get(key, "").lower()
                box.set_visible(show)
                visible += 1 if show else 0
        self.settings_count.set_text(f"{visible} из {len(self.settings_widgets)}")

    def load_settings(self):
        for group, grid in self.settings_tabs.items():
            for child in grid.get_children():
                grid.remove(child)
        self._settings_rows = {}
        self.settings_widgets.clear()
        self.settings_original.clear()
        rc, out, _err = run(["conf", "list"])
        if rc != 0:
            grid = self.settings_tabs["Общие"]
            grid.add(label("Не удалось прочитать конфиг.", "bad"))
            grid.show_all()
            return
        combos = {
            "on_detect_action": ("report", "quarantine"),
            "notify_on": ("threats", "always", "never"),
            "color": ("auto", "yes", "no"),
            "log_level": ("info", "debug"),
        }
        switches = ("scan_cache", "log_enabled")
        rows = {}
        for line in out.splitlines():
            if "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            if not key:
                continue
            self.settings_original[key] = val
            group = self.SETTINGS_MAP.get(key, "Прочее")
            if key in combos:
                w = Gtk.ComboBoxText()
                for opt in combos[key]:
                    w.append_text(opt)
                w.set_active(combos[key].index(val) if val in combos[key] else 0)
            elif key in switches:
                w = Gtk.Switch()
                w.set_active(val.strip() not in ("0", "", "no", "false"))
                w.set_halign(Gtk.Align.START)
            else:
                w = Gtk.Entry()
                w.set_text(val)
            w.set_hexpand(True)
            w.set_tooltip_text(self.SETTINGS_HINTS.get(key, key))
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            box.pack_start(label(key, "mono", xalign=0), False, False, 0)
            hint = self.SETTINGS_HINTS.get(key)
            if hint:
                box.pack_start(label(hint, "muted", xalign=0, wrap=True), False, False, 0)
            box.pack_start(w, False, False, 0)
            self.settings_widgets[key] = w
            rows.setdefault(group, []).append((key, box))
        for group, items in rows.items():
            grid = self.settings_tabs[group]
            for i, (key, box) in enumerate(items):
                grid.attach(box, i % 2, i // 2, 1, 1)
        self._settings_rows = rows
        self.settings_notebook.show_all()
        self._filter_settings()

    def _widget_value(self, key):
        w = self.settings_widgets[key]
        if isinstance(w, Gtk.ComboBoxText):
            return w.get_active_text() or ""
        if isinstance(w, Gtk.Switch):
            return "1" if w.get_active() else "0"
        return w.get_text()

    def save_settings(self):
        changed = []
        for key, w in self.settings_widgets.items():
            val = self._widget_value(key)
            if val != self.settings_original.get(key, ""):
                changed.append((key, val))
        if not changed:
            self.toast("Изменений нет", "warn")
            return

        def worker():
            errors = []
            for key, val in changed:
                rc, _out, err = run(["conf", "set", f"{key}={val}"])
                if rc != 0:
                    errors.append(f"{key}: {err.strip()}")
            GLib.idle_add(lambda: self._settings_saved(errors))

        threading.Thread(target=worker, daemon=True).start()

    def _settings_saved(self, errors):
        if errors:
            self.toast("Ошибка: " + "; ".join(errors)[:180], "bad")
        else:
            self.toast("Настройки сохранены", "ok")
            self.load_settings()
            self.refresh_stats()
        return False

    # ------------------------------------------------------------------ about
    def _page_about(self):
        box = self._make_page("about")
        box.pack_start(label("О программе", "h1"), False, False, 0)
        hero = card(12)
        h = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        icon = Gtk.Image.new_from_icon_name("security-high-symbolic", Gtk.IconSize.DIALOG)
        icon.set_pixel_size(64)
        h.pack_start(icon, False, False, 0)
        t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        t.pack_start(label("shav", "h1"), False, False, 0)
        t.pack_start(label(f"GUI {VERSION} · GTK3 · MIT", "muted"), False, False, 0)
        h.pack_start(t, True, True, 0)
        hero.pack_start(h, False, False, 0)
        box.pack_start(hero, False, False, 0)

        info = card(8)
        info.pack_start(label("Ядра и версия", "h2"), False, False, 0)
        self.about_versions = label("…", "mono", selectable=True)
        info.pack_start(self.about_versions, False, False, 0)
        box.pack_start(info, False, False, 0)

        paths = card(8)
        paths.pack_start(label("Пути", "h2"), False, False, 0)
        for title, p in (("Конфиг", CONF), ("База", DB_FILE), ("Состояние", STATE)):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.pack_start(label(title + ":", "muted"), False, False, 0)
            row.pack_start(label(str(p), "mono", selectable=True), True, True, 0)
            paths.pack_start(row, False, False, 0)
        box.pack_start(paths, False, False, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        upd = Gtk.Button(label="Проверить обновления")
        upd.connect("clicked", lambda _w: self.check_updates())
        actions.pack_start(upd, False, False, 0)
        box.pack_start(actions, False, False, 0)

    def load_about(self):
        rc, out, err = run(["version"])
        self.about_versions.set_text(out.strip() if rc == 0 else (err.strip() or "—"))

    # ------------------------------------------------------------------ data
    def refresh_stats(self):
        async_run(["stats", "--json"], self._stats_ready, 60)

    def _stats_ready(self, rc, out, err):
        if rc != 0:
            self.hero_sub.set_text(err.strip() or "не удалось получить статистику")
            return
        try:
            data = json.loads(out)
        except Exception:
            self.hero_sub.set_text("некорректный ответ shav stats")
            return
        db = data.get("db", {})
        sev = db.get("severity", {})
        log = data.get("log", {})
        self.stat_widgets["db"][0].set_text(str(db.get("total", 0)))
        self.stat_widgets["db"][1].set_text(
            f"H {db.get('hash', 0)} · R {db.get('regex', 0)} · F {db.get('name', 0)}")
        self.stat_widgets["quar"][0].set_text(str(data.get("quarantine", 0)))
        self.stat_widgets["quar"][1].set_text("объектов в карантине")
        self.stat_widgets["scans"][0].set_text(str(log.get("scans", 0)))
        last = human_time(log.get("last", "-"))
        self.stat_widgets["scans"][1].set_text(f"последний: {last}")
        self.stat_widgets["threats"][0].set_text(str(log.get("threats", 0)))
        self.hero_sub.set_text(
            f"Версия {data.get('version', '?')} · база {db.get('total', 0)} сигнатур · "
            f"карантин {data.get('quarantine', 0)}")
        self.hero_badge.set_text("защита активна")
        ctx = self.hero_badge.get_style_context()
        for cls in ("sev-high", "pill-neutral"):
            ctx.remove_class(cls)
        ctx.add_class("pill-ok")
        if log.get("scans", 0):
            self.dash_last.set_text(
                f"Последний скан: {last} · путей {log.get('paths', 0) if 'paths' in log else '—'}")
            self.dash_core.set_text(
                f"Находок по журналу: {log.get('threats', 0)}")
        else:
            self.dash_last.set_text("Сканов ещё не было — начните со «Скана».")
            self.dash_core.set_text("")

    def refresh_all(self):
        self.status.set_text("Обновляю данные…")
        self.refresh_stats()
        for name in ("quarantine", "database", "log", "settings", "about"):
            if name in self.pages and name in self._shown:
                self._loaders[name]()
        self.status.set_text("Готово")

    # ------------------------------------------------------------------ scan
    def start_scan(self):
        path = self.scan_path.get_text().strip()
        if not path:
            self.toast("Укажи путь для скана", "warn")
            return
        if not os.path.exists(path):
            self.toast(f"Путь не найден: {path}", "bad")
            return
        args = ["scan", path, "--json"]
        if self.quar_cb.get_active():
            args.append("--quarantine")
        if self.progress_cb.get_active():
            args.append("--progress")
        gate = self.failon_combo.get_active_text()
        if gate and gate != "не задан":
            args += ["--fail-on", gate]
        async_run(["conf", "set", f"gui_last_path={path}"], lambda *_a: None, 30)
        self._runlog("scan", f"запуск: {path} · карантин {self.quar_cb.get_active()} "
                             f"· порог {gate or 'нет'}")
        self.scan_btn.set_sensitive(False)
        self.cancel_btn.set_sensitive(True)
        self.progress.set_fraction(0)
        self.progress.set_show_text(False)
        self.scan_status.set_text(f"Сканирую {path}…")
        self.status.set_text("Идёт скан…")
        self.find_store.clear()
        self.find_scroll.set_no_show_all(True)
        self.find_scroll.hide()
        self.find_empty.show()
        self.scan_summary.set_text("")
        self.pulse_id = GLib.timeout_add(120, self._pulse)

        def worker():
            try:
                proc = subprocess.Popen(
                    [SHAV] + args,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=os.environ.copy(),
                )
            except Exception as exc:
                GLib.idle_add(lambda: self._scan_failed(str(exc)))
                return
            self.scan_proc = proc
            out, err = proc.communicate()
            rc = proc.returncode
            GLib.idle_add(lambda: (self._scan_done(path, rc, out, err), False)[1])

        threading.Thread(target=worker, daemon=True).start()

    def _pulse(self):
        self.progress.pulse()
        return True

    def cancel_scan(self):
        if self.scan_proc and self.scan_proc.poll() is None:
            self.scan_proc.terminate()
            self.scan_status.set_text("Останавливаю скан…")
        self.cancel_btn.set_sensitive(False)

    def _stop_pulse(self):
        if self.pulse_id:
            GLib.source_remove(self.pulse_id)
            self.pulse_id = None

    def _scan_failed(self, message):
        self._stop_pulse()
        self.scan_btn.set_sensitive(True)
        self.cancel_btn.set_sensitive(False)
        self.scan_status.set_text("Скан не запустился")
        self.status.set_text("Ошибка")
        self.toast(message, "bad")

    def _scan_done(self, path, rc, out, err):
        self._stop_pulse()
        self.scan_btn.set_sensitive(True)
        self.cancel_btn.set_sensitive(False)
        data = None
        for line in reversed(out.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    data = json.loads(line)
                    break
                except Exception:
                    continue
        if data is None:
            self.progress.set_fraction(0)
            self.scan_status.set_text("Скан не дал отчёта")
            detail = (err.strip() or out.strip() or "нет вывода").splitlines()[-1]
            self.toast(detail[:200], "bad")
            self.status.set_text("Ошибка")
            self._runlog("scan", f"ошибка: {detail[:160]}")
            return
        findings = data.get("findings", [])
        for f in findings:
            self.find_store.append([
                f.get("path", ""), f.get("name", ""),
                f.get("severity", ""), f.get("type", ""),
            ])
        threats = data.get("threats", len(findings))
        scanned = data.get("scanned", 0)
        skipped = data.get("skipped", 0)
        secs = data.get("seconds", 0)
        core = data.get("core", "?")
        self.progress.set_fraction(1.0)
        self._runlog("scan", f"итог: проверено {scanned}, пропущено {skipped}, "
                             f"находок {threats}, ядро {core}, код {rc}")
        self.scan_status.set_text(
            f"Готово: проверено {scanned}, пропущено {skipped}, находок {threats}, "
            f"{secs:.2f} с, ядро {core}")
        self.scan_summary.set_text(f"находок: {len(findings)}")
        if findings:
            self.find_empty.hide()
            self.find_scroll.set_no_show_all(False)
            self.find_scroll.show_all()
        else:
            self.find_scroll.hide()
            self.find_empty.show()
        self.status.set_text("Скан завершён")
        if threats:
            self.toast(f"Найдено угроз: {threats}", "bad")
        else:
            self.toast("Угроз не найдено", "ok")
        if "threats" in self.pages:
            self.threat_store.clear()
            for row in self.find_store:
                self.threat_store.append(list(row))
            self.threat_summary.set_text(
                f"Последний скан: {path} · проверено {scanned} · находок {threats} · {secs:.2f} с")
        self.refresh_stats()
        if "quarantine" in self.pages:
            self.load_quarantine()
        if "log" in self.pages:
            self.load_log()

    def _ensure_page(self, name):
        if name in self.pages:
            return True
        builder = self._builders.get(name)
        if builder is None:
            return False
        builder()
        page = self.pages.get(name)
        if page is not None:
            # страница собрана после показа окна: без show_all() стек её не покажет.
            # показываем именно этот элемент стека (ScrolledWindow/Box), а не внутренности
            holder = self._holders.get(name) or page.get_parent() or page
            holder.show_all()
        return True

    # ------------------------------------------------------------------ misc
    def show_page(self, name):
        self._ensure_page(name)
        for row in self.nav.get_children():
            if getattr(row, "page_name", None) == name:
                self.nav.select_row(row)
                break
        self.stack.set_visible_child_name(name)
        loader = self._loaders.get(name)
        if loader and name not in self._shown:
            self._shown.add(name)
            loader()

    def _on_nav(self, _lb, row):
        if row is None or not hasattr(row, "page_name"):
            return
        self.show_page(row.page_name)

    def check_updates(self):
        self.toast("Проверяю обновления…", "warn")
        async_run(["update-check", "--json"], self._updates_done, 120)

    def _updates_done(self, rc, out, err):
        if rc == 0:
            self.toast("Проверка обновлений завершена", "ok")
            self.status.set_text("Обновления проверены")
        else:
            msg = (err.strip() or out.strip() or "обновления недоступны").splitlines()[-1]
            self.toast(msg[:200], "warn")

    def toast(self, text, kind="ok"):
        self.toast_label.set_text(text)
        ctx = self.toast_label.get_style_context()
        for cls in ("ok", "warn", "bad"):
            ctx.remove_class(cls)
        ctx.add_class(kind)
        self.toast_revealer.set_reveal_child(True)
        if self.toast_id:
            GLib.source_remove(self.toast_id)
        self.toast_id = GLib.timeout_add_seconds(4, self._hide_toast)

    def _hide_toast(self):
        self.toast_revealer.set_reveal_child(False)
        self.toast_id = None
        return False

    # ---------------------------------------------------------------- smoke
    def run_smoke(self, shots=None, scan_path=None):
        self.smoke = True
        self.shots = shots
        # снимки должны попадать в готовый кадр: без анимации переключения
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        if shots:
            os.makedirs(shots, exist_ok=True)
        if scan_path:
            self.scan_path.set_text(scan_path)
            self.show_page("scan")
            GLib.timeout_add(250, self.start_scan)
            GLib.timeout_add(400, self._smoke_wait_scan)
        elif shots:
            self._smoke_queue = ["dashboard", "scan", "threats", "quarantine",
                                 "database", "log", "settings", "about"]
            GLib.timeout_add(1100, self._smoke_next)
        else:
            GLib.timeout_add(700, self._smoke_quit)

    def _smoke_wait_scan(self):
        if not self.scan_btn.get_sensitive():
            return True
        if self.shots:
            self._smoke_queue = ["scan", "threats", "dashboard"]
            GLib.timeout_add(350, self._smoke_next)
        else:
            self.app.quit()
        return False

    def _smoke_quit(self):
        self.app.quit()
        return False

    def _smoke_next(self):
        if not self._smoke_queue:
            GLib.timeout_add(250, self._smoke_quit)
            return False
        name = self._smoke_queue.pop(0)
        self._smoke_name = name
        self.show_page(name)
        GLib.timeout_add(650, self._smoke_shot)
        return False

    def _smoke_shot(self):
        self._capture(os.path.join(self.shots, self._smoke_name + ".png"))
        GLib.timeout_add(120, self._smoke_next)
        return False

    def _capture(self, path):
        win = self.get_window()
        if win is None or not win.is_viewable():
            return
        width = self.get_allocated_width()
        height = self.get_allocated_height()
        if width <= 1 or height <= 1:
            return
        try:
            pb = Gdk.pixbuf_get_from_window(win, 0, 0, width, height)
            if pb is not None:
                pb.savev(path, "png", [], [])
        except Exception:
            # снимок — вспомогательная функция smoke; сбой не должен ронять
            # процесс (код 134 в headless Xvfb из-за Cairo-assert)
            pass


def main(argv):
    smoke = "--smoke" in argv
    shots = None
    if "--shots" in argv:
        idx = argv.index("--shots")
        if idx + 1 < len(argv):
            shots = argv[idx + 1]
    scan_path = None
    if "--smoke-scan" in argv:
        idx = argv.index("--smoke-scan")
        if idx + 1 < len(argv):
            scan_path = argv[idx + 1]
    if "--version" in argv:
        print(f"shav-gui {VERSION}")
        return 0

    app = Gtk.Application(application_id=APP_ID)
    holder = {}

    def activate(_app):
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-application-prefer-dark-theme", False)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win = ShavWindow(app)
        holder["win"] = win
        win.show_all()
        win.refresh_all()
        win.find_scroll.hide()
        if smoke:
            win.run_smoke(shots, scan_path)

    app.connect("activate", activate)
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
