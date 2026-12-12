#!/usr/bin/env python3
# gui/pages/quarantine.py — «Карантин» по прототипу (6.3).
from gi.repository import Gtk

from ..widgets import (ShavPage, badge, clear_listbox, empty_state, label,
                       make_column_view, panel, path_label, Row)


class QuarantinePage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "Карантин",
                         "Изолированные файлы и операции восстановления.",
                         eyebrow="ЗАЩИТА")
        refresh = Gtk.Button(label="Обновить")
        refresh.connect("clicked", lambda _b: self.refresh())
        self.add_action(refresh)
        self.purge_btn = Gtk.Button(label="Очистить карантин",
                                    css_classes=["destructive-action"])
        self.purge_btn.connect("clicked", lambda _b: self._confirm_purge())
        self.add_action(self.purge_btn)

        self.body.append(notice_info())
        self.err_holder = Gtk.Box()
        self.body.append(self.err_holder)
        self.panel_box, body = panel(
            "Изолированные файлы", "", icon="folder-drag-accept-symbolic")
        self.count_badge = badge("0 файлов", "muted")
        head = self.panel_box.get_first_child()
        if head is not None:
            holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            holder.set_valign(Gtk.Align.START)
            holder.append(self.count_badge)
            head.append(holder)

        self.table, self.store = make_column_view(
            [("path", "Исходный путь", 380), ("sig", "Причина", 240),
             ("when", "Время", 130)])
        self.table.set_vexpand(True)
        body.append(self.table)
        self.empty = empty_state("folder-drag-accept-symbolic",
                                 "Карантин пуст",
                                 "Изолированные файлы здесь не показаны.")
        body.append(self.empty)
        self.body.append(self.panel_box)
        self._rows = []

    # ------------------------------------------------------------- данные
    def refresh(self):
        from ..widgets import clear_widget
        clear_widget(self.err_holder)
        try:
            self._rows = self.backend.quarantine_list() or []
        except Exception:
            self._rows = []
        err = self.backend.error("quarantine")
        if err:
            from ..widgets import notice
            self.err_holder.append(notice(
                "warn", "Карантин недоступен", err))
        n = len(self._rows)
        self._set_badge("недоступен" if err else
                        ("%d файлов" % n if n else "0 файлов"),
                        "warn" if err else ("muted" if n else "ok"))
        self.purge_btn.set_sensitive(bool(n))
        self.table.set_visible(bool(n))
        self.empty.set_visible(not n)
        from ..widgets import clear_liststore
        clear_liststore(self.store)
        for q in self._rows:
            self.store.append(Row(path=q["orig"], sig=q["sig"],
                                  when=q["when"]))

    def _set_badge(self, text, kind):
        box = self.count_badge.get_parent()
        if box is None:
            return
        from ..widgets import clear_widget
        clear_widget(box)
        self.count_badge = badge(text, kind)
        box.append(self.count_badge)

    # ------------------------------------------------------------- действия
    def _confirm_purge(self):
        n = len(self._rows)
        if n == 0:
            self.toast("карантин пуст — очищать нечего")
            return
        dlg = Gtk.AlertDialog(
            message="Очистить карантин?",
            detail="Будут удалены все %d записей. Это действие необратимо." % n,
            buttons=["Отмена", "Очистить"],
            default_button=0, cancel_button=0)
        dlg.choose(self.get_root(), None, self._on_purge_confirm)

    def _on_purge_confirm(self, dlg, result):
        try:
            btn = dlg.choose_finish(result)
        except Exception:
            return
        if btn != 1:
            return

        def done(rc, out, err):
            self.refresh()
            if rc == 0:
                self.toast("карантин очищен")
            else:
                self.toast("ошибка очистки: %s" % (
                    err.strip() or out.strip() or "код %d" % rc))
        self.backend.quarantine_purge(cb=done)

    def toast(self, text):
        win = self.get_root()
        if win is not None and hasattr(win, "toast"):
            win.toast(text)


def notice_info():
    from ..widgets import notice
    return notice("info", "Восстанавливайте только проверенные файлы",
                  "Восстановление возвращает файл в исходный путь; очистка "
                  "карантина необратима.")
