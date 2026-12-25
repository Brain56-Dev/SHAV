#!/usr/bin/env python3
# gui/main.py — точка входа GUI shav 6.4.2 (GTK4 + libadwaita).
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from . import styles
from .window import ShavWindow

APP_ID = "dev.brain56.shav"
APP_NAME = "shav"
APP_VERSION = "6.4.2"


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
        # Приёмка оболочки: все 12 страниц, широкое и узкое окно, а также
        # реальная раскладка (#130): ToolbarView должен занимать окно, а не
        # полосу сверху. Ошибки страниц и раскладки дают ненулевой код.
        print(_gui_versions())
        failures = []

        def _pages_activate(a):
            win = ShavWindow(a)
            win.set_default_size(1440, 900)
            win.present()
            app.win = win
            names = list(win.pages)
            state = {"i": 0, "switched": 0}

            def finish():
                try:
                    collapsed = win.nav.get_collapsed()
                except Exception:
                    collapsed = None
                print("страниц: %d · переключено: %d · collapsed(760): %s" % (
                    len(names), state["switched"], collapsed))
                if collapsed is not True:
                    failures.append("узкое окно не свернуло меню")
                win.close()
                a.quit()
                return False

            def check_layout():
                win_h = win.get_height()
                tool_h = win.toolbar.get_height()
                stack_h = win.stack.get_height()
                print("раскладка: окно=%dpx · ToolbarView=%dpx · контент=%dpx"
                      % (win_h, tool_h, stack_h))
                if win_h > 0 and tool_h < int(win_h * 0.8):
                    failures.append(
                        "интерфейс сжат: ToolbarView %dpx из %dpx"
                        % (tool_h, win_h))
                if stack_h < 400:
                    failures.append("контент сжат: %dpx" % stack_h)
                title = ""
                try:
                    title = win.pages["dashboard"].hero_title.get_text()
                except Exception:
                    pass
                if not title or title == "Нет данных":
                    failures.append("стартовая страница не обновилась")
                GLib.timeout_add(120, step)
                return False

            def step():
                if state["i"] >= len(names):
                    win.set_default_size(760, 900)
                    GLib.timeout_add(400, finish)
                    return False
                name = names[state["i"]]
                state["i"] += 1
                try:
                    win.go_page(name)
                    state["switched"] += 1
                except Exception as e:
                    failures.append("%s: %s" % (name, e))
                    print("FAIL %s: %s" % (name, e))
                return True

            GLib.timeout_add(500, check_layout)
            GLib.timeout_add_seconds(40, lambda: (a.quit(), False)[-1])

        app.connect("activate", _pages_activate)
        app.run()
        for f in failures:
            print("FAIL:", f)
        return 1 if failures else 0

    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())