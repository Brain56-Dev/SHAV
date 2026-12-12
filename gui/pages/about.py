#!/usr/bin/env python3
# gui/pages/about.py — О программе (6.1).
from gi.repository import Gtk

from ..widgets import label, logo_texture, scrolled


class AboutPage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=24, margin_bottom=24,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(Gtk.Image.new_from_paintable(logo_texture(96)))
        self.append(label("shav 6.2.2", cls="shav-title"))
        self.append(label("сигнатурный антивирус на Python/Rust/C++",
                          cls="shav-subtitle"))
        self.text = label("", wrap=True, xalign=0.0, selectable=True)
        self.text.get_style_context().add_class("mono")
        self.append(scrolled(self.text, height=180))

    def refresh(self):
        try:
            ver = self.backend.version()
        except Exception:
            ver = "—"
        from ..backend import CONF, DB_FILE
        self.text.set_text("%s\n\nконфиг: %s\nбаза: %s" % (
            ver, CONF, DB_FILE))