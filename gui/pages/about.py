#!/usr/bin/env python3
# gui/pages/about.py — «О программе» по прототипу (6.3).
from gi.repository import Gtk

from ..widgets import (ShavPage, kv, label, logo_texture, notice, panel, tile)


class AboutPage(ShavPage):
    def __init__(self, backend):
        super().__init__(backend, "О программе",
                         "Сведения о SHAV и интерфейсе.",
                         eyebrow="ПРИЛОЖЕНИЕ")

        lower = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        lower.set_homogeneous(True)

        self.product_panel, body = panel(
            "shav · Центр защиты", "Сигнатурный антивирус для Linux",
            icon="security-high-symbolic")
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        try:
            head.append(Gtk.Image.new_from_paintable(logo_texture(48)))
        except Exception:
            head.append(tile("security-high-symbolic", px=28))
        head.append(label("shav 6.4.0", cls="shav-card-title"))
        body.append(head)

        grid = Gtk.Grid(column_spacing=10, row_spacing=10)
        grid.set_column_homogeneous(True)
        grid.attach(kv("Интерфейс", "GTK4 + libadwaita"), 0, 0, 1, 1)
        grid.attach(kv("Версия исходников", "6.4.0"), 1, 0, 1, 1)
        grid.attach(kv("Движки", "Python / Rust / C++"), 0, 1, 1, 1)
        grid.attach(kv("Лицензия", "MIT"), 1, 1, 1, 1)
        body.append(grid)

        link = Gtk.LinkButton.new_with_label(
            "https://github.com/Brain56-Dev/SHAV", "Репозиторий SHAV")
        link.set_halign(Gtk.Align.START)
        body.append(link)

        self.versions = label("", cls="shav-card-sub", wrap=True,
                              selectable=True)
        body.append(self.versions)
        lower.append(self.product_panel)

        self.about_panel, about_body = panel(
            "О сборке", "", icon="help-about-symbolic")
        about_body.append(notice(
            "info", "Рабочее приложение",
            "Окно подключается к shavd и CLI; демонстрационных цифр здесь "
            "нет. Пустой журнал и недоступный источник показаны разными "
            "состояниями."))
        about_body.append(label("Пути установки", cls="shav-card-title"))
        self.paths = label("", cls="mono", wrap=True, selectable=True)
        about_body.append(self.paths)
        lower.append(self.about_panel)
        self.body.append(lower)

    def refresh(self):
        try:
            ver = self.backend.version()
        except Exception:
            ver = "версия недоступна"
        from ..backend import CONF, DB_FILE
        self.versions.set_text(ver)
        self.paths.set_text("конфиг: %s\nбаза: %s" % (CONF, DB_FILE))
