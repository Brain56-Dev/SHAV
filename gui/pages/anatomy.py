#!/usr/bin/env python3
# gui/pages/anatomy.py — Анатомия находки: детали вердикта (6.1).
from gi.repository import Gtk

from ..protocol import FileHistory
from ..widgets import label, scrolled, sev_badge


class AnatomyPage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("Анатомия находки", cls="shav-title"))
        self.append(label("какие сигнатуры сработали и с каким весом",
                          cls="shav-subtitle"))

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.entry = Gtk.Entry(placeholder_text="sha256 находки")
        self.entry.set_hexpand(True)
        row.append(self.entry)
        btn = Gtk.Button(label="Разобрать", css_classes=["suggested-action"])
        btn.connect("clicked", lambda _b: self.refresh())
        row.append(btn)
        self.append(row)

        self.hint = label("", wrap=True, xalign=0.0)
        self.append(self.hint)
        self.view = Gtk.ListBox()
        self.view.get_style_context().add_class("boxed-list")
        self.append(scrolled(self.view))

    def refresh(self):
        sha = self.entry.get_text().strip()
        if len(sha) != 64:
            self.hint.set_text("нужен sha256 (64 hex)")
            return
        data = self.backend.history(sha)
        if not data:
            self.hint.set_text("демон не запущен — history требует shavd")
            return
        fh = FileHistory.from_json(data)
        self.view.remove_all()
        if not fh.verdicts:
            self.view.append(Gtk.Label(label="вердиктов нет",
                                       margin_top=10, margin_bottom=10))
            return
        self.hint.set_text("доверие: %s · изменений: %s" % (fh.trust, fh.changes))
        for v in fh.verdicts:
            b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10,
                        margin_top=6, margin_bottom=6,
                        margin_start=10, margin_end=10)
            b.append(sev_badge(v.verdict if v.verdict in (
                "critical", "high", "medium", "low", "clean") else "clean"))
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            vb.set_hexpand(True)
            vb.append(label("%s — %s" % (v.engine, v.verdict)))
            vb.append(label("путь: %s" % v.path, cls="card-sub"))
            vb.append(label("score: %s · сигнатуры: %s" % (
                v.score, ", ".join(v.signatures) or "—"), cls="card-sub"))
            b.append(vb)
            self.view.append(Gtk.ListBoxRow(child=b))