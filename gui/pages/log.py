#!/usr/bin/env python3
# gui/pages/log.py — Журнал (6.1).
from gi.repository import Gtk

from ..widgets import label, scrolled


class LogPage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("Журнал", cls="shav-title"))
        refresh = Gtk.Button(label="Обновить")
        refresh.connect("clicked", lambda _b: self.refresh())
        self.append(refresh)

        self.text = label("", wrap=False, xalign=0.0, selectable=True)
        self.text.get_style_context().add_class("mono")
        sw = scrolled(self.text)
        sw.set_size_request(-1, 420)
        self.append(sw)

    def refresh(self):
        lines = self.backend.log_lines(limit=400)
        self.text.set_text("".join(lines) if lines else "журнал пуст")