#!/usr/bin/env python3
# gui/pages/live.py — «Живой монитор» по прототипу (6.3).
from gi.repository import GLib, Gtk

from ..protocol import Event
from ..widgets import (ShavPage, badge, empty_state, label, notice, panel,
                       path_label, sev_badge)

MODULES = (("apps", "Активность приложений", "applications-system-symbolic"),
           ("encryption", "Мониторинг шифрования", "channel-secure-symbolic"),
           ("network", "Мониторинг сети", "network-wired-symbolic"))


class LivePage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "Живой монитор",
                         "Поток событий от shavd. Модули ниже — концепт.",
                         eyebrow="НАБЛЮДЕНИЕ")
        self.paused = False
        self._busy = False
        self._section = ""

        self.pause_btn = Gtk.ToggleButton(label="Пауза")
        self.pause_btn.connect("toggled", self._on_pause)
        self.add_action(self.pause_btn)

        self.notice_box = Gtk.Box()
        self.body.append(self.notice_box)

        self.panel_box, body = panel(
            "События защиты", "Сканирования, вердикты и находки.",
            icon="camera-video-symbolic")
        self.status_holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        head = self.panel_box.get_first_child()
        if head is not None:
            self.status_holder.set_valign(Gtk.Align.START)
            self.status_holder.append(badge("Неактивен", "warn"))
            head.append(self.status_holder)

        tabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self.tab_buttons = {}
        for key, title in (("", "Общий поток"),) + tuple(
                (k, s) for k, s, _i in MODULES):
            btn = Gtk.ToggleButton(label=title)
            btn.connect("clicked", lambda _b, k=key: self._select(k))
            self.tab_buttons[key] = btn
            tabs.append(btn)
        body.append(tabs)

        self.view = Gtk.ListBox()
        self.view.get_style_context().add_class("boxed-list")
        self.view.set_selection_mode(Gtk.SelectionMode.NONE)
        body.append(self.view)
        self.body.append(self.panel_box)
        self._events = []
        self._select("")

        self._timer = GLib.timeout_add(2000, self._poll)

    # ------------------------------------------------------------ состояния
    def _select(self, key):
        self._section = key
        for k, btn in self.tab_buttons.items():
            btn.set_active(k == key)
        self.refresh_async()

    def _set_status(self, text, kind):
        from ..widgets import clear_widget
        clear_widget(self.status_holder)
        self.status_holder.append(badge(text, kind))

    def _set_notice(self, kind, title, text):
        from ..widgets import clear_widget
        clear_widget(self.notice_box)
        self.notice_box.append(notice(kind, title, text))

    def _on_pause(self, btn):
        self.paused = bool(btn.get_active())
        btn.set_label("Продолжить" if self.paused else "Пауза")
        self._set_status("Пауза" if self.paused else "Подключён",
                         "warn" if self.paused else "ok")

    def _poll(self):
        try:
            if not self.paused and self.get_mapped() and not self._busy:
                self.refresh_async()
        except Exception:
            pass
        return True

    # ------------------------------------------------------------ данные
    def refresh_async(self):
        """#132: опрос идёт в фоне, результат — в главный поток."""
        if self._busy:
            return

        def load():
            running = False
            try:
                running = bool(self.backend.daemon_running())
            except Exception:
                running = False
            events = []
            if running:
                try:
                    events = self.backend.events(limit=100) or []
                except Exception:
                    events = []
            return {"running": running, "events": events}

        self._busy = True
        self.backend.run_async(load, self._apply)

    def refresh(self):
        """Синхронный путь (кнопки, тесты): сразу загрузить и показать."""
        running = False
        try:
            running = bool(self.backend.daemon_running())
        except Exception:
            running = False
        events = []
        if running:
            try:
                events = self.backend.events(limit=100) or []
            except Exception:
                events = []
        self._apply({"running": running, "events": events})

    def _apply(self, data):
        from ..widgets import clear_listbox
        self._busy = False
        if isinstance(data, Exception):
            data = {"running": False, "events": [],
                    "error": "%s: %s" % (type(data).__name__, data)}
        running = bool(data.get("running"))
        events = data.get("events") or []
        self._events = events

        clear_listbox(self.view)
        if self._section:
            self._set_status("Концепт", "muted")
            self._set_notice(
                "info", "Модуль не подключён",
                "Для этого представления нужен отдельный источник событий.")
            self.view.append(Gtk.ListBoxRow(child=empty_state(
                "network-wired-symbolic", "Данные модуля недоступны",
                "Модуль требует собственного источника событий.")))
            return
        if not running:
            self._set_status("Неактивен", "warn")
            self._set_notice("warn", "Демон не запущен",
                             "Поток недоступен. Запустите: shav daemon start")
            self.view.append(Gtk.ListBoxRow(child=empty_state(
                "camera-video-symbolic", "Поток не подключён",
                "Демон не передаёт события.")))
            return
        self._set_status("Пауза" if self.paused else "Подключён",
                         "warn" if self.paused else "ok")
        self._set_notice("info", "Демон подключён",
                         "События вашей системы; пауза останавливает опрос.")
        if not events:
            self.view.append(Gtk.ListBoxRow(child=empty_state(
                "camera-video-symbolic", "Новых событий нет",
                "События появятся после проверок.")))
            return
        for e in reversed(events[-60:]):
            ev = Event.from_json(e)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10,
                          margin_top=5, margin_bottom=5,
                          margin_start=12, margin_end=12)
            pill = {"threat": "high", "verdict": "low",
                    "scan": "clean", "quarantine": "medium"}.get(ev.ev, "clean")
            row.append(sev_badge(pill))
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            vb.set_hexpand(True)
            vb.append(path_label(ev.path or ev.sha256[:16] or "событие"))
            vb.append(label("%s · engine=%s" % (ev.ev, ev.engine or "?"),
                            cls="shav-card-sub"))
            row.append(vb)
            self.view.append(Gtk.ListBoxRow(child=row))
