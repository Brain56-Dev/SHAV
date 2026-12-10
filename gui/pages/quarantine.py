#!/usr/bin/env python3
# gui/pages/quarantine.py — Карантин (+ undo-тосты) (6.1).
from gi.repository import Gtk, GObject

from ..widgets import label, scrolled


class QuarantinePage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("Карантин", cls="shav-title"))

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        refresh = Gtk.Button(label="Обновить")
        refresh.connect("clicked", lambda _b: self.refresh())
        row.append(refresh)
        purge = Gtk.Button(label="Очистить",
                           css_classes=["destructive-action"])
        purge.connect("clicked", lambda _b: self._confirm_purge())
        row.append(purge)
        self.append(row)

        self.view = Gtk.ListBox()
        self.view.get_style_context().add_class("boxed-list")
        self.append(scrolled(self.view))

    def _confirm_purge(self):
        rows = self.backend.quarantine_list()
        n = len(rows)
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
            win = self.get_root()
            if hasattr(win, "toast"):
                if rc == 0:
                    win.toast("карантин очищен")
                else:
                    win.toast("ошибка очистки: %s" % (err.strip() or out.strip() or "код %d" % rc))
        self.backend.quarantine_purge(cb=done)

    def refresh(self):
        while True:
            r = self.view.get_row_at_index(0)
            if not r:
                break
            self.view.remove(r)
        rows = self.backend.quarantine_list()
        if not rows:
            self.view.append(Gtk.Label(label="карантин пуст",
                                       margin_top=10, margin_bottom=10))
            return
        for q in rows:
            b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10,
                        margin_top=6, margin_bottom=6,
                        margin_start=10, margin_end=10)
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            vb.set_hexpand(True)
            vb.append(label(q["orig"], wrap=True))
            vb.append(label("%s · %s" % (q["sig"], q["when"]), cls="card-sub"))
            b.append(vb)
            bt = Gtk.Button(label="Вернуть (undo)")
            bt.connect("clicked", lambda _b, qid=q["id"]: self._restore(qid))
            b.append(bt)
            self.view.append(Gtk.ListBoxRow(child=b))

    def _restore(self, qid):
        def done(rc, out, err):
            self.refresh()
            win = self.get_root()
            if not hasattr(win, "toast"):
                return
            if rc == 0:
                win.toast("файл возвращён из карантина")
            else:
                win.toast("не удалось вернуть: %s" % (err.strip() or out.strip() or "код %d" % rc))
        self.backend.quarantine_restore(qid, cb=done)