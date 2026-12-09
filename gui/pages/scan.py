#!/usr/bin/env python3
# gui/pages/scan.py — Скан (6.1).
from gi.repository import Gtk

from ..widgets import label, scrolled


class ScanPage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                         margin_top=18, margin_bottom=18,
                         margin_start=18, margin_end=18)
        self.backend = backend
        self.append(label("Скан", cls="shav-title"))

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.entry = Gtk.Entry(placeholder_text="путь к файлу или каталогу")
        self.entry.set_hexpand(True)
        row.append(self.entry)
        btn = Gtk.Button(label="Обзор…")
        btn.connect("clicked", self._choose)
        row.append(btn)
        self.append(row)

        opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        opts.append(label("движок:"))
        self.engine = Gtk.DropDown.new_from_strings(["py", "rs"])
        opts.append(self.engine)
        self.append(opts)

        self.run_btn = Gtk.Button(label="Сканировать",
                                  css_classes=["suggested-action"])
        self.run_btn.connect("clicked", self._scan)
        self.append(self.run_btn)

        self.out = label("", wrap=True, xalign=0.0)
        sw = scrolled(self.out)
        sw.set_size_request(-1, 260)
        self.append(sw)

    def refresh(self):
        pass

    def _choose(self, _b=None):
        dlg = Gtk.FileDialog()
        dlg.select_folder(callback=self._folder, parent=self.get_root())

    def _folder(self, dlg, res):
        try:
            f = dlg.select_folder_finish(res)
            self.entry.set_text(f.get_path())
        except Exception:
            pass

    def _scan(self, _b=None):
        path = self.entry.get_text().strip()
        if not path:
            self.out.set_text("укажите путь")
            return
        idx = self.engine.get_selected()
        engine = "py" if idx in (0, Gtk.INVALID_LIST_POSITION) else "rs"
        self.run_btn.set_sensitive(False)
        self.run_btn.set_label("Сканирую…")
        self.out.set_text("сканирую %s (%s)…" % (path, engine))

        def done(_rc, report):
            self.run_btn.set_sensitive(True)
            self.run_btn.set_label("Сканировать")
            st = report.get("stats", {}) if isinstance(report, dict) else {}
            findings = report.get("findings", []) if isinstance(report, dict) else []
            lines = ["угроз: %s · проверено: %s" % (
                st.get("threats", "0"), st.get("scanned", "0"))]
            for f in findings:
                lines.append("  [%s] %s — %s" % (
                    f.get("severity"), f.get("path"), f.get("name")))
            self.out.set_text("\n".join(lines) if lines else "чисто")

        self.backend.scan(path, engine, cb=done)