#!/usr/bin/env python3
# gui/pages/threats.py — Угрозы (6.1).
from gi.repository import Gtk

from ..protocol import Event
from ..widgets import label, scrolled, sev_badge


class ThreatsPage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("Угрозы", cls="shav-title"))
        self.append(label("события threat из истории демона", cls="shav-subtitle"))
        self.refresh_btn = Gtk.Button(label="Обновить")
        self.refresh_btn.connect("clicked", lambda _b: self.refresh())
        self.append(self.refresh_btn)

        self.view = Gtk.ListBox()
        self.view.get_style_context().add_class("boxed-list")
        self.append(scrolled(self.view))

    def refresh(self):
        # удалим старые строки
        while True:
            r = self.view.get_row_at_index(0)
            if not r:
                break
            self.view.remove(r)
        events = self.backend.events(limit=500)
        threats = [Event.from_json(e) for e in events
                   if e.get("ev") in ("threat", "verdict")
                   and e.get("verdict") == "threat"]
        if not threats:
            self.view.append(Gtk.Label(label="пока нет угроз — поздравляю",
                                       margin_top=10, margin_bottom=10))
            return
        for ev in threats:
            b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10,
                        margin_top=6, margin_bottom=6,
                        margin_start=10, margin_end=10)
            b.append(sev_badge("high"))
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            vb.set_hexpand(True)
            vb.append(label(ev.path or ev.sha256[:12], wrap=True))
            vb.append(label("%s · engine=%s · score=%s" % (
                ev.sha256[:16] if ev.sha256 else "", ev.engine, ev.score),
                cls="card-sub"))
            b.append(vb)
            self.view.append(Gtk.ListBoxRow(child=b))