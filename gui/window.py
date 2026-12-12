#!/usr/bin/env python3
# gui/window.py — оболочка «Центр защиты» (6.3): NavigationSplitView,
# ToolbarView, группы навигации, состояние демона и точки входа страниц.
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from .backend import Backend
from .widgets import label, logo_texture
from . import pages, styles

# Реестр действующих страниц: имя маршрута → (заголовок, иконка, класс).
APP_ROWS = {
    "dashboard": ("Сводка", "view-grid-symbolic", pages.DashboardPage),
    "scan": ("Сканирование", "system-run-symbolic", pages.ScanPage),
    "threats": ("Угрозы", "security-medium-symbolic", pages.ThreatsPage),
    "quarantine": ("Карантин", "folder-drag-accept-symbolic", pages.QuarantinePage),
    "database": ("База сигнатур", "database-symbolic", pages.DatabasePage),
    "log": ("Журнал", "document-open-recent-symbolic", pages.LogPage),
    "live": ("Живой монитор", "camera-video-symbolic", pages.LivePage),
    "timeline": ("Лента времени", "chronometer-symbolic", pages.TimelinePage),
    "passport": ("Паспорт файла", "actor-symbolic", pages.PassportPage),
    "anatomy": ("Анатомия находки", "system-search-symbolic", pages.AnatomyPage),
    "settings": ("Настройки", "emblem-system-symbolic", pages.SettingsPage),
    "about": ("О программе", "help-about-symbolic", pages.AboutPage),
}

# Порядок и группы меню как в прототипе: «Защита», «Наблюдение», затем
# «Настройки» и «О программе» без заголовка группы.
NAV_GROUPS = (
    ("Защита", ("dashboard", "scan", "threats", "quarantine", "database")),
    ("Наблюдение", ("log", "live", "timeline", "passport", "anatomy")),
    ("", ("settings", "about")),
)

_HAS_NAV_SPLIT = hasattr(Adw, "NavigationSplitView")
_HAS_BREAKPOINT = hasattr(Adw, "Breakpoint")


class ShavWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, default_width=1440, default_height=900)
        self.set_title("shav — Центр защиты")
        self.backend = Backend()
        self._narrow = False

        # --- корень: область стиля «Центр защиты» -------------------------
        shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        shell.get_style_context().add_class("shav-shell")
        if not styles.is_dark():
            shell.get_style_context().add_class("shav-shell-light")
        self.shell = shell

        self.toolbar = Adw.ToolbarView()
        hb = self._build_header()
        self.toolbar.add_top_bar(hb)

        # --- страницы ------------------------------------------------------
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.pages = {}
        for name, (_title, _icon, cls) in APP_ROWS.items():
            page = cls(self.backend)
            self.pages[name] = page
            self.stack.add_titled(page, name, _title)

        # --- навигация -----------------------------------------------------
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.listbox.get_style_context().add_class("navigation-sidebar")
        self._build_nav()

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        side_scroll = Gtk.ScrolledWindow()
        side_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        side_scroll.set_child(self.listbox)
        side_scroll.set_vexpand(True)
        sidebar.append(side_scroll)
        sidebar.append(self._build_daemon_card())

        nav = self._build_nav_split(sidebar)
        self.nav = nav

        self.toast_overlay = Adw.ToastOverlay(child=nav)
        self.toolbar.set_content(self.toast_overlay)
        # #130: без vexpand обёртка Box отдавала ToolbarView только
        # естественную высоту — интерфейс «сплющивался» в полосу сверху.
        self.toolbar.set_vexpand(True)
        self.toolbar.set_hexpand(True)
        shell.append(self.toolbar)
        shell.set_vexpand(True)
        shell.set_hexpand(True)
        self.set_content(shell)

        # Ctrl+F и Ctrl+K — поиск по разделам.
        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key)
        self.add_controller(key)

        # #131: первая строка списка — заголовок группы («Защита»), он не
        # выбирается. Стартовую страницу выбираем по маршруту, иначе «Сводка»
        # оставалась без обновления данных.
        self._select_row("dashboard")
        GLib.timeout_add(150, self._poll_daemon_once)
        GLib.timeout_add_seconds(15, self._update_daemon)

    # ------------------------------------------------------------------ шапка
    def _build_header(self):
        hb = Adw.HeaderBar()
        hb.get_style_context().add_class("shav-header")

        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        try:
            pic = Gtk.Picture.new_for_paintable(logo_texture(24))
            pic.set_size_request(24, 24)
            brand.append(pic)
        except Exception:
            brand.append(Gtk.Image(icon_name="security-high-symbolic",
                                   pixel_size=20))
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        names.append(label("shav", cls="shav-brand-title"))
        names.append(label("Центр защиты", cls="shav-brand-sub"))
        brand.append(names)
        # #135: в макете бренд стоит слева, а не по центру шапки
        hb.pack_start(brand)

        # «Назад» нужен только в узком режиме NavigationSplitView.
        self.back_btn = Gtk.Button(icon_name="go-previous-symbolic",
                                   tooltip_text="К разделам")
        self.back_btn.connect("clicked", lambda _b: self._leave_content())
        self.back_btn.set_visible(False)
        hb.pack_start(self.back_btn)

        search_btn = Gtk.Button(icon_name="system-search-symbolic",
                                tooltip_text="Поиск разделов (Ctrl+F)")
        search_btn.connect("clicked", lambda _b: self.search_actions())
        hb.pack_end(search_btn)

        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic",
                                  tooltip_text="Меню")
        pop = Gtk.Popover()
        vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b_refresh = Gtk.Button(label="Обновить всё", css_classes=["flat"])
        b_refresh.connect("clicked", lambda _b: self.refresh_all())
        vb.append(b_refresh)
        b_search = Gtk.Button(label="Поиск разделов", css_classes=["flat"])
        b_search.connect("clicked", lambda _b: self.search_actions())
        vb.append(b_search)
        b_theme = Gtk.Button(label="Сменить тему", css_classes=["flat"])
        b_theme.connect("clicked", lambda _b: self.toggle_theme())
        vb.append(b_theme)
        b_quit = Gtk.Button(label="Выход", css_classes=["flat"])
        b_quit.connect("clicked", lambda _b: self.close())
        vb.append(b_quit)
        pop.set_child(vb)
        menu_btn.set_popover(pop)
        hb.pack_end(menu_btn)
        return hb

    # -------------------------------------------------------------- навигация
    def _build_nav(self):
        self.nav_group_labels = []
        for group, names in NAV_GROUPS:
            if group:
                head = Gtk.ListBoxRow()
                head.set_selectable(False)
                head.set_activatable(False)
                head.set_child(label(group, cls="shav-nav-group"))
                head.set_name("__group__")
                self.listbox.append(head)
            for name in names:
                title, icon, _cls = APP_ROWS[name]
                box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                              spacing=10, margin_top=7, margin_bottom=7,
                              margin_start=10, margin_end=10)
                box.append(Gtk.Image(icon_name=icon, pixel_size=18))
                box.append(label(title))
                row = Gtk.ListBoxRow()
                row.set_child(box)
                row.set_name(name)
                self.listbox.append(row)
        self.listbox.connect("row-selected", self._on_row)

    def _build_daemon_card(self):
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        card.get_style_context().add_class("shav-daemon-card")
        card.set_margin_start(10)
        card.set_margin_end(10)
        card.set_margin_top(8)
        card.set_margin_bottom(10)
        self.daemon_icon = Gtk.Image(icon_name="network-offline-symbolic",
                                     pixel_size=18)
        card.append(self.daemon_icon)
        vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        vb.set_hexpand(True)
        vb.append(label("Демон shavd", cls="card-title"))
        self.daemon_state = label("не запущен",
                                  cls="shav-card-sub shav-chip shav-chip-warn")
        vb.append(self.daemon_state)
        card.append(vb)
        return card

    def _build_nav_split(self, sidebar):
        if _HAS_NAV_SPLIT:
            nav = Adw.NavigationSplitView(
                sidebar_width_fraction=0.22, min_sidebar_width=240,
                max_sidebar_width=340)
            side_page = Adw.NavigationPage.new(sidebar, "Разделы")
            nav.set_sidebar(side_page)
            content_page = Adw.NavigationPage.new(self.stack, "shav")
            nav.set_content(content_page)
            self._add_breakpoint(nav)
            return nav
        # Adw < 1.4: простая двухпанельная раскладка без split-view
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_start_child(sidebar)
        paned.set_end_child(self.stack)
        paned.set_position(260)
        return paned

    def _add_breakpoint(self, nav):
        """max-width: 840sp из макета: меню сворачивается, контент — отдельно."""
        if not _HAS_BREAKPOINT:
            return
        try:
            cond = None
            for spec in ("max-width: 840px", "max-width: 840sp"):
                try:
                    cond = Adw.BreakpointCondition.parse(spec)
                    break
                except Exception:
                    cond = None
            if cond is None:
                return
            bp = Adw.Breakpoint.new(cond)
            bp.add_setter(nav, "collapsed", True)
            bp.connect("apply", lambda _b: self._set_narrow(True))
            bp.connect("unapply", lambda _b: self._set_narrow(False))
            self.add_breakpoint(bp)
        except Exception:
            pass

    def _set_narrow(self, narrow):
        self._narrow = bool(narrow)
        self.back_btn.set_visible(self._narrow and self._content_shown())
        if not self._narrow:
            try:
                self.nav.set_show_content(True)
            except Exception:
                pass

    def _content_shown(self):
        try:
            return bool(self.nav.get_show_content())
        except Exception:
            return False

    def _leave_content(self):
        try:
            self.nav.set_show_content(False)
        except Exception:
            pass
        self.back_btn.set_visible(False)

    # ------------------------------------------------------------- поведение
    def _on_row(self, _lb, row):
        if row is None:
            return
        name = row.get_name()
        if not name or name == "__group__":
            return
        self.stack.set_visible_child_name(name)
        if self._narrow:
            try:
                self.nav.set_show_content(True)
            except Exception:
                pass
            self.back_btn.set_visible(True)
        page = self.pages.get(name)
        if page is not None and hasattr(page, "refresh"):
            try:
                page.refresh()
            except Exception:
                pass

    def _on_key(self, _c, keyval, _code, state):
        from gi.repository import Gdk
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if ctrl and keyval in (Gdk.KEY_f, Gdk.KEY_k, Gdk.KEY_F, Gdk.KEY_K):
            self.search_actions()
            return True
        return False

    def toast(self, text):
        try:
            t = Adw.Toast.new(text)
            t.set_timeout(3)
            self.toast_overlay.add_toast(t)
        except Exception:
            pass

    def refresh_all(self):
        for page in self.pages.values():
            if hasattr(page, "refresh"):
                try:
                    page.refresh()
                except Exception:
                    pass
        self._update_daemon()

    def _update_daemon(self):
        """Статус демона в фоне: RPC не должен подвешивать окно."""
        def job():
            try:
                ok = self.backend.daemon_running()
            except Exception:
                ok = False
            GLib.idle_add(self._apply_daemon, ok)
        threading.Thread(target=job, daemon=True).start()
        return True

    def _poll_daemon_once(self):
        self._update_daemon()
        return False

    def _apply_daemon(self, ok):
        self.daemon_state.set_text("работает" if ok else "не запущен")
        self.daemon_icon.set_from_icon_name(
            "network-transmit-receive-symbolic" if ok
            else "network-offline-symbolic")
        self.daemon_state.get_style_context().remove_class("shav-chip-ok")
        self.daemon_state.get_style_context().remove_class("shav-chip-warn")
        self.daemon_state.get_style_context().add_class(
            "shav-chip-ok" if ok else "shav-chip-warn")
        return False

    def toggle_theme(self):
        sm = Adw.StyleManager.get_default()
        if sm is None:
            return
        dark = bool(sm.get_dark()) if hasattr(sm, "get_dark") else sm.is_dark()
        sm.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT if dark
                            else Adw.ColorScheme.FORCE_DARK)
        ctx = self.shell.get_style_context()
        if dark:
            ctx.add_class("shav-shell-light")
        else:
            ctx.remove_class("shav-shell-light")

    # #57: поиск страниц (Ctrl+F, Ctrl+K). Только переходы и чтение.
    def search_actions(self):
        win = Gtk.Window(transient_for=self.get_root(), modal=True,
                         default_width=460, default_height=360)
        win.set_title("Поиск разделов")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                      margin_top=12, margin_bottom=12,
                      margin_start=12, margin_end=12)
        entry = Gtk.SearchEntry(placeholder_text="наприм. карантин, журнал, база")
        box.append(entry)
        lst = Gtk.ListBox()
        lst.get_style_context().add_class("boxed-list")
        nres = Gtk.Label(label="", xalign=0.0, margin_top=4)
        box.append(lst)
        box.append(nres)

        def populate(text):
            from .widgets import clear_listbox
            clear_listbox(lst)
            t = (text or "").strip().lower()
            found = 0
            for name, (title, icon, _cls) in APP_ROWS.items():
                if t and t not in title.lower() and t not in name:
                    continue
                row = Gtk.ListBoxRow()
                hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8,
                             margin_top=6, margin_bottom=6,
                             margin_start=10, margin_end=10)
                hb.append(Gtk.Image(icon_name=icon, pixel_size=16))
                hb.append(Gtk.Label(label=title, xalign=0.0))
                row.set_child(hb)
                row.set_name(name)
                lst.append(row)
                found += 1
            nres.set_text("%d разделов" % found if found else "ничего не найдено")

        def on_activate(_e):
            row = lst.get_selected_row()
            if row is not None:
                self.go_page(row.get_name())
                win.close()

        entry.connect("search-changed", lambda e: populate(e.get_text()))
        entry.connect("activate", on_activate)
        lst.connect("row-activated",
                    lambda _l, row: (self.go_page(row.get_name()), win.close()))
        populate("")
        win.set_child(box)
        win.present()
        entry.grab_focus()

    def go_page(self, name):
        if name not in self.pages:
            return
        self.stack.set_visible_child_name(name)
        self._select_row(name)

    def _select_row(self, name):
        """Выбрать строку навигации по маршруту, пропуская заголовки групп."""
        child = self.listbox.get_first_child()
        while child is not None:
            if getattr(child, "get_name", None) and child.get_name() == name:
                try:
                    self.listbox.select_row(child)
                except Exception:
                    pass
                return True
            child = child.get_next_sibling()
        return False
        page = self.pages.get(name)
        if page is not None and hasattr(page, "refresh"):
            try:
                page.refresh()
            except Exception:
                pass
