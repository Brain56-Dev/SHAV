#!/usr/bin/env python3
# gui/pages/settings.py — «Настройки» по прототипу (6.3).
#
# Панели по группам, строки .settingsrow, черновик → сравнение → запись.
from gi.repository import Gtk

from ..widgets import (ShavPage, clear_widget, label, notice, panel,
                       settings_row)

GROUPS = (
    ("Сканирование", "Настройки движка и предельных размеров.",
     ("engine_default", "scan_max_file_mb", "regex_max_kb"), "scan"),
    ("Реакция на находку", "",
     ("on_detect_action", "on_detect_hook", "quarantine_dir"),
     "security-high-symbolic"),
)


class SettingsPage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "Настройки",
                         "Локальная конфигурация. Перед сохранением покажем "
                         "изменения.", eyebrow="ПРИЛОЖЕНИЕ")

        self.panels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=19)
        self.body.append(self.panels)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        save = Gtk.Button(label="Проверить и сохранить",
                          css_classes=["suggested-action"])
        save.connect("clicked", self._save)
        footer.append(save)
        reset = Gtk.Button(label="Сбросить черновик")
        reset.connect("clicked", lambda _b: self.refresh())
        footer.append(reset)
        self.body.append(footer)

        self._entries = {}
        self._current = {}

    def refresh(self):
        clear_widget(self.panels)
        self._entries = {}
        try:
            self._current = self.backend.conf_list() or {}
        except Exception:
            self._current = {}
        if not self._current:
            err = self.backend.error("conf")
            self.panels.append(notice(
                "risk", "Конфигурация не читается",
                err or "Проверьте права на conf/shav.conf."))
            return

        used = set()
        for title, subtitle, keys, icon in GROUPS:
            present = [k for k in keys if k in self._current]
            if not present:
                continue
            used.update(present)
            box, body = panel(title, subtitle, icon=icon)
            for key in present:
                body.append(self._row(key, self._current[key]))
            self.panels.append(box)

        rest = sorted(k for k in self._current if k not in used)
        if rest:
            box, body = panel("Дополнительно",
                              "остальные ключи конфигурации",
                              icon="emblem-system-symbolic")
            for key in rest:
                body.append(self._row(key, self._current[key]))
            self.panels.append(box)

    def _row(self, key, value):
        ent = Gtk.Entry(text=str(value))
        ent.set_width_chars(24)
        self._entries[key] = ent
        return settings_row(key, "", ent)

    def _diff(self):
        diff = []
        for k, ent in self._entries.items():
            new = ent.get_text()
            old = self._current.get(k, "")
            if str(new) != str(old):
                diff.append((k, old, new))
        return diff

    def _save(self, _b=None):
        diff = self._diff()
        if not diff:
            self._toast("изменений нет")
            return
        lines = "\n".join("  %s: «%s» → «%s»" % (k, o, n) for k, o, n in diff)
        dlg = Gtk.AlertDialog(
            message="Сохранить настройки?",
            detail="Будут изменены %d ключей:\n%s" % (len(diff), lines),
            buttons=["Отмена", "Сохранить"],
            default_button=0, cancel_button=0)
        dlg.choose(self.get_root(), None, self._on_save_confirm)

    def _on_save_confirm(self, dlg, result):
        try:
            btn = dlg.choose_finish(result)
        except Exception:
            return
        if btn != 1:
            return
        diff = self._diff()
        ok, failed = 0, []
        for k, _o, n in diff:
            try:
                rc, out, err = self.backend.conf_set(k, n)
            except Exception:
                rc, out, err = 2, "", "ошибка вызова"
            if rc == 0:
                ok += 1
            else:
                failed.append(k)
        self._current = self.backend.conf_list() or {}
        if failed:
            self._toast("сохранено %d, ошибок %d: %s" % (
                ok, len(failed), ", ".join(failed[:3])))
        else:
            self._toast("настройки сохранены (%d)" % ok)
        # #136: после записи показываем актуальные значения, иначе в полях
        # остаётся черновик и следующий diff считается от старых данных
        self.refresh()

    def _toast(self, text):
        win = self.get_root()
        if win is not None and hasattr(win, "toast"):
            win.toast(text)
