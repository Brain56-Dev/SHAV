#!/usr/bin/env python3
# gui/pages/dashboard.py — «Сводка» по прототипу (6.3).
#
# Композиция из макета: заголовок → статусный герой → показатели →
# инструменты → две панели (.twocol): живой монитор и состояние компонентов.
from gi.repository import Gtk

from ..protocol import Stats
from ..widgets import (ShavPage, badge, label, metric, notice, panel, quick,
                       section)


class DashboardPage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "Сводка",
                         "работает ли защита, что известно о событиях и что "
                         "можно сделать сейчас",
                         eyebrow="ПАНЕЛЬ МОНИТОРИНГА")

        start = Gtk.Button(label="Запустить скан",
                           css_classes=["suggested-action"])
        start.connect("clicked", lambda _b: self._go("scan"))
        self.add_action(start)

        # --- герой ---------------------------------------------------------
        self.hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.hero.get_style_context().add_class("shav-hero")
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        text.set_hexpand(True)
        up = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dot = Gtk.Label(label="●")
        dot.get_style_context().add_class("shav-hero-up")
        up.append(dot)
        self.hero_up = label("По данным журнала", cls="shav-hero-up")
        up.append(self.hero_up)
        text.append(up)
        self.hero_title = label("Активных угроз не зарегистрировано",
                                cls="shav-hero-title", wrap=True)
        text.append(self.hero_title)
        self.hero_note = label("", cls="shav-hero-note", wrap=True)
        text.append(self.hero_note)
        self.hero_badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        text.append(self.hero_badge)
        self.hero.append(text)

        art = Gtk.Box()
        art.get_style_context().add_class("shav-hero-shield")
        art.set_valign(Gtk.Align.CENTER)
        art.append(Gtk.Image(icon_name="security-high-symbolic", pixel_size=96))
        self.hero.append(art)
        self.body.append(self.hero)

        # --- показатели ----------------------------------------------------
        self.body.append(section("Показатели защиты"))
        kpis = Gtk.FlowBox()
        kpis.set_selection_mode(Gtk.SelectionMode.NONE)
        kpis.set_column_spacing(12)
        kpis.set_row_spacing(12)
        kpis.set_max_children_per_line(3)
        kpis.set_min_children_per_line(1)
        kpis.set_homogeneous(True)
        self.cards = {}
        for key, icon, title in (
                ("files", "folder-symbolic", "Файлов в истории"),
                ("verdicts", "emblem-ok-symbolic", "Вердиктов"),
                ("threats", "security-medium-symbolic", "Угроз"),
                ("daemon", "preferences-system-time-symbolic", "Демон"),
                ("events", "utilities-system-monitor-symbolic", "Событий"),
                ("trusted", "emblem-default-symbolic", "Доверенных")):
            box, value, _cap = metric(icon, title, "—")
            self.cards[key] = value
            kpis.append(box)
        self.body.append(kpis)

        # --- инструменты ---------------------------------------------------
        self.body.append(section("Инструменты"))
        tools = Gtk.FlowBox()
        tools.set_selection_mode(Gtk.SelectionMode.NONE)
        tools.set_column_spacing(12)
        tools.set_row_spacing(12)
        tools.set_max_children_per_line(3)
        tools.set_min_children_per_line(1)
        tools.set_homogeneous(True)
        tools.append(quick("scan", "Сканирование",
                           "проверить файл или каталог",
                           on_click=lambda: self._go("scan")))
        tools.append(quick("security-medium-symbolic", "Угрозы",
                           "находки из журнала",
                           on_click=lambda: self._go("threats")))
        tools.append(quick("database-symbolic", "База сигнатур",
                           "поиск по локальной базе",
                           on_click=lambda: self._go("database")))
        self.body.append(tools)

        # --- две панели ----------------------------------------------------
        lower = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        lower.set_homogeneous(True)

        self.components_panel, self.components_body = panel(
            "Состояние компонентов", "источники данных и их доступность",
            icon="view-list-symbolic")
        self._component_rows = {}
        for key, title, sub in (
                ("daemon", "Демон shavd", "связь и журнал событий"),
                ("journal", "Журнал", "история проверок"),
                ("live", "Живой монитор", "отдельный модуль наблюдения")):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            vb.set_hexpand(True)
            vb.append(label(title))
            s = label(sub, cls="shav-card-sub", wrap=True)
            vb.append(s)
            row.append(vb)
            holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            row.append(holder)
            self.components_body.append(row)
            self._component_rows[key] = (s, holder)

        self.live_panel, self.live_body = panel(
            "Живой монитор", "модули, которым нужен свой источник событий",
            badge("Не подключён", "warn"), icon="camera-video-symbolic")
        for title, sub in (("Активность приложений", "события приложений"),
                           ("Мониторинг шифрования", "операции с файлами"),
                           ("Мониторинг сети", "сетевые соединения")):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            vb.set_hexpand(True)
            vb.append(label(title))
            vb.append(label(sub, cls="shav-card-sub"))
            row.append(vb)
            row.append(badge("скоро", "muted"))
            self.live_body.append(row)

        lower.append(self.components_panel)
        lower.append(self.live_panel)
        self.body.append(lower)

    # ------------------------------------------------------------------
    def _go(self, route):
        root = self.get_root()
        if root is not None and hasattr(root, "go_page"):
            root.go_page(route)

    def _set_badge(self, box, text, kind):
        child = box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            box.remove(child)
            child = nxt
        box.append(badge(text, kind))

    def _set_row(self, key, text, kind, text_badge):
        sub, holder = self._component_rows[key]
        sub.set_text(text)
        self._set_badge(holder, text_badge, kind)

    def refresh(self):
        try:
            running = bool(self.backend.daemon_running())
        except Exception:
            running = False
        try:
            resp = self.backend.stats() or {}
        except Exception:
            resp = {}
        if not isinstance(resp, dict):
            resp = {}
        # #142: отсутствие ответа — не то же самое, что достоверный ноль
        stats_ok = resp.get("ok") is True
        st = Stats.from_json(resp.get("stats") if stats_ok else None)

        if not stats_ok:
            self.hero_up.set_text("Источник статистики недоступен")
            self.hero_title.set_text("Данные о защите\nне получены")
            reason = str(resp.get("error") or "нет связи с демоном")
            self.hero_note.set_text(
                "Не удалось прочитать показатели: %s. Значения не показаны, "
                "чтобы не выдать отсутствие данных за отсутствие угроз." % reason)
            self._set_badge(self.hero_badge, "Нет данных", "warn")
        elif not running:
            self.hero_up.set_text("Демон не запущен")
            self.hero_title.set_text("Данные локального запуска")
            self.hero_note.set_text(
                "Журнал и живая защита недоступны. Показатели получены "
                "локальным запуском, история не читается.")
            self._set_badge(self.hero_badge,
                            "Защита в реальном времени неактивна", "warn")
        elif st.threats > 0:
            self.hero_up.set_text("По данным журнала")
            self.hero_title.set_text("Угроз в журнале: %d" % st.threats)
            self.hero_note.set_text(
                "Откройте «Угрозы»: там пути, типы и время находок.")
            self._set_badge(self.hero_badge, "Требуется внимание", "risk")
        else:
            self.hero_up.set_text("По данным демона")
            self.hero_title.set_text("Активных угроз\nне зарегистрировано")
            self.hero_note.set_text(
                "Проверено файлов: %d · событий: %d" % (st.files, st.events))
            self._set_badge(self.hero_badge, "Новых событий нет", "ok")

        if stats_ok:
            self.cards["files"].set_text(str(st.files))
            self.cards["verdicts"].set_text(str(st.verdicts))
            self.cards["threats"].set_text(str(st.threats))
            self.cards["events"].set_text(str(st.events))
            self.cards["daemon"].set_text(
                ("%d мин" % (st.uptime_s // 60)) if st.uptime_s else
                ("работает" if running else "—"))
        else:
            for key in ("files", "verdicts", "threats", "events"):
                self.cards[key].set_text("—")
            self.cards["daemon"].set_text("работает" if running else "—")
        self.cards["trusted"].set_text("—")
        for val in self.cards.values():
            val.get_style_context().remove_class("shav-alert")
        if stats_ok and st.threats:
            self.cards["threats"].get_style_context().add_class("shav-alert")

        if running and stats_ok:
            self._set_row("daemon", "работает, история читается",
                          "ok", "работает")
            self._set_row("journal",
                          "%d событий · %d вердиктов" % (st.events, st.verdicts),
                          "ok", "журнал")
        elif running:
            self._set_row("daemon", "работает, статистика недоступна",
                          "warn", "нет данных")
            self._set_row("journal", "источник статистики недоступен",
                          "warn", "недоступен")
        else:
            self._set_row("daemon", "не запущен: история недоступна",
                          "warn", "недоступен")
            self._set_row("journal",
                          "локальный запуск: история не читается" if stats_ok
                          else "недоступен без демона",
                          "warn", "недоступен")
        self._set_row("live", "выключен в этой сборке", "muted", "неактивен")
