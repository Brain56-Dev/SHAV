#!/usr/bin/env python3
# gui/pages/timeline.py — «Лента времени» по прототипу (6.3).
import datetime

from gi.repository import Gtk

from ..protocol import Event
from ..widgets import (ShavPage, badge, empty_state, label, panel, path_label,
                       sev_badge)


class TimelinePage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "Лента времени",
                         "События защиты, сгруппированные по датам.",
                         eyebrow="НАБЛЮДЕНИЕ")
        refresh = Gtk.Button(label="Обновить")
        refresh.connect("clicked", lambda _b: self.refresh())
        self.add_action(refresh)

        self.panel_box, body = panel(
            "История событий", "", icon="chronometer-symbolic")
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
        body.append(self.content)
        self.body.append(self.panel_box)

    def refresh(self):
        from ..widgets import clear_widget
        clear_widget(self.content)
        try:
            running = self.backend.daemon_running()
        except Exception:
            running = False
        if not running:
            self.content.append(empty_state(
                "chronometer-symbolic", "История недоступна",
                "Для истории событий нужен shavd."))
            return
        try:
            events = [Event.from_json(e) for e in self.backend.events(1000)]
        except Exception:
            events = []
        if not events:
            self.content.append(empty_state(
                "chronometer-symbolic", "История пока пуста",
                "События будут собраны здесь по дням."))
            return
        by_day = {}
        for ev in events:
            if not ev.ts:
                continue
            day = datetime.datetime.fromtimestamp(ev.ts).strftime("%Y-%m-%d")
            by_day.setdefault(day, []).append(ev)

        line = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
        line.get_style_context().add_class("shav-timeline")
        for day in sorted(by_day, reverse=True):
            evs = by_day[day]
            line.append(label("%s · %d событий" % (day, len(evs)),
                              cls="shav-card-title"))
            for ev in evs[:50]:
                event = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                                spacing=4)
                event.get_style_context().add_class("shav-event")
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                              spacing=8)
                pill = {"threat": "high", "quarantine": "medium",
                        "verdict": "low"}.get(ev.ev, "clean")
                row.append(sev_badge(pill))
                row.append(label("%s" % (
                    datetime.datetime.fromtimestamp(ev.ts).strftime("%H:%M:%S")
                    if ev.ts else "—"), cls="shav-card-sub"))
                row.append(label(ev.ev or "событие"))
                event.append(row)
                event.append(path_label(ev.path or ev.sha256[:24] or "—"))
                line.append(event)
        self.content.append(line)
