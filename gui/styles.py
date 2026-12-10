#!/usr/bin/env python3
# gui/styles.py — лёгкая доводка CSS поверх libadwaita (6.1).
from gi.repository import Adw, Gdk, Gtk

# Тёмная тема по умолчанию — как требует пункт 5.
DARK = True

CSS = b"""
.shav-title { font-weight: 800; font-size: 24px; letter-spacing: .5px; }
.shav-subtitle { opacity: .7; font-size: 13px; }
.card {
    background: alpha(@theme_fg_color, .04);
    border: 1px solid alpha(@theme_fg_color, .12);
    border-radius: 12px; padding: 12px;
}
.card-title { font-weight: 700; font-size: 13px; opacity: .75; }
.card-value { font-weight: 800; font-size: 28px; }
.card-value.red { color: @error_color; }
.card-value.green { color: @success_color; }
.card-value.warn { color: @warning_color; }
.card-sub { opacity: .55; font-size: 12px; }
.pill {
    border-radius: 999px; padding: 2px 10px; font-size: 11px; font-weight: 700;
}
.pill-critical { background: alpha(@error_color, .2); color: @error_color; }
.pill-high { background: alpha(@error_color, .16); color: @error_color; }
.pill-medium { background: alpha(@warning_color, .22); color: @warning_color; }
.pill-low { background: alpha(@accent_color, .18); color: @accent_color; }
.pill-clean { background: alpha(@success_color, .18); color: @success_color; }
.mono { font-family: monospace; }
.footnote { opacity: .5; font-size: 11px; }
"""

SEV_PILL = {"critical": "pill pill-critical", "high": "pill pill-high",
            "medium": "pill pill-medium", "low": "pill pill-low",
            "clean": "pill pill-clean", "threat": "pill pill-high",
            "unknown": "pill pill-medium"}


def setup():
    sm = Adw.StyleManager.get_default()
    if sm is None:
        return
    if DARK:
        sm.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    else:
        sm.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)

    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    display = Gdk.Display.get_default()
    if display is None:
        return
    Gtk.StyleContext.add_provider_for_display(
        display, provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)