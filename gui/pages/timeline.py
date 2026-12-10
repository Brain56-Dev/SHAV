#!/usr/bin/env python3
# gui/pages/timeline.py — Лента времени: события по дням (6.1).
from gi.repository import Gtk

from ..protocol import Event
from ..widgets import label, scrolled, sev_badge, clear_listbox


class TimelinePage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("Лента времени", cls="shav-title"))
        self.append(label("агрегация событий по дням", cls="shav-subtitle"))
        refresh = Gtk.Button(label="Обновить")
        refresh.connect("clicked", lambda _b: self.refresh())
        self.append(refresh)

        self.view = Gtk.ListBox()
        self.view.get_style_context().add_class("boxed-list")
        self.append(scrolled(self.view))

    def refresh(self):
        clear_listbox(self.view)
        try:
            events = [Event.from_json(e) for e in self.backend.events(1000)]
        except Exception:
            events = []
        if not events:
            self.view.append(Gtk.Label(label="нет событий",
                                       margin_top=10, margin_bottom=10))
            return
        import datetime
        by_day = {}
        for ev in events:
            if not ev.ts:
                continue
            day = datetime.datetime.fromtimestamp(ev.ts).strftime("%Y-%m-%d")
            by_day.setdefault(day, []).append(ev)
        for day in sorted(by_day, reverse=True):
            evs = by_day[day]
            head = Gtk.Label(label="%s — %d событий" % (day, len(evs)),
                             xalign=0.0)
            head.get_style_context().add_class("card-title")
            self.view.append(Gtk.ListBoxRow(child=head))
            for ev in evs[:50]:
                b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8,
                            margin_top=2, margin_bottom=2,
                            margin_start=12, margin_end=12)
                pill = {"threat": "high", "quarantine": "medium",
                        "verdict": "low"}.get(ev.ev, "clean")
                b.append(sev_badge(pill))
                vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                vb.set_hexpand(True)
                vb.append(label("%s %s" % (ev.ev, ev.path or ev.sha256[:16]),
                                wrap=True))
                b.append(vb)
                self.view.append(Gtk.ListBoxRow(child=b))