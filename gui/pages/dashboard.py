#!/usr/bin/env python3
# gui/pages/dashboard.py — Сводка (6.1).
from gi.repository import Gtk

from ..protocol import Stats
from ..widgets import card, label, scrolled, stat_card


class DashboardPage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("Сводка", cls="shav-title"))
        self.append(label("состояние антивируса и демона", cls="shav-subtitle"))

        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        self.cards = {}
        for i, (key, title, cls) in enumerate([
                ("files", "Файлов в истории", ""),
                ("verdicts", "Вердиктов", ""),
                ("threats", "Угроз", "red"),
                ("uptime", "Демон", ""),
                ("events", "Событий", ""),
                ("trusted", "Доверенных", "green")]):
            c, v = stat_card(title, cls)
            c.set_size_request(150, 90)
            grid.attach(c, i % 3, i // 3, 1, 1)
            self.cards[key] = v
        self.append(grid)

        self.daemon_line = label("", xalign=0.0)
        self.append(self.daemon_line)

    def refresh(self):
        resp = self.backend.stats()
        st = Stats.from_json(resp.get("stats"))
        self.cards["files"].set_text(str(st.files))
        self.cards["verdicts"].set_text(str(st.verdicts))
        self.cards["threats"].set_text(str(st.threats))
        self.cards["events"].set_text(str(st.events))
        up = st.uptime_s
        self.cards["uptime"].set_text("%dм" % (up // 60) if up else "—")
        self.cards["trusted"].set_text("—")
        running = self.backend.daemon_running()
        self.daemon_line.set_text(
            "демон shavd: %s" % (
                "работает (serve-ядро py)" if running else "не запущен"))