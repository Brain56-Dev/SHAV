#!/usr/bin/env python3
# gui/main.py — точка входа GUI shav 6.1.1 (GTK4 + libadwaita).
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from . import styles
from .window import ShavWindow

APP_ID = "dev.brain56.shav"
APP_NAME = "shav"
APP_VERSION = "6.1.1"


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


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    styles.setup()
    app = ShavApplication()

    if "--smoke" in argv:
        # smoke: реальное главное окно, выход по таймеру.
        # Исключение при активации/построении распространяется и завершает
        # процесс с ненулевым кодом — smoke не «зеленеет» на сломанном GUI.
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

    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())