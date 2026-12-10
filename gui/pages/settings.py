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
        conf = self.backend.conf_list()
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

    def _save(self, _b=None):
        ok = 0
        for k, ent in self._entries.items():
            rc, out, err = self.backend.conf_set(k, ent.get_text())
            if rc == 0:
                ok += 1
        win = self.get_root()
        if hasattr(win, "toast"):
            win.toast("настройки сохранены (%d)" % ok)