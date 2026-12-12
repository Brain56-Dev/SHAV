#!/usr/bin/env python3
# gui/pages/database.py — «База сигнатур» по прототипу (6.3).
from gi.repository import Gtk

from ..widgets import (ShavPage, badge, clear_liststore, empty_state, label,
                       make_column_view, panel, search_field, Row, select)


class DatabasePage(ShavPage):
    KINDS = ["Все типы", "H · SHA-256", "M · MD5", "B · байты",
             "R · содержимое", "F · имя файла"]

    def __init__(self, backend):
        super().__init__(backend, "База сигнатур",
                         "Локальный каталог и поиск по названию.",
                         eyebrow="ЗАЩИТА")
        refresh = Gtk.Button(label="Перечитать базу")
        refresh.connect("clicked", lambda _b: self.refresh())
        self.add_action(refresh)

        self.panel_box, body = panel(
            "Локальные сигнатуры", "", icon="database-symbolic",
            badge_widget=badge("Локально", "ok"))

        filters = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.filter = search_field("Поиск по имени или значению")
        self.filter.connect("search-changed", lambda _e: self._apply_filter())
        filters.append(self.filter)
        self.kind = select(self.KINDS)
        self.kind.connect("notify::selected",
                          lambda *_a: self._apply_filter())
        filters.append(self.kind)
        body.append(filters)

        self.count = label("", cls="shav-card-sub")
        body.append(self.count)
        self.err_holder = Gtk.Box()
        body.append(self.err_holder)

        self.table, self.store = make_column_view(
            [("kind", "Тип", 64), ("name", "Имя", 280),
             ("value", "Значение", 420)])
        self.table.set_vexpand(True)
        body.append(self.table)
        self.empty = empty_state("database-symbolic", "База не читается",
                                 "Проверьте файл базы через shav db verify.")
        body.append(self.empty)
        self.body.append(self.panel_box)
        self._all = []

    def refresh(self):
        from ..widgets import clear_widget, notice
        clear_widget(self.err_holder)
        try:
            self._all = self.backend.db_export() or []
        except Exception:
            self._all = []
        err = self.backend.error("db")
        if err:
            self.err_holder.append(notice(
                "warn", "База не читается", err))
        self.table.set_visible(bool(self._all) and not err)
        self.empty.set_visible(not self._all and not err)
        self._apply_filter()

    def _apply_filter(self):
        flt = (self.filter.get_text() or "").strip().lower()
        idx = self.kind.get_selected()
        kind = ""
        if idx not in (0, Gtk.INVALID_LIST_POSITION):
            kind = self.KINDS[idx].split(" ")[0]
        rows = [r for r in self._all
                if (not flt
                    or flt in str(r.get("name", "")).lower()
                    or flt in str(r.get("value", "")).lower())
                and (not kind or str(r.get("kind", "")) == kind)]
        clear_liststore(self.store)
        for r in rows[:5000]:
            self.store.append(Row(**r))
        if not self._all:
            self.count.set_text("")
        elif not rows:
            self.count.set_text("по фильтру ничего не найдено")
        else:
            self.count.set_text("показано %d из %d" % (len(rows[:5000]),
                                                       len(self._all)))
