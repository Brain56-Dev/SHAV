#!/usr/bin/env python3
# gui/pages/database.py — База сигнатур (6.1). ColumnView-фабрика.
from gi.repository import Gtk

from ..widgets import Row, label, make_column_view, scrolled, clear_liststore


class DatabasePage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("База сигнатур", cls="shav-title"))

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.filter = Gtk.SearchEntry(placeholder_text="фильтр…")
        self.filter.set_hexpand(True)
        self.filter.connect("search-changed", lambda _e: self._apply_filter())
        row.append(self.filter)
        refresh = Gtk.Button(label="Обновить")
        refresh.connect("clicked", lambda _b: self.refresh())
        row.append(refresh)
        self.append(row)

        self.view, self.store = make_column_view(
            [("kind", "Тип", 48), ("name", "Имя", 260), ("value", "Значение", 380)])
        self.append(scrolled(self.view))
        self._all = []

    def refresh(self):
        self._all = self.backend.db_export()
        clear_liststore(self.store)
        self._apply_filter()

    def _apply_filter(self):
        flt = self.filter.get_text().lower()
        clear_liststore(self.store)
        rows = [r for r in self._all if not flt
                or flt in r["name"].lower() or flt in r["value"].lower()]
        for r in rows[:5000]:
            self.store.append(Row(**r))