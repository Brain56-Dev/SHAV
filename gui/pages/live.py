#!/usr/bin/env python3
# gui/pages/live.py — Камера наблюдения: подписка на события (6.1).
from gi.repository import Gtk

from ..backend import shavd_socket
from ..protocol import Event
from ..widgets import label, scrolled, sev_badge, clear_listbox


class LivePage(Gtk.Box):
    """Лента живых событий: подписка subscribe через демон.

    При работающем демоне читаем события `events` (polling-подход,
    в GUI нет subprocess и прямых CLI-вызовов). Каждые 2с обновляем.
    """
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("Камера наблюдения", cls="shav-title"))
        self.append(label("поток событий защиты в реальном времени",
                          cls="shav-subtitle"))
        self.view = Gtk.ListBox()
        self.view.get_style_context().add_class("boxed-list")
        self.append(scrolled(self.view))
        self._rows = []

        from gi.repository import GLib
        self._timer = GLib.timeout_add(2000, self._poll)

    def _poll(self):
        try:
            self.refresh()
        except Exception:
            pass
        return True

    def refresh(self):
        try:
            events = self.backend.events(limit=100)
        except Exception:
            events = []
        clear_listbox(self.view)
        if not events:
            self.view.append(Gtk.Label(
                label="демон не запущен или нет событий — shav daemon start",
                margin_top=10, margin_bottom=10))
            return
        for e in reversed(events[-60:]):
            ev = Event.from_json(e)
            b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10,
                        margin_top=4, margin_bottom=4,
                        margin_start=10, margin_end=10)
            pill = {"threat": "high", "verdict": "low",
                    "scan": "clean", "quarantine": "medium"}.get(ev.ev, "clean")
            b.append(sev_badge(pill))
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            vb.set_hexpand(True)
            vb.append(label("%s — %s" % (ev.ev, ev.path or ev.sha256[:16]),
                            wrap=True))
            vb.append(label("%s · engine=%s" % (ev.ts, ev.engine), cls="card-sub"))
            b.append(vb)
            self.view.append(Gtk.ListBoxRow(child=b))