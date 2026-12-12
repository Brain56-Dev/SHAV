#!/usr/bin/env python3
# gui/pages/scan.py — «Сканирование» по прототипу (6.3).
#
# Две панели, как в макете: «Параметры проверки» и «Результат проверки».
# Прогресс — индикатор без фиктивных процентов; отмена появится, когда её
# начнёт поддерживать протокол.
from gi.repository import Gtk

from ..widgets import (ShavPage, badge, clear_widget, empty_state, field,
                       kv, label, notice, panel, path_label, sev_badge)


class ScanPage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "Сканирование",
                         "Проверьте файл или каталог и изучите результат.",
                         eyebrow="ЗАЩИТА")

        # --- параметры проверки -------------------------------------------
        self.form_panel, form = panel(
            "Параметры проверки",
            "Отмена и точный прогресс появятся, когда их начнёт отдавать "
            "протокол задачи.", icon="system-run-symbolic")
        fields = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=13)
        fields.set_homogeneous(True)
        self.entry = Gtk.Entry(placeholder_text="Например, /home/user/Загрузки")
        self.entry.connect("activate", lambda _e: self._scan())
        fields.append(field("Файл или каталог", self.entry))
        self.engine = Gtk.DropDown.new_from_strings(["Python · py",
                                                     "Rust · rs"])
        fields.append(field("Движок", self.engine))
        form.append(fields)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.run_btn = Gtk.Button(label="Сканировать",
                                  css_classes=["suggested-action"])
        self.run_btn.connect("clicked", lambda _b: self._scan())
        actions.append(self.run_btn)
        folder = Gtk.Button(label="Каталог…")
        folder.connect("clicked", self._choose_folder)
        actions.append(folder)
        fileb = Gtk.Button(label="Файл…")
        fileb.connect("clicked", self._choose_file)
        actions.append(fileb)
        self.spinner = Gtk.Spinner()
        actions.append(self.spinner)
        form.append(actions)
        self.body.append(self.form_panel)

        # --- результат -----------------------------------------------------
        self.result_panel, self.result_body = panel(
            "Результат проверки", "", icon="emblem-ok-symbolic")
        self.result_body.append(empty_state(
            "scan", "Проверка ещё не запущена",
            "Укажите путь и запустите сканирование."))
        self.body.append(self.result_panel)

    # ------------------------------------------------------------ выбор пути
    def _choose_folder(self, _b=None):
        if hasattr(Gtk, "FileDialog"):
            dlg = Gtk.FileDialog()
            dlg.select_folder(callback=self._folder, parent=self.get_root())
        else:
            self._legacy(Gtk.FileChooserAction.SELECT_FOLDER)

    def _choose_file(self, _b=None):
        if hasattr(Gtk, "FileDialog"):
            dlg = Gtk.FileDialog()
            dlg.open(callback=self._file, parent=self.get_root())
        else:
            self._legacy(Gtk.FileChooserAction.OPEN)

    def _legacy(self, action):
        dlg = Gtk.FileChooserNative(
            title="Выбрать", action=action,
            accept_label="Выбрать", cancel_label="Отмена",
            parent=self.get_root())
        dlg.connect("response", self._legacy_resp)
        dlg.show()

    def _legacy_resp(self, dlg, resp):
        if resp == Gtk.ResponseType.ACCEPT:
            self.entry.set_text(dlg.get_file().get_path())
        dlg.destroy()

    def _folder(self, dlg, res):
        try:
            self.entry.set_text(dlg.select_folder_finish(res).get_path())
        except Exception:
            pass

    def _file(self, dlg, res):
        try:
            self.entry.set_text(dlg.open_finish(res).get_path())
        except Exception:
            pass

    # ------------------------------------------------------------ проверка
    def _scan(self, _b=None):
        path = (self.entry.get_text() or "").strip()
        clear_widget(self.result_body)
        if not path:
            self.result_body.append(notice(
                "warn", "Путь не указан", "Выберите файл или каталог."))
            return
        idx = self.engine.get_selected()
        engine = "py" if idx in (0, Gtk.INVALID_LIST_POSITION) else "rs"
        self.run_btn.set_sensitive(False)
        self.run_btn.set_label("Сканирую…")
        self.spinner.start()
        self.result_body.append(notice(
            "info", "Проверяем %s" % path, "движок %s" % engine))

        def done(rc, report):
            self.run_btn.set_sensitive(True)
            self.run_btn.set_label("Сканировать")
            self.spinner.stop()
            clear_widget(self.result_body)
            if not isinstance(report, dict):
                self.result_body.append(notice(
                    "risk", "Движок не вернул результат",
                    "Проверьте путь и журнал демона."))
                return
            scanned = int(report.get("scanned") or 0)
            threats = int(report.get("threats") or 0)
            errors = int(report.get("errors") or 0)
            secs = report.get("seconds") or 0
            errmsg = report.get("errmsg") or ""

            if errors and scanned == 0:
                head = notice("risk", "Файлы не проверены",
                              "Это не «чисто»: путь не существует или не "
                              "читается.")
            elif rc == 4 or errors:
                head = notice("warn", "Проверено частично",
                              "Часть путей пропущена; смотрите счётчики.")
            elif threats:
                head = notice("warn", "Найдены совпадения: %d" % threats,
                              "Совпадение — не приговор: откройте детали.")
            else:
                head = notice("info", "Чисто",
                              "Совпадений по базе нет.")
            self.result_body.append(head)

            grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            grid.set_homogeneous(True)
            grid.append(kv("Проверено", str(scanned)))
            grid.append(kv("Совпадений", str(threats)))
            grid.append(kv("Ошибок", str(errors)))
            grid.append(kv("Время", "%.2f с" % float(secs) if secs else "—"))
            grid.append(kv("Движок", str(report.get("engine") or "—")))
            self.result_body.append(grid)

            if errmsg:
                self.result_body.append(notice("warn", "Ошибка", errmsg))

            findings = report.get("findings") or []
            files = {}
            for f in findings:
                files.setdefault(f.get("path") or "?", []).append(f)
            if not files:
                return
            self.result_body.append(label("Файлы с находками",
                                          cls="shav-card-title"))
            for fpath, fs in sorted(files.items()):
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                              spacing=10)
                row.append(path_label(fpath))
                row.append(badge("%d" % len(fs), "warn"))
                self.result_body.append(row)
                for f in fs:
                    line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                                   spacing=8, margin_start=12)
                    line.append(sev_badge(f.get("severity") or "unknown"))
                    line.append(label(f.get("name") or "правило"))
                    line.append(label("%s · %s" % (
                        f.get("type") or "—", f.get("detail") or "—"),
                        cls="shav-card-sub", wrap=True))
                    self.result_body.append(line)

        self.backend.scan(path, engine, cb=done)
