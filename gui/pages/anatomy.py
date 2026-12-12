#!/usr/bin/env python3
# gui/pages/anatomy.py — «Анатомия находки» по прототипу (6.3).
from gi.repository import Gtk

from ..protocol import FileHistory
from ..widgets import (ShavPage, badge, empty_state, field, label,
                       make_column_view, panel, quick, Row)


class AnatomyPage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "Анатомия находки",
                         "Вердикт, движок, оценка и совпавшие сигнатуры.",
                         eyebrow="НАБЛЮДЕНИЕ")

        self.search_panel, search = panel(
            "Поиск по хешу", "Введите 64 шестнадцатеричных символа SHA-256.",
            icon="system-search-symbolic")
        self.entry = Gtk.Entry(placeholder_text="Например, a1b2… (64 hex)")
        self.entry.get_style_context().add_class("mono")
        self.entry.connect("activate", lambda _e: self.refresh())
        search.append(field("SHA-256 находки", self.entry))
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn = Gtk.Button(label="Разобрать", css_classes=["suggested-action"])
        btn.connect("clicked", lambda _b: self.refresh())
        actions.append(btn)
        back = Gtk.Button(label="Открыть паспорт")
        back.connect("clicked", lambda _b: self._back())
        actions.append(back)
        search.append(actions)
        self.hint = label("", cls="shav-card-sub", wrap=True)
        search.append(self.hint)
        self.body.append(self.search_panel)

        self.panel_box, self.body_box = panel(
            "Совпавшие сигнатуры", "", icon="system-search-symbolic")
        self.badge_holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        head = self.panel_box.get_first_child()
        if head is not None:
            self.badge_holder.set_valign(Gtk.Align.START)
            self.badge_holder.append(badge("нет данных", "muted"))
            head.append(self.badge_holder)
        self.body.append(self.panel_box)
        self._show_initial()

    def _show_initial(self):
        from ..widgets import clear_widget
        clear_widget(self.body_box)
        self.hint.set_text("")
        self.body_box.append(empty_state(
            "system-search-symbolic", "Шаг 1 — укажите хеш",
            "Анатомия строится по вердиктам журнала для этого SHA-256."))

    def _set_badge(self, text, kind):
        from ..widgets import clear_widget
        clear_widget(self.badge_holder)
        self.badge_holder.append(badge(text, kind))

    def refresh(self):
        from ..widgets import clear_widget
        sha = (self.entry.get_text() or "").strip().lower()
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            clear_widget(self.body_box)
            self.hint.set_text("")
            self._set_badge("нужен sha256", "warn")
            self.body_box.append(empty_state(
                "dialog-error-symbolic", "Неверный хеш",
                "Для анатомии нужен SHA-256: 64 hex-символа."))
            return
        try:
            data = self.backend.history(sha)
        except Exception:
            data = None
        if not data:
            clear_widget(self.body_box)
            self._set_badge("журнал недоступен", "warn")
            self.body_box.append(empty_state(
                "dialog-error-symbolic", "Журнал недоступен",
                "История и вердикты требуют работающего shavd."))
            return
        fh = FileHistory.from_json(data)
        clear_widget(self.body_box)
        if not fh.verdicts:
            self._set_badge("вердиктов нет", "muted")
            self.hint.set_text("")
            self.body_box.append(empty_state(
                "emblem-ok-symbolic", "Совпадений не найдено",
                "Анатомия появится после проверки файла."))
            return
        self._set_badge("вердиктов: %d" % len(fh.verdicts), "ok")
        self.hint.set_text("доверие: %s · изменений: %s" % (
            fh.trust, fh.changes))

        rows = []
        for v in fh.verdicts:
            for s in (v.signatures or ["—"]):
                rows.append({"sig": s, "engine": v.engine or "—",
                             "score": v.score,
                             "verdict": v.verdict or "unknown"})
        table, store = make_column_view(
            [("sig", "Сигнатура", 320), ("engine", "Движок", 90),
             ("score", "Оценка", 80), ("verdict", "Вердикт", 120)])
        for r in rows:
            store.append(Row(**r))
        self.body_box.append(table)
        self.body_box.append(quick("id", "Открыть паспорт файла",
                                   "история и переходы",
                                   on_click=self._back))

    def _back(self):
        sha = (self.entry.get_text() or "").strip()
        root = self.get_root()
        if root is None or not hasattr(root, "pages"):
            return
        page = root.pages.get("passport")
        if page is not None and sha:
            try:
                page.entry.set_text(sha)
            except Exception:
                pass
            root.go_page("passport")
