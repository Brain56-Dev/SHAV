#!/usr/bin/env python3
# gui/pages/passport.py — Паспорт файла: история по sha256 (6.1).
from gi.repository import Gtk

from ..protocol import FileHistory, TRUST_LABEL
from ..widgets import label, scrolled, sev_badge


class PassportPage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("Паспорт файла", cls="shav-title"))
        self.append(label("введи sha256 — увидишь всю историю файла",
                          cls="shav-subtitle"))

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.entry = Gtk.Entry(placeholder_text="sha256 (64 hex)")
        self.entry.set_hexpand(True)
        row.append(self.entry)
        btn = Gtk.Button(label="Показать", css_classes=["suggested-action"])
        btn.connect("clicked", lambda _b: self.refresh())
        row.append(btn)
        self.append(row)

        self.info = label("", wrap=True, xalign=0.0)
        self.append(self.info)
        self.view = Gtk.ListBox()
        self.view.get_style_context().add_class("boxed-list")
        self.append(scrolled(self.view))

    def refresh(self):
        sha = self.entry.get_text().strip()
        if len(sha) not in (32, 40, 64):
            self.info.set_text("ожидается sha256 (64 hex), md5 (32) или sha1 (40)")
            return
        data = self.backend.history(sha)
        if not data:
            self.info.set_text("похоже, демон не запущен — history требует shavd")
            self.view.remove_all()
            return
        fh = FileHistory.from_json(data)
        trust = TRUST_LABEL.get(fh.trust, fh.trust)
        self.info.set_text(
            "sha256: %s\nвпервые: %s\nпоследний раз: %s\nизменений: %s\nдоверие: %s" % (
                sha, fh.first_seen, fh.last_seen, fh.changes, trust))
        self.view.remove_all()
        if not fh.verdicts:
            self.view.append(Gtk.Label(label="вердиктов пока нет",
                                       margin_top=10, margin_bottom=10))
        for v in fh.verdicts:
            b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10,
                        margin_top=4, margin_bottom=4,
                        margin_start=10, margin_end=10)
            b.append(sev_badge(v.verdict if v.verdict in (
                "critical", "high", "medium", "low", "clean") else "clean"))
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            vb.set_hexpand(True)
            vb.append(label("%s · %s" % (v.path, v.engine), wrap=True))
            vb.append(label("score=%s · sigs=%s" % (
                v.score, ", ".join(v.signatures[:4])), cls="card-sub"))
            b.append(vb)
            self.view.append(Gtk.ListBoxRow(child=b))