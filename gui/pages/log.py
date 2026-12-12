#!/usr/bin/env python3
# gui/pages/log.py — «Журнал» по прототипу (6.3).
from gi.repository import Gtk

from ..widgets import ShavPage, badge, empty_state, label, panel, search_field


class LogPage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "Журнал",
                         "Текстовый журнал запусков и событий защиты.",
                         eyebrow="НАБЛЮДЕНИЕ")
        refresh = Gtk.Button(label="Обновить")
        refresh.connect("clicked", lambda _b: self.refresh())
        self.add_action(refresh)

        self.panel_box, body = panel(
            "Последние записи", "", icon="document-open-recent-symbolic",
            badge_widget=badge("Только чтение", "muted"))

        self.filter = search_field("Поиск по журналу")
        self.filter.connect("search-changed", lambda _e: self._render())
        body.append(self.filter)

        self.count = label("", cls="shav-card-sub")
        body.append(self.count)

        self.text = Gtk.TextView()
        self.text.set_editable(False)
        self.text.set_cursor_visible(False)
        self.text.set_monospace(True)
        self.text.set_wrap_mode(Gtk.WrapMode.NONE)
        self.text.set_top_margin(8)
        self.text.set_left_margin(10)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_child(self.text)
        sw.set_min_content_height(420)
        body.append(sw)

        self.empty = empty_state("document-open-recent-symbolic",
                                 "Журнал пуст",
                                 "Записи появятся после первых проверок.")
        body.append(self.empty)
        self.err_holder = Gtk.Box()
        body.append(self.err_holder)
        self.body.append(self.panel_box)
        self._lines = []

    def refresh(self):
        from ..widgets import clear_widget, notice
        clear_widget(self.err_holder)
        self._err = ""
        try:
            self._lines = self.backend.log_lines(limit=400) or []
        except Exception:
            self._lines = []
        self._err = self.backend.error("log")
        if self._err:
            self.err_holder.append(notice("warn", "Журнал недоступен",
                                          self._err))
        self._render()

    def _render(self):
        needle = (self.filter.get_text() or "").strip()
        lines = self._lines
        if needle:
            low = needle.lower()
            lines = [ln for ln in lines if low in ln.lower()]
        self.empty.set_visible(not lines)
        self.text.get_parent().set_visible(bool(lines))
        if lines:
            self.count.set_text("%d строк%s" % (
                len(lines),
                " (из %d)" % len(self._lines)
                if needle and len(lines) != len(self._lines) else ""))
        else:
            self.count.set_text("ничего не найдено" if needle
                                else "журнал пуст")
        self.text.get_buffer().set_text("".join(lines) if lines else "")
