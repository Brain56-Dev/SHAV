#!/usr/bin/env python3
# gui/styles.py — дизайн-система «Центр защиты» по прототипу (6.3).
#
# Источник: prototype/index.html (CSS-переменные :root и классы .panel, .btn,
# .badge, .hero, .metric, .quick, .table, .notice, .empty, .kv, .timeline,
# .settingsrow). Стили ограничены областью .shav-shell, чтобы не задевать
# системные диалоги libadwaita и legacy-интерфейс.
from gi.repository import Adw, Gdk, Gtk

DARK = True

# Токены прототипа.
TOKENS = {
    "bg": "#0a0e11",
    "surface": "#11191d",
    "side": "#10181c",
    "bar": "#162025",
    "card": "#141d22",
    "raised": "#18242a",
    "outline": "#2b3c44",
    "subtle": "#23323a",
    "text": "#edf4f5",
    "mute": "#a8b8c0",
    "dim": "#8ba1ac",
    "teal": "#62efd0",
    "teal_bg": "#173631",
    "amber": "#f6cc88",
    "red": "#f0a2a7",
    "lav": "#b7a9e3",
}

CSS_TEXT = """
/* ============ оболочка ============ */
.shav-shell {
    background-color: #11191d;
    color: #edf4f5;
    font-size: 14px;
}
.shav-shell headerbar,
.shav-shell .shav-header {
    background-color: #162025;
    color: #edf4f5;
    border-bottom: 1px solid #2b3c44;
    box-shadow: none;
}
.shav-shell .shav-brand-title { font-weight: 760; font-size: 21px; }
.shav-shell .shav-brand-sub {
    color: #a8b8c0; font-size: 12px;
    border-left: 1px solid #384950; padding-left: 12px; margin-left: 2px;
}
.shav-shell .shav-nav {
    background-color: #10181c;
    border-right: 1px solid #23323a;
}
.shav-shell .shav-nav list { background: transparent; }
.shav-shell .shav-nav row {
    border: 1px solid transparent;
    border-radius: 8px;
    margin: 1px 10px;
    padding: 1px;
    min-height: 38px;
    color: #b6c4ca;
}
.shav-shell .shav-nav row:hover { background-color: #1b292e; color: #edf4f5; }
.shav-shell .shav-nav row:selected {
    background-color: #17322f;
    border-color: #264941;
    color: #dcfff7;
    box-shadow: inset 3px 0 0 0 #62efd0;
}
.shav-shell .shav-nav-group {
    color: #8ba1ac;
    font-size: 10px;
    font-weight: 750;
    letter-spacing: .14em;
    text-transform: uppercase;
    margin: 16px 16px 6px;
}
.shav-shell .shav-daemon-card {
    background-color: #141d22;
    border: 1px solid #2b3c44;
    border-radius: 13px;
    padding: 9px 10px;
}

/* ============ заголовок страницы ============ */
.shav-shell .shav-page { padding: 4px; }
.shav-shell .shav-eyebrow {
    color: #8ba1ac;
    font-size: 10px;
    font-weight: 750;
    letter-spacing: .14em;
    text-transform: uppercase;
}
.shav-shell .shav-title {
    font-weight: 750;
    font-size: 34px;
    letter-spacing: -.043em;
}
.shav-shell .shav-subtitle { color: #a8b8c0; font-size: 14px; margin-top: 4px; }
.shav-shell .shav-section { font-weight: 750; font-size: 19px; letter-spacing: -.02em; }
.shav-shell .shav-section-sub { color: #a8b8c0; font-size: 12px; }

/* ============ кнопки ============ */
.shav-shell button {
    background-color: #1a282e;
    border: 1px solid #354952;
    border-radius: 8px;
    color: #edf4f5;
    font-weight: 640;
    font-size: 12px;
    min-height: 30px;
    padding: 4px 10px;
    box-shadow: none;
}
.shav-shell button:hover { background-color: #23363d; border-color: #4c6570; }
.shav-shell button.flat { background-color: transparent; border-color: transparent; }
.shav-shell button.flat:hover { background-color: #1b292e; }
.shav-shell button.suggested-action {
    background-color: #62efd0;
    border-color: #62efd0;
    color: #08241d;
}
.shav-shell button.suggested-action:hover {
    background-color: #a0fce6;
    border-color: #a0fce6;
}
.shav-shell button.destructive-action {
    background-color: #34252b;
    border-color: #654047;
    color: #f0a2a7;
}
.shav-shell button.destructive-action:hover { background-color: #472e35; }

/* ============ карточки и панели ============ */
.shav-shell .shav-card,
.shav-shell .card {
    background-color: #141d22;
    border: 1px solid #2b3c44;
    border-radius: 13px;
    padding: 16px;
}
.shav-shell .shav-panel-head { margin-bottom: 14px; }
.shav-shell .shav-panel-title { font-weight: 750; font-size: 19px; letter-spacing: -.02em; }
.shav-shell .shav-panel-sub { color: #a8b8c0; font-size: 12px; }
.shav-shell .shav-card-title { color: #a8b8c0; font-size: 12px; font-weight: 620; }
.shav-shell .shav-card-value { font-weight: 750; font-size: 22px; }
.shav-shell .shav-card-sub { color: #a8b8c0; font-size: 12px; }
.shav-shell .shav-card-value.shav-alert { color: #f0a2a7; }

/* ============ герой «Сводки» ============ */
.shav-shell .shav-hero {
    background-image: linear-gradient(112deg, #152429 4%, #14282b 60%, #173831 100%);
    border: 1px solid #2f514a;
    border-radius: 15px;
    padding: 23px 27px;
}
.shav-shell .shav-hero-up { color: #a8e7da; }
.shav-shell .shav-hero-title {
    font-weight: 750;
    font-size: 33px;
    letter-spacing: -.04em;
}
.shav-shell .shav-hero-note { color: #a8b8c0; font-size: 13px; }
.shav-shell .shav-hero-shield {
    background-color: transparent;
    color: #62efd0;
}

/* ============ плитка значка и показатель ============ */
.shav-shell .shav-tile {
    background-color: #203438;
    border: 1px solid #2e484b;
    border-radius: 9px;
    color: #a6e4da;
    padding: 8px;
}
.shav-shell .shav-metric { padding: 11px 13px; }
.shav-shell .shav-metric-value { font-weight: 750; font-size: 22px; }
.shav-shell .shav-metric-title { color: #a8b8c0; font-size: 12px; }

/* ============ карточка-кнопка (quick) ============ */
.shav-shell button.shav-quick {
    background-color: #172227;
    border: 1px solid #2b3c44;
    border-radius: 13px;
    padding: 13px;
}
.shav-shell button.shav-quick:hover { background-color: #203137; border-color: #406068; }
.shav-shell button.shav-quick:disabled { color: #8ba1ac; border-style: dashed; }
.shav-shell .shav-quick-title { font-weight: 700; font-size: 15px; }
.shav-shell .shav-quick-sub { color: #a8b8c0; font-size: 12px; }

/* ============ бейджи ============ */
.shav-shell .shav-chip {
    border: 1px solid #3b5059;
    border-radius: 6px;
    background-color: #1c2a30;
    color: #bdcdd2;
    font-size: 11px;
    font-weight: 650;
    padding: 3px 8px;
}
.shav-shell .shav-chip-ok { background-color: #193731; border-color: #315f54; color: #a7f2de; }
.shav-shell .shav-chip-warn { background-color: #2e2a23; border-color: #514533; color: #f4d8a8; }
.shav-shell .shav-chip-danger { background-color: #38282e; border-color: #603a43; color: #ffb5ba; }
.shav-shell .shav-chip-muted { background-color: #1c2a30; border-color: #3b5059; color: #bdcdd2; }

/* ============ поля и поиск ============ */
.shav-shell entry,
.shav-shell searchentry,
.shav-shell dropdown > button {
    background-color: #0e171c;
    border: 1px solid #3b505a;
    border-radius: 7px;
    min-height: 32px;
    color: #edf4f5;
}
.shav-shell entry:focus-within,
.shav-shell searchentry:focus-within { border-color: #62efd0; }

/* ============ уведомления и пустые состояния ============ */
.shav-shell .shav-notice {
    background-color: #19262b;
    border: 1px solid #354950;
    border-radius: 9px;
    padding: 11px 13px;
    color: #a8b8c0;
    font-size: 12px;
}
.shav-shell .shav-notice-title { color: #edf4f5; font-weight: 700; font-size: 14px; }
.shav-shell .shav-notice-warn { background-color: #2b2924; border-color: #564939; }
.shav-shell .shav-notice-warn .shav-notice-title { color: #f4d8a8; }
.shav-shell .shav-notice-risk { background-color: #33262c; border-color: #603c43; }
.shav-shell .shav-notice-risk .shav-notice-title { color: #ffb5ba; }
.shav-shell .shav-empty {
    border: 1px dashed #2b3c44;
    border-radius: 10px;
    padding: 26px 15px;
    color: #a8b8c0;
}
.shav-shell .shav-empty-title { color: #edf4f5; font-weight: 700; font-size: 15px; }

/* ============ пары ключ-значение и таблицы ============ */
.shav-shell .shav-kv {
    background-color: #152229;
    border: 1px solid #23323a;
    border-radius: 8px;
    padding: 11px;
}
.shav-shell .shav-kv-key { color: #a8b8c0; font-size: 11px; }
.shav-shell .shav-kv-val { font-size: 13px; font-weight: 650; }
.shav-shell .shav-th {
    background-color: #1a262c;
    color: #9eafb8;
    font-size: 11px;
    font-weight: 680;
    letter-spacing: .04em;
}
.shav-shell columnview,
.shav-shell .shav-table {
    background-color: #141d22;
    border: 1px solid #2b3c44;
    border-radius: 10px;
}
.shav-shell columnview header button { background-color: #1a262c; border-radius: 0; }
.shav-shell columnview row:hover { background-color: #19262c; }
.shav-shell list.boxed-list {
    background-color: #141d22;
    border: 1px solid #2b3c44;
    border-radius: 10px;
}
.shav-shell list.boxed-list row { border-bottom: 1px solid #23323a; }
.shav-shell list.boxed-list row:last-child { border-bottom: 0; }
.shav-shell list.boxed-list row:hover { background-color: #19262c; }

/* ============ лента времени ============ */
.shav-shell .shav-timeline {
    border-left: 1px solid #325047;
    padding-left: 14px;
    margin-left: 7px;
}
.shav-shell .shav-event {
    background-color: #17242a;
    border: 1px solid #23323a;
    border-radius: 8px;
    padding: 10px 12px;
}

/* ============ настройки ============ */
.shav-shell .shav-settingsrow {
    border-bottom: 1px solid #23323a;
    padding: 11px 0;
}
.shav-shell .shav-settingsrow:last-child { border-bottom: 0; }

/* ============ совместимость со старыми классами ============ */
.shav-title { font-weight: 750; font-size: 26px; }
.shav-subtitle { opacity: .7; font-size: 13px; }
.card-title { font-weight: 700; font-size: 13px; opacity: .75; }
.card-value { font-weight: 750; font-size: 26px; }
.card-value.red { color: #f0a2a7; }
.card-value.green { color: #62efd0; }
.card-value.warn { color: #f6cc88; }
.card-sub { opacity: .6; font-size: 12px; }
.pill { border-radius: 6px; padding: 2px 8px; font-size: 11px; font-weight: 650; }
.pill-critical { background: rgba(240, 162, 167, .2); color: #f0a2a7; }
.pill-high { background: rgba(240, 162, 167, .16); color: #f0a2a7; }
.pill-medium { background: rgba(246, 204, 136, .22); color: #f6cc88; }
.pill-low { background: rgba(98, 239, 208, .18); color: #62efd0; }
.pill-clean { background: rgba(98, 239, 208, .18); color: #62efd0; }
.mono { font-family: monospace; font-size: 12px; }
.footnote { opacity: .5; font-size: 11px; }
"""

# Светлая тема: роли те же, палитра светлая.
CSS_LIGHT_TEXT = """
.shav-shell.shav-shell-light {
    background-color: #f4f8f9;
    color: #0d1a1f;
}
.shav-shell.shav-shell-light headerbar,
.shav-shell.shav-shell-light .shav-header {
    background-color: #ffffff;
    color: #0d1a1f;
    border-bottom: 1px solid #dbe6ea;
}
.shav-shell.shav-shell-light .shav-brand-sub,
.shav-shell.shav-shell-light .shav-eyebrow,
.shav-shell.shav-shell-light .shav-card-title,
.shav-shell.shav-shell-light .shav-card-sub,
.shav-shell.shav-shell-light .shav-subtitle,
.shav-shell.shav-shell-light .shav-section-sub,
.shav-shell.shav-shell-light .shav-nav-group,
.shav-shell.shav-shell-light .shav-metric-title { color: #4b606a; }
.shav-shell.shav-shell-light .shav-nav {
    background-color: #eef4f6;
    border-right: 1px solid #dbe6ea;
}
.shav-shell.shav-shell-light .shav-nav row { color: #0d1a1f; }
.shav-shell.shav-shell-light .shav-nav row:selected {
    background-color: #d8f3ee;
    border-color: #bfe3db;
    color: #0b3b34;
    box-shadow: inset 3px 0 0 0 #1f9e86;
}
.shav-shell.shav-shell-light .shav-card,
.shav-shell.shav-shell-light .card,
.shav-shell.shav-shell-light .shav-daemon-card,
.shav-shell.shav-shell-light button.shav-quick,
.shav-shell.shav-shell-light .shav-kv,
.shav-shell.shav-shell-light .shav-event,
.shav-shell.shav-shell-light .shav-notice,
.shav-shell.shav-shell-light columnview,
.shav-shell.shav-shell-light list.boxed-list {
    background-color: #ffffff;
    border-color: #dbe6ea;
    color: #0d1a1f;
}
.shav-shell.shav-shell-light button {
    background-color: #ffffff;
    border-color: #c8d8de;
    color: #0d1a1f;
}
.shav-shell.shav-shell-light button.suggested-action {
    background-color: #1f9e86;
    border-color: #1f9e86;
    color: #ffffff;
}
.shav-shell.shav-shell-light .shav-hero {
    background-image: linear-gradient(112deg, #e4f6f2 4%, #f2f8fa 60%, #e9f7f3 100%);
    border-color: #bfe3db;
}
.shav-shell.shav-shell-light .shav-hero-title { color: #0b3b34; }
.shav-shell.shav-shell-light .shav-hero-up { color: #12796a; }
.shav-shell.shav-shell-light .shav-hero-note { color: #4b606a; }
.shav-shell.shav-shell-light .shav-tile {
    background-color: #d8f3ee;
    border-color: #bfe3db;
    color: #12796a;
}
.shav-shell.shav-shell-light .shav-chip-ok { background-color: #d8f3ee; border-color: #bfe3db; color: #12796a; }
.shav-shell.shav-shell-light .shav-chip-warn { background-color: #fbefd8; border-color: #ecd9b4; color: #8a5b12; }
.shav-shell.shav-shell-light .shav-chip-danger { background-color: #fbe3e5; border-color: #efc3c8; color: #8e2f38; }
.shav-shell.shav-shell-light .shav-chip-muted { background-color: #e7eef1; border-color: #d3e0e5; color: #4b606a; }
.shav-shell.shav-shell-light .shav-empty { border-color: #cbd9de; color: #4b606a; }
.shav-shell.shav-shell-light entry,
.shav-shell.shav-shell-light searchentry {
    background-color: #ffffff;
    border-color: #c8d8de;
    color: #0d1a1f;
}
"""

SEV_PILL = {"critical": "pill pill-critical", "high": "pill pill-high",
            "medium": "pill pill-medium", "low": "pill pill-low",
            "clean": "pill pill-clean", "threat": "pill pill-high",
            "unknown": "pill pill-medium"}

_provider = None


def setup():
    global _provider
    sm = Adw.StyleManager.get_default()
    if sm is None:
        return
    if DARK:
        sm.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    else:
        sm.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)

    if _provider is None:
        _provider = Gtk.CssProvider()
        try:
            _provider.load_from_data((CSS_TEXT + CSS_LIGHT_TEXT).encode("utf-8"))
        except Exception:
            _provider.load_from_data(CSS_TEXT.encode("utf-8"))
        display = Gdk.Display.get_default()
        if display is None:
            return
        Gtk.StyleContext.add_provider_for_display(
            display, _provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def is_dark():
    sm = Adw.StyleManager.get_default()
    try:
        if sm is None:
            return DARK
        if hasattr(sm, "get_dark"):
            return bool(sm.get_dark())
        return bool(sm.is_dark())
    except Exception:
        return DARK
