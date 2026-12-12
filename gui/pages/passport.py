#!/usr/bin/env python3
# gui/pages/passport.py — «Паспорт файла» по прототипу, подробная версия (6.3).
#
# Панель «Поиск по хешу» + панель «История файла»: сетка .kv с ключевыми
# полями, таблица вердиктов, сводка сигнатур и переходы. Неизвестное
# показывается как «—», недоступный журнал — отдельным состоянием.
import datetime

from gi.repository import Gdk, Gtk

from ..protocol import TRUST_LABEL, FileHistory
from ..widgets import (ShavPage, badge, clear_widget, empty_state, field, kv,
                       label, make_column_view, panel, path_label, quick,
                       Row, search_field)

HASH_KIND = {64: "sha256", 40: "sha1", 32: "md5"}


class PassportPage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "Паспорт файла",
                         "История файла: первое и последнее наблюдение, "
                         "доверие, вердикты и сигнатуры.",
                         eyebrow="НАБЛЮДЕНИЕ")

        # --- поиск по хешу ------------------------------------------------
        self.search_panel, search = panel(
            "Поиск по хешу", "Поддерживаются SHA-256, SHA-1 и MD5.",
            icon="system-search-symbolic")
        search.append(field("Хеш файла", self._entry()))
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.show_btn = Gtk.Button(label="Показать историю",
                                   css_classes=["suggested-action"])
        self.show_btn.connect("clicked", lambda _b: self.refresh())
        actions.append(self.show_btn)
        paste = Gtk.Button(label="Из буфера")
        paste.connect("clicked", self._paste)
        actions.append(paste)
        search.append(actions)
        self.hash_hint = label("", cls="shav-card-sub", wrap=True)
        search.append(self.hash_hint)
        self.body.append(self.search_panel)
        self._update_hash_hint()

        # --- история файла ------------------------------------------------
        self.history_panel, self.history_body = panel(
            "История файла", "", icon="document-open-recent-symbolic")
        head = self.history_panel.get_first_child()
        self.trust_holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        if head is not None:
            self.trust_holder.set_valign(Gtk.Align.START)
            self.trust_holder.append(badge("нет данных", "muted"))
            head.append(self.trust_holder)

        self.detail_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                                   spacing=10)
        self.detail_grid.set_homogeneous(True)
        self._kv = {}

        self.body.append(self.history_panel)
        self._state_widget = None
        self._show_initial()

        self._sha = ""
        self._rows = []
        self._records = {}

    def _entry(self):
        self.entry = Gtk.Entry(placeholder_text="Например, a1b2… (64 hex)")
        self.entry.get_style_context().add_class("mono")
        self.entry.connect("activate", lambda _e: self.refresh())
        self.entry.connect("changed", lambda _e: self._update_hash_hint())
        return self.entry

    # ------------------------------------------------------------ состояния
    def _clear_history(self):
        clear_widget(self.history_body)
        self._kv = {}
        # #133: данные прошлого запроса не должны переживать ошибку или
        # новый поиск — иначе карточка показывает чужую историю
        self._records = {}

    def _show_initial(self):
        self._clear_history()
        self.history_body.append(empty_state(
            "system-search-symbolic", "Шаг 1 — укажите хеш",
            "Можно заполнить поле учебным SHA-256 или вставить хеш из "
            "«Угроз»."))

    def _show_state(self, title, text, kind="info"):
        self._clear_history()
        self.trust_holder_set("нет данных", "muted")
        if kind == "error":
            self.history_body.append(empty_state(
                "dialog-error-symbolic", title, text))
        else:
            self.history_body.append(empty_state(
                "system-search-symbolic", title, text))

    def trust_holder_set(self, text, kind):
        clear_widget(self.trust_holder)
        self.trust_holder.append(badge(text, kind))

    def _update_hash_hint(self):
        sha = (self.entry.get_text() or "").strip() if hasattr(self, "entry") else ""
        if not sha:
            self.hash_hint.set_text(
                "Вставьте хеш: sha256 — 64 hex-символа, sha1 — 40, md5 — 32.")
            return
        kind = HASH_KIND.get(len(sha))
        ok = bool(kind) and all(c in "0123456789abcdef" for c in sha.lower())
        self.hash_hint.set_text(
            ("Распознан %s. История ведётся по sha256." % kind) if ok else
            "Это не hex-хеш: нужно 64 (sha256), 40 (sha1) или 32 (md5) "
            "символа 0-9a-f.")

    # ------------------------------------------------------------ данные
    def _paste(self, _b=None):
        try:
            clip = Gdk.Display.get_default().get_clipboard()
            clip.read_text_async(None, self._paste_done)
        except Exception:
            self._toast("буфер обмена недоступен")

    def _paste_done(self, clip, res):
        try:
            text = clip.read_text_finish(res)
        except Exception:
            text = ""
        if text:
            self.entry.set_text(text.strip())

    @staticmethod
    def _ts(value):
        try:
            ts = float(value)
        except (TypeError, ValueError):
            return "—"
        if ts <= 0:
            return "—"
        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")

    def refresh(self):
        sha = (self.entry.get_text() or "").strip().lower()
        if len(sha) not in HASH_KIND or any(
                c not in "0123456789abcdef" for c in sha):
            self._show_state("Хеш не распознан",
                             "Нужен hex-хеш: sha256 (64), sha1 (40) или "
                             "md5 (32).", "error")
            return
        self._sha = sha
        try:
            data = self.backend.history(sha)
        except Exception:
            data = None
        if not data:
            self._show_state("Журнал недоступен",
                             "История и вердикты требуют работающего shavd.",
                             "error")
            return
        fh = FileHistory.from_json(data)
        raw = data if isinstance(data, dict) else {}
        verdicts = fh.verdicts

        self._clear_history()
        trust_text = TRUST_LABEL.get(fh.trust, fh.trust or "неизвестно")
        trust_kind = {"trusted": "ok", "watched": "warn",
                      "blocked": "risk"}.get(fh.trust, "muted")
        self.trust_holder_set("доверие: %s" % trust_text, trust_kind)

        paths = [v.path for v in verdicts if v.path]
        engines = sorted({v.engine for v in verdicts if v.engine})
        sigs = []
        for v in verdicts:
            sigs.extend([s for s in v.signatures if s])

        first, last = raw.get("first_seen"), raw.get("last_seen")
        try:
            span = float(last) - float(first)
        except (TypeError, ValueError):
            span = 0
        period = ("%d дн." % int(span // 86400)) if span > 2 * 86400 else \
                 ("%d ч." % int(span // 3600) if span > 3600 else
                  ("меньше часа" if span > 0 else "—"))

        grid = Gtk.Grid(column_spacing=10, row_spacing=10)
        grid.set_column_homogeneous(True)
        pairs = [
            ("Хеш", sha),
            ("Тип", HASH_KIND.get(len(sha), "hex")),
            ("Путь", paths[-1] if paths else "—"),
            ("Доверие", trust_text),
            ("Впервые зафиксирован", self._ts(first)),
            ("Последняя проверка", self._ts(last)),
            ("Период наблюдения", period),
            ("Изменений", str(fh.changes) if fh.changes else "—"),
            ("Вердиктов", str(len(verdicts))),
            ("Движки", ", ".join(engines) if engines else "—"),
            ("Путей", str(len(set(paths))) if paths else "—"),
            ("Сигнатур", str(len(set(sigs))) if sigs else "—"),
        ]
        mono_keys = ("Хеш", "Путь")
        for i, (key, value) in enumerate(pairs):
            grid.attach(kv(key, value, monospace=key in mono_keys),
                        i % 3, i // 3, 1, 1)
        self._records = dict(pairs)
        self.history_body.append(grid)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        actions.set_homogeneous(True)
        actions.append(quick("system-search-symbolic", "Разобрать сигнатуру",
                             "движок, оценка и совпадения",
                             on_click=self._open_anatomy))
        actions.append(quick("edit-copy-symbolic", "Скопировать хеш",
                             "полное значение в буфер",
                             on_click=self._copy_hash))
        self.history_body.append(actions)

        if not verdicts:
            self.history_body.append(empty_state(
                "emblem-ok-symbolic", "Вердиктов нет",
                "Для md5/sha1 история может быть пустой — она ведётся по "
                "sha256."))
            return

        self.history_body.append(label("Вердикты", cls="shav-card-title"))
        rows = []
        for v in sorted(verdicts, key=lambda x: x.ts, reverse=True):
            rows.append({"ts": self._ts(v.ts), "engine": v.engine or "—",
                         "score": v.score,
                         "verdict": v.verdict or "unknown",
                         "sigs": ", ".join(v.signatures[:3]) or "—",
                         "path": v.path or "—"})
        table, store = make_column_view(
            [("ts", "Время", 130), ("engine", "Движок", 80),
             ("score", "Оценка", 70), ("verdict", "Вердикт", 110),
             ("sigs", "Сигнатуры", 260), ("path", "Путь", 260)])
        for r in rows:
            store.append(Row(**r))
        self.history_body.append(table)

        if sigs:
            unique = {}
            for s in sigs:
                unique[s] = unique.get(s, 0) + 1
            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_column_spacing(6)
            flow.set_row_spacing(6)
            flow.set_max_children_per_line(6)
            for name, count in sorted(unique.items(),
                                      key=lambda kv: (-kv[1], kv[0])):
                flow.append(badge("%s ×%d" % (name, count) if count > 1
                                  else name, "muted"))
            self.history_body.append(label("Сработавшие сигнатуры",
                                           cls="shav-card-title"))
            self.history_body.append(flow)

    # ------------------------------------------------------------ действия
    def _copy_hash(self):
        if not self._sha:
            self._toast("сначала найдите файл по хешу")
            return
        try:
            Gdk.Display.get_default().get_clipboard().set(self._sha)
            self._toast("хеш скопирован")
        except Exception:
            self._toast("не удалось скопировать хеш")

    def _open_anatomy(self):
        root = self.get_root()
        if root is None or not hasattr(root, "pages") or not self._sha:
            return
        page = root.pages.get("anatomy")
        if page is not None:
            try:
                page.entry.set_text(self._sha)
            except Exception:
                pass
            root.go_page("anatomy")

    def _toast(self, text):
        win = self.get_root()
        if win is not None and hasattr(win, "toast"):
            win.toast(text)
