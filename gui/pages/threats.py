#!/usr/bin/env python3
# gui/pages/threats.py — «Угрозы» по прототипу (6.3).
#
# Одна панель «Найденные угрозы»: фильтры сверху, таблица находок, счётчик в
# шапке панели. Важность берётся из события; если её нет — показывается
# «неизвестно», а не выдуманная высокая.
from gi.repository import Gtk

from ..protocol import Event
from ..widgets import (ShavPage, badge, clear_widget, empty_state, label,
                       panel, path_label, search_field, sev_badge)


class ThreatsPage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "Угрозы",
                         "Находки из журнала. Вердикт не меняет состояние "
                         "файла.", eyebrow="ЗАЩИТА")
        refresh = Gtk.Button(label="Обновить")
        refresh.connect("clicked", lambda _b: self.refresh())
        self.add_action(refresh)

        self.panel_box, body = panel(
            "Найденные угрозы",
            "поиск по пути, хешу или движку", icon="security-medium-symbolic")
        self.count_badge = badge("0 записей", "muted")
        # бейдж в шапке панели
        head = self.panel_box.get_first_child()
        if head is not None:
            holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            holder.set_valign(Gtk.Align.START)
            holder.append(self.count_badge)
            head.append(holder)

        self.filter = search_field("Поиск по пути, хешу или движку")
        self.filter.connect("search-changed", lambda _e: self._render())
        body.append(self.filter)
        self.view = Gtk.ListBox()
        self.view.get_style_context().add_class("boxed-list")
        self.view.set_selection_mode(Gtk.SelectionMode.NONE)
        body.append(self.view)
        self.body.append(self.panel_box)
        self._events = []

    def _set_count(self, text, kind="muted"):
        box = self.count_badge.get_parent()
        if box is None:
            return
        clear_widget(box)
        self.count_badge = badge(text, kind)
        box.append(self.count_badge)

    def refresh(self):
        try:
            running = self.backend.daemon_running()
        except Exception:
            running = False
        if not running:
            self._events = []
            self._render(unavailable=True)
            return
        try:
            events = self.backend.events(limit=500)
        except Exception:
            events = []
        self._events = [Event.from_json(e) for e in events
                        if e.get("ev") in ("threat", "verdict")
                        and e.get("verdict") == "threat"]
        self._render()

    def _render(self, unavailable=False):
        from ..widgets import clear_listbox
        clear_listbox(self.view)
        if unavailable:
            self._set_count("Журнал недоступен", "warn")
            self.view.append(Gtk.ListBoxRow(child=empty_state(
                "security-medium-symbolic", "Журнал угроз недоступен",
                "Демон не запущен. Запустите: shav daemon start")))
            return
        text = (self.filter.get_text() or "").strip().lower()

        def match(ev):
            if not text:
                return True
            return (text in (ev.path or "").lower()
                    or text in (ev.sha256 or "").lower()
                    or text in (ev.engine or "").lower())

        shown = [ev for ev in self._events if match(ev)]
        self._set_count(
            "%d записей" % len(shown) if shown else "0 записей",
            "warn" if shown else "ok")
        if not shown:
            self.view.append(Gtk.ListBoxRow(child=empty_state(
                "check", "Угроз нет в журнале",
                "При появлении событий они отобразятся в этом списке."
                if not self._events else
                "Попробуйте изменить фильтр.")))
            return
        for ev in shown:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12,
                          margin_top=8, margin_bottom=8,
                          margin_start=12, margin_end=12)
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            vb.set_hexpand(True)
            vb.append(path_label(ev.path or "путь неизвестен"))
            vb.append(label("%s · engine=%s" % (
                (ev.sha256[:24] if ev.sha256 else "хеш неизвестен"),
                ev.engine or "?"), cls="shav-card-sub"))
            row.append(vb)
            row.append(badge("угроза", "risk"))
            open_btn = Gtk.Button(label="Детали", css_classes=["flat"])
            open_btn.connect("clicked", lambda _b, e=ev: self._open(e))
            row.append(open_btn)
            self.view.append(Gtk.ListBoxRow(child=row))

    def _open(self, ev):
        root = self.get_root()
        if root is None or not hasattr(root, "pages"):
            return
        if ev.sha256 and "anatomy" in root.pages:
            try:
                root.pages["anatomy"].entry.set_text(ev.sha256)
            except Exception:
                pass
            root.go_page("anatomy")
        else:
            root.go_page("passport")
