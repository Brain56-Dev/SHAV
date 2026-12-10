#!/usr/bin/env python3
# gui/window.py — ShavWindow: Adw.NavigationSplitView, Stack, реестр страниц (6.1).
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from .backend import Backend
from .widgets import logo_texture, label
from . import pages

APP_ROWS = (
    ("Сводка", "dashboard", "view-grid-symbolic", pages.DashboardPage),
    ("Скан", "scan", "system-run-symbolic", pages.ScanPage),
    ("Угрозы", "threats", "security-medium-symbolic", pages.ThreatsPage),
    ("Карантин", "quarantine", "folder-drag-accept-symbolic", pages.QuarantinePage),
    ("База", "database", "database-symbolic", pages.DatabasePage),
    ("Журнал", "log", "document-open-recent-symbolic", pages.LogPage),
    ("Живой монитор", "live", "camera-video-symbolic", pages.LivePage),
    ("Лента времени", "timeline", "chronometer-symbolic", pages.TimelinePage),
    ("Паспорт", "passport", "actor-symbolic", pages.PassportPage),
    ("Анатомия", "anatomy", "system-search-symbolic", pages.AnatomyPage),
    ("Настройки", "settings", "emblem-system-symbolic", pages.SettingsPage),
    ("О программе", "about", "help-about-symbolic", pages.AboutPage),
)


# необходимые API для заголовка сохраняем; навигация — с fallback для Adw < 1.4
try:
    _HAS_NAV_SPLIT = hasattr(Adw, "NavigationSplitView")
except AttributeError:
    _HAS_NAV_SPLIT = False


class ShavWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, default_width=1100, default_height=700)
        self.set_title("shav")
        self.backend = Backend()

        # шапка: через Adw.ToolbarView — set_titlebar на Adw.ApplicationWindow
        # не поддерживается (GTK 4.14+, Ubuntu 24.04)
        self.toolbar = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        t = label("shav", cls="title")
        s = label("сигнатурный антивирус", cls="subtitle")
        title_box.append(t)
        title_box.append(s)
        hb.set_title_widget(title_box)
        self.toolbar.add_top_bar(hb)

        # меню
        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic")
        pop = Gtk.Popover()
        vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b_refresh = Gtk.Button(label="Обновить всё",
                               css_classes=["flat"])
        b_refresh.connect("clicked", lambda _b: self.refresh_all())
        vb.append(b_refresh)
        b_theme = Gtk.Button(label="Сменить тему",
                             css_classes=["flat"])
        b_theme.connect("clicked", lambda _b: self.toggle_theme())
        vb.append(b_theme)
        b_quit = Gtk.Button(label="Выход", css_classes=["flat"])
        b_quit.connect("clicked", lambda _b: self.close())
        vb.append(b_quit)
        pop.set_child(vb)
        menu_btn.set_popover(pop)
        hb.pack_end(menu_btn)

        # боковая панель
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.pages = {}
        for title, name, _icon, cls in APP_ROWS:
            page = cls(self.backend)
            self.pages[name] = page
            self.stack.add_titled(page, name, title)

        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.listbox.get_style_context().add_class("navigation-sidebar")
        for _title, name, icon, _cls in APP_ROWS:
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                              spacing=10, margin_top=6, margin_bottom=6,
                              margin_start=12, margin_end=12)
            row_box.append(Gtk.Image(icon_name=icon, pixel_size=18))
            row_box.append(label(_title))
            r = Gtk.ListBoxRow()
            r.set_child(row_box)
            r.set_name(name)
            self.listbox.append(r)
        self.listbox.connect("row-selected", self._on_row)

        if _HAS_NAV_SPLIT:
            nav = Adw.NavigationSplitView(
                sidebar_width_fraction=0.22, min_sidebar_width=200,
                max_sidebar_width=340)

            side_page = Adw.NavigationPage.new(self.listbox, "Разделы")
            nav.set_sidebar(side_page)

            main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            main_box.append(self.stack)
            content_page = Adw.NavigationPage.new(main_box, "shav")
            nav.set_content(content_page)
        else:
            # Adw < 1.4: NavigationSplitView нет — простая двухпанельная раскладка
            nav = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
            side_scroll = Gtk.ScrolledWindow()
            side_scroll.set_child(self.listbox)
            side_scroll.set_size_request(200, -1)
            nav.set_start_child(side_scroll)
            main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            main_box.append(self.stack)
            nav.set_end_child(main_box)
            nav.set_position(220)

        self.toast_overlay = Adw.ToastOverlay(child=nav)
        self.toolbar.set_content(self.toast_overlay)
        self.set_content(self.toolbar)

        self.listbox.select_row(self.listbox.get_row_at_index(0))

    def _on_row(self, _lb, row):
        if row is not None:
            name = row.get_name()
            self.stack.set_visible_child_name(name)
            page = self.pages.get(name)
            if page is not None and hasattr(page, "refresh"):
                try:
                    page.refresh()
                except Exception:
                    pass

    def toast(self, text):
        try:
            t = Adw.Toast.new(text)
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

    def toggle_theme(self):
        app = self.get_application()
        sm = Adw.StyleManager.get_default()
        sm.set_color_scheme(
            Adw.ColorScheme.FORCE_LIGHT
            if sm.is_dark() else Adw.ColorScheme.FORCE_DARK)

    # #57: локальный поиск страниц (Ctrl+F). Только переходы и безопасные
    # операции чтения; выбор страницы сам по себе ничего не перемещает.
    def search_actions(self):
        def clear_children(box):
            if hasattr(box, "remove_all"):
                try:
                    box.remove_all()
                    return
                except Exception:
                    pass
            child = box.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                box.remove(child)
                child = nxt

        win = Gtk.Window(transient_for=self.get_root(), modal=True,
                         default_width=420, default_height=320)
        win.set_title("Поиск действий")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                      margin_top=12, margin_bottom=12,
                      margin_start=12, margin_end=12)
        entry = Gtk.SearchEntry(placeholder_text="наприм. карантин, журнал, база")
        box.append(entry)
        lst = Gtk.ListBox()
        lst.get_style_context().add_class("boxed-list")
        row_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        nres = Gtk.Label(label="", xalign=0.0, margin_top=4)
        row_box.append(lst)
        row_box.append(nres)
        box.append(row_box)

        def populate(text):
            clear_children(lst)
            t = (text or "").strip().lower()
            found = 0
            for _title, name, _icon, _cls in APP_ROWS:
                if t and t not in _title.lower() and t not in name:
                    continue
                r = Gtk.ListBoxRow()
                r.set_child(Gtk.Label(label=_title, xalign=0.0, margin_top=6,
                                      margin_bottom=6, margin_start=10, margin_end=10))
                r.set_name(name)
                lst.append(r)
                found += 1
            nres.set_text("%d страниц" % found if found else "ничего не найдено")
            return found

        def on_activate(_e):
            row = lst.get_selected_row()
            if row is not None:
                self.go_page(row.get_name())
                win.close()

        def on_row_activated(_l, row):
            self.go_page(row.get_name())
            win.close()

        entry.connect("search-changed", lambda e: populate(e.get_text()))
        entry.connect("activate", on_activate)
        lst.connect("row-activated", on_row_activated)
        populate("")
        win.set_child(box)
        win.present()
        entry.grab_focus()

    def go_page(self, name):
        if name in self.pages:
            self.stack.set_visible_child_name(name)
            idx = list(self.pages).index(name)
            row = self.listbox.get_row_at_index(idx)
            if row is not None:
                try:
                    self.listbox.select_row(row)
                except Exception:
                    pass
            page = self.pages.get(name)
            if page is not None and hasattr(page, "refresh"):
                try:
                    page.refresh()
                except Exception:
                    pass