#!/usr/bin/env python3
# gui/main.py — точка входа GUI shav 6.4.0 (GTK4 + libadwaita).
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from . import styles
from .window import ShavWindow

APP_ID = "dev.brain56.shav"
APP_NAME = "shav"
APP_VERSION = "6.4.0"


class ShavApplication(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.win = None
        self.connect("activate", self._activate)

    def _activate(self, app):
        if self.win is not None:
            self.win.present()
            return
        self.win = ShavWindow(app)
        self.win.present()


def _gui_versions():
    """#63: минимально поддерживаемые и фактические версии библиотек."""
    import gi  # noqa: F401
    out = []
    try:
        out.append("gtk=%d.%d.%d" % (Gtk.get_major_version(),
                                     Gtk.get_minor_version(),
                                     Gtk.get_micro_version()))
    except Exception:
        out.append("gtk=unknown")
    try:
        out.append("adwaita=%s" % Adw.MAJOR_VERSION if hasattr(Adw, "MAJOR_VERSION") else "adwaita=?" )
    except Exception:
        out.append("adwaita=unknown")
    out.append("has_file_dialog=%s" % ("yes" if hasattr(Gtk, "FileDialog") else "no"))
    out.append("min_versions=gtk>=4.10,adw>=1.4 (NavigationSplitView)")
    return " · ".join(out)


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    styles.setup()
    app = ShavApplication()

    if "--versions" in argv:
        print(_gui_versions())
        return 0

    if "--smoke" in argv:
        # smoke: реальное главное окно, выход по таймеру.
        # Исключение при активации/построении распространяется и завершает
        # процесс с ненулевым кодом — smoke не «зеленеет» на сломанном GUI.
        print(_gui_versions())
        def _smoke_activate(a):
            win = ShavWindow(a)
            win.present()
            app.win = win

            def quit_app():
                win.close()
                a.quit()
                return GLib.SOURCE_REMOVE

            GLib.timeout_add(1200, quit_app)
            GLib.timeout_add_seconds(10, quit_app)  # страховка от зависания

        app.connect("activate", _smoke_activate)
        app.run()
        return 0

    if "--smoke-pages" in argv:
        # Приёмка оболочки: все 12 страниц, широкое и узкое окно.
        # Ошибка переключения любой страницы — ненулевой код возврата.
        print(_gui_versions())
        failures = []

        def _pages_activate(a):
            win = ShavWindow(a)
            win.present()
            app.win = win
            names = list(win.pages)
            it = iter(names)

            def finish():
                try:
                    collapsed = win.nav.get_collapsed()
                except Exception:
                    collapsed = None
                print("страниц: %d · переключено: %d · collapsed(760): %s" % (
                    len(names), len(names) - len(list(it)), collapsed))
                win.close()
                a.quit()
                return False

            def step():
                try:
                    name = next(it)
                except StopIteration:
                    win.set_default_size(760, 900)
                    GLib.timeout_add(400, finish)
                    return False
                try:
                    win.go_page(name)
                except Exception as e:
                    failures.append("%s: %s" % (name, e))
                    print("FAIL %s: %s" % (name, e))
                return True

            GLib.timeout_add(120, step)
            GLib.timeout_add_seconds(40, lambda: (a.quit(), False)[-1])

        app.connect("activate", _pages_activate)
        app.run()
        return 1 if failures else 0

    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())