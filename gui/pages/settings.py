#!/usr/bin/env python3
# gui/pages/settings.py — Настройки (6.1). Adw.ActionRow свичи.
from gi.repository import Adw, Gtk

from ..widgets import label, scrolled, clear_listbox


class SettingsPage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("Настройки", cls="shav-title"))
        self.append(label("ключи конфигурации shav", cls="shav-subtitle"))

        self.list = Gtk.ListBox()
        self.list.get_style_context().add_class("boxed-list")
        self.append(scrolled(self.list))

        save = Gtk.Button(label="Сохранить", css_classes=["suggested-action"])
        save.connect("clicked", self._save)
        self.append(save)
        self._entries = {}

    def refresh(self):
        clear_listbox(self.list)
        self._current = self.backend.conf_list()
        conf = self._current
        if not conf:
            self.list.append(Gtk.Label(label="конфигурация пуста",
                                       margin_top=10, margin_bottom=10))
            return
        for k, v in conf.items():
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12,
                          margin_top=8, margin_bottom=8,
                          margin_start=12, margin_end=12)
            lab = label(k, xalign=0.0)
            lab.set_hexpand(True)
            box.append(lab)
            ent = Gtk.Entry(text=str(v))
            box.append(ent)
            self._entries[k] = ent
            row.set_child(box)
            self.list.append(row)

    def _diff(self):
        """#56: черновик изменений: список ключей, которые изменятся."""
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
            win = self.get_root()
            if hasattr(win, "toast"):
                win.toast("изменений нет")
            return
        # показываем diff и просим подтверждения — применяется только после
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
        ok = 0
        for k, _o, n in diff:
            rc, out, err = self.backend.conf_set(k, n)
            if rc == 0:
                ok += 1
        self._current = self.backend.conf_list()
        win = self.get_root()
        if hasattr(win, "toast"):
            win.toast("настройки сохранены (%d)" % ok)