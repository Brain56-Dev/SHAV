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
        if hasattr(Gtk, "FileDialog"):
            dlg = Gtk.FileDialog()
            dlg.select_folder(callback=self._folder, parent=self.get_root())
        else:
            self._legacy_folder()

    def _legacy_folder(self):
        """GTK < 4.10: нет FileDialog — используем Gtk.FileChooserNative."""
        dlg = Gtk.FileChooserNative(
            title="Выбрать папку",
            action=Gtk.FileChooserAction.SELECT_FOLDER,
            accept_label="Выбрать", cancel_label="Отмена",
            parent=self.get_root())
        dlg.connect("response", self._legacy_folder_resp)
        dlg.show()

    def _legacy_folder_resp(self, dlg, resp):
        if resp == Gtk.ResponseType.ACCEPT:
            self.entry.set_text(dlg.get_file().get_path())
        dlg.destroy()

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

        def done(rc, report):
            self.run_btn.set_sensitive(True)
            self.run_btn.set_label("Сканировать")
            if not isinstance(report, dict):
                self.out.set_text("скан завершился ошибкой")
                return
            scanned = "%s" % report.get("scanned", "?")
            threats = "%s" % report.get("threats", "0")
            if report.get("scanned") == 0 and report.get("errors", 0) > 0:
                scanned = "0 (файлы не проверены)"
            findings = report.get("findings") or []
            # #53: «файлы с находками» и «совпадения» раздельно; группируем по пути
            files = {}
            for f in findings:
                files.setdefault(f.get("path") or "?", []).append(f)
            lines = ["угроз (совпадений): %s · файлов: %s · проверено: %s%s" % (
                threats, len(files), scanned,
                " · движок: %s" % report.get("engine", "?")
                if report.get("engine") else "")]
            if report.get("errmsg"):
                lines.append("ошибка: %s" % report["errmsg"])
            for fpath, fs in sorted(files.items()):
                lines.append("  ▸ %s (%d):" % (fpath, len(fs)))
                for f in fs:
                    lines.append("      [%s] %s" % (
                        f.get("severity"), f.get("name")))
            self.out.set_text("\n".join(lines) if lines else "чисто")

        self.backend.scan(path, engine, cb=done)