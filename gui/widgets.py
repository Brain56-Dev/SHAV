#!/usr/bin/env python3
# gui/widgets.py — компоненты «Центра защиты» по прототипу (6.3).
#
# Классы соответствуют CSS прототипа: .panel, .tile, .badge, .metric, .quick,
# .notice, .empty, .kv, .settingsrow, .search-wrap. Страницы собираются из
# ShavPage (заголовок раздела) и panel() — как в макете.
import base64

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GObject, Gtk, Pango

from . import styles

LOGO_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAC40lEQVR42u2dQXbDIAxEc4Mue4fe"
    "/37tNoviIKSRRmh4L5s824j5CAuB7ddLRUWlcfn6/vmVCoXiCwABAEEQgFlDxbvwCAhXQY0UaSV8"
    "JAwUVArxTxtkER5R1zXiZ3kBm810ACIalA32KvERgmXY3PrGi/QClDe1BLAyGukFyJC2HYSVscih"
    "CH3TbQPgk7BM46vVlhYQdoxkuNGd1N8KAGvI5613DABEIyPqbAEAnV5A/Xbb1ApAlDdUiX8FgKeo"
    "ohoCqlNRANgN66oBWEPPljNi9vtA69DTYrx1clYhvsWLWybkGLxhZxi9bj1gJ45mGXKuBGDNt1SP"
    "+W1T0acAGMb+nePbpCKsIlQCsBzfJht6808ABGAuhPbRjwAIgAAIgMS/D8IU8WkhCIDEnwsBvVrF"
    "dC06AFlLhmzi00DIaFzV+fQAMo1nunY5BITBkesFuza3BeEdAk5XzhC5/p1OQOkJXhFWOw+Qgv5X"
    "x66H0N4LTl17tZL26f8TAKvl0uh2tAVgXZONPC7CRmrxrYbvbGWx9v7T4dTT5rK9PxGNfNptEQ3g"
    "dPNWOQCv0d4t4jsAkPZQzgUiIyeUN0XYQQkgC6L3XNRLPagAnBjkFRJRh2UYpAEQ8cYSNABPe6kB"
    "ZD/97omkvB5Kn5CLuH6nVT8ZJAD+iIQ5grvWA7yRiTfiGg/ACqHqlQMCAMhLjQGA6JURD+JF5J/o"
    "AUQPC5FPQnomXrQZUSSA6EdRowBQxsaI2Sri7SeemS8NgJ3URJShWUNBCwDvPSp720bmtZ92V7SZ"
    "qmd5QMZbdJUvCZw/jAKA/IiDAAAAROzPQWzUHZW2zd5CPuIx1ahrnnjE1b0f3Qi0ENd+P6ADhKs+"
    "4JAJAf0NgfYf8okep7M6ykkuqyWAysa1f0MWosETbaFy+Wl2jIQwWnxkNMNapyBIfA5hJH6hOBK/"
    "MNUg4Q8Fk/gXQJD4heJJ/CAIFeeqOHuxen+xF0h8FZUO5Q/hh4ISLspDFAAAAABJRU5ErkJggg=="
)


# ================================================================ базовое
def logo_texture(size=96):
    data = base64.b64decode(LOGO_PNG_B64)
    loader = GdkPixbuf.PixbufLoader.new()
    loader.write(data)
    loader.close()
    pb = loader.get_pixbuf()
    if size and size != pb.get_width():
        pb = pb.scale_simple(size, size, GdkPixbuf.InterpType.NEAREST)
    return Gdk.Texture.new_for_pixbuf(pb)


def label(text="", cls=None, xalign=0.0, wrap=False, selectable=False):
    lab = Gtk.Label(label=text, xalign=xalign, wrap=wrap)
    if selectable:
        lab.set_selectable(True)
    if cls:
        lab.get_style_context().add_class(cls)
    return lab


def mono(text, selectable=True, ellipsize=False, wrap=False):
    lab = Gtk.Label(label=str(text), xalign=0.0, selectable=selectable,
                    wrap=wrap)
    lab.get_style_context().add_class("mono")
    if ellipsize:
        lab.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    return lab


def path_label(text, ellipsize=True):
    return mono(text, ellipsize=ellipsize)


def card(spacing=8):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    b.get_style_context().add_class("card")
    return b


def shav_card(spacing=8, cls="shav-card"):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    box.get_style_context().add_class(cls)
    return box


def tile(icon, size=20, px=20):
    box = Gtk.Box()
    box.get_style_context().add_class("shav-tile")
    box.append(Gtk.Image(icon_name=icon, pixel_size=px))
    box.set_valign(Gtk.Align.CENTER)
    return box


def chip(text, kind="muted"):
    cls = {"ok": "shav-chip-ok", "warn": "shav-chip-warn",
           "danger": "shav-chip-danger", "risk": "shav-chip-danger",
           "muted": "shav-chip-muted"}.get(kind, "shav-chip-muted")
    return label(text, cls="shav-chip " + cls, xalign=0.5)


def badge(text, kind="muted"):
    return chip(text, kind)


def sev_badge(sev):
    sev = str(sev).lower() if sev else ""
    lbl = label(sev.upper() if sev else "", cls=styles.SEV_PILL.get(
        sev, styles.SEV_PILL["unknown"]), xalign=0.5)
    _explain = {"critical": "критическая угроза", "high": "высокая угроза",
                "medium": "средняя угроза", "low": "низкая угроза",
                "clean": "чисто", "threat": "угроза", "unknown": "неизвестно"}
    if sev in _explain:
        lbl.set_tooltip_text(_explain[sev])
        try:
            lbl.set_accessible_role(Gtk.AccessibleRole.LABEL)
        except Exception:
            pass
    return lbl


# ================================================================ панели
def panel(title, subtitle="", badge_widget=None, icon=None, spacing=10):
    """Панель .panel: заголовок с иконкой, подпись, статус справа, тело.

    Возвращает (card, body): тело — вертикальный Box для содержимого.
    """
    card_box = shav_card(spacing=0)
    head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    head.get_style_context().add_class("shav-panel-head")
    titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    titles.set_hexpand(True)
    title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
    if icon:
        img = Gtk.Image(icon_name=icon, pixel_size=18)
        img.get_style_context().add_class("shav-tile-icon")
        title_row.append(img)
    title_row.append(label(title, cls="shav-panel-title"))
    titles.append(title_row)
    if subtitle:
        titles.append(label(subtitle, cls="shav-panel-sub", wrap=True))
    head.append(titles)
    if badge_widget is not None:
        holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        holder.set_valign(Gtk.Align.START)
        holder.append(badge_widget)
        head.append(holder)
    card_box.append(head)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    card_box.append(body)
    return card_box, body


def notice(kind, title, text=""):
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
    box.get_style_context().add_class("shav-notice")
    if kind == "warn":
        box.get_style_context().add_class("shav-notice-warn")
    elif kind in ("risk", "error", "danger"):
        box.get_style_context().add_class("shav-notice-risk")
    icon = {"warn": "dialog-warning-symbolic",
            "risk": "dialog-error-symbolic",
            "error": "dialog-error-symbolic"}.get(kind, "dialog-information-symbolic")
    box.append(Gtk.Image(icon_name=icon, pixel_size=18))
    vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    vb.set_hexpand(True)
    vb.append(label(title, cls="shav-notice-title", wrap=True))
    if text:
        vb.append(label(text, wrap=True))
    box.append(vb)
    return box


def empty_state(icon, title, text="", actions=()):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.get_style_context().add_class("shav-empty")
    box.set_halign(Gtk.Align.FILL)
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    inner.set_halign(Gtk.Align.CENTER)
    inner.append(tile(icon, px=22))
    inner.append(label(title, cls="shav-empty-title", xalign=0.5))
    if text:
        lab = label(text, wrap=True, xalign=0.5)
        lab.set_max_width_chars(70)
        inner.append(lab)
    for act in actions:
        inner.append(act)
    box.append(inner)
    return box


def state(text, kind="info"):
    """Компактное состояние вместо данных (для списков)."""
    icon = {"error": "dialog-error-symbolic", "loading": "content-loading-symbolic"
            }.get(kind, "dialog-information-symbolic")
    return notice("risk" if kind == "error" else kind, text)


def kv(key, value_widget, monospace=False):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    box.get_style_context().add_class("shav-kv")
    box.append(label(key, cls="shav-kv-key"))
    if isinstance(value_widget, str):
        value_widget = (mono(value_widget, wrap=True) if monospace
                        else label(value_widget, cls="shav-kv-val", wrap=True))
    box.append(value_widget)
    return box


def field(title, widget):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    box.append(label(title, cls="shav-card-sub"))
    widget.set_hexpand(True)
    box.append(widget)
    return box


def settings_row(title, subtitle, widget):
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    row.get_style_context().add_class("shav-settingsrow")
    vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    vb.set_hexpand(True)
    vb.append(label(title))
    if subtitle:
        vb.append(label(subtitle, cls="shav-card-sub"))
    row.append(vb)
    widget.set_valign(Gtk.Align.CENTER)
    row.append(widget)
    return row


# ================================================================ плитки
def metric(icon, title, value="—", caption=""):
    """Показатель .metric: плитка значка, подпись и крупное значение."""
    box = shav_card(spacing=0, cls="shav-metric")
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
    row.append(tile(icon))
    vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    vb.set_hexpand(True)
    vb.append(label(title, cls="shav-metric-title"))
    val = label(value, cls="shav-metric-value")
    vb.append(val)
    cap = label(caption, cls="shav-card-sub", wrap=True)
    cap.set_visible(bool(caption))
    vb.append(cap)
    row.append(vb)
    box.append(row)
    return box, val, cap


def quick(icon, title, subtitle, on_click=None, enabled=True):
    btn = Gtk.Button(css_classes=["shav-quick"])
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    row.append(tile(icon))
    vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    vb.set_hexpand(True)
    vb.append(label(title, cls="shav-quick-title"))
    vb.append(label(subtitle, cls="shav-quick-sub", wrap=True))
    row.append(vb)
    row.append(Gtk.Image(icon_name="go-next-symbolic", pixel_size=14))
    btn.set_child(row)
    btn.set_sensitive(enabled)
    if on_click is not None and enabled:
        btn.connect("clicked", lambda _b: on_click())
    return btn


# прежнее имя фабрики
tool = quick


def search_field(placeholder):
    entry = Gtk.SearchEntry(placeholder_text=placeholder)
    entry.set_hexpand(True)
    return entry


def select(values, active=0):
    dd = Gtk.DropDown.new_from_strings(list(values))
    try:
        dd.set_selected(active)
    except Exception:
        pass
    return dd


def section(title, subtitle=None):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    box.append(label(title, cls="shav-section"))
    if subtitle:
        box.append(label(subtitle, cls="shav-section-sub"))
    return box


# ================================================================ списки
def scrolled(widget, width=-1, height=-1):
    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    sw.set_child(widget)
    if width > 0 or height > 0:
        sw.set_size_request(width, height)
    return sw


def clear_listbox(box):
    if hasattr(box, "remove_all"):
        try:
            box.remove_all()
            return
        except Exception:
            pass
    start = box.get_first_child()
    while start is not None:
        nxt = start.get_next_sibling()
        box.remove(start)
        start = nxt


def clear_liststore(store):
    if hasattr(store, "remove_all"):
        try:
            store.remove_all()
            return
        except Exception:
            pass
    while store.get_n_items() > 0:
        store.remove(0)


def clear_widget(widget):
    child = widget.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        widget.remove(child)
        child = nxt


class Row(GObject.Object):
    def __init__(self, **cols):
        super().__init__()
        self.__dict__.update(cols)

    def get(self, key):
        return self.__dict__.get(key, "")


def make_column_view(columns, rows=None):
    """Таблица .table: columns = [(key, title, width)]."""
    lst = Gio.ListStore.new(Row)
    if rows:
        for r in rows:
            lst.append(Row(**r))
    sel = Gtk.SingleSelection(model=lst)
    view = Gtk.ColumnView(model=sel, reorderable=False)
    view.get_style_context().add_class("shav-table")
    for key, title, width in columns:
        factory = Gtk.SignalListItemFactory()

        def setup_cb(_fac, item):
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                          spacing=8, margin_top=4, margin_bottom=4,
                          margin_start=10, margin_end=10)
            lab = Gtk.Label(xalign=0.0, ellipsize=3)
            lab.set_hexpand(True)
            box.append(lab)
            item.set_child(box)

        def bind_cb(_fac, item, _key=key):
            box = item.get_child()
            lab = box.get_first_child()
            row = item.get_item()
            value = row.get(_key) if row else ""
            if _key.endswith("_sev") or _key == "severity":
                box.remove(lab)
                pill = sev_badge(value)
                pill.set_halign(Gtk.Align.START)
                box.append(pill)
            else:
                lab.set_text(str(value) if value is not None else "")

        factory.connect("setup", setup_cb)
        factory.connect("bind", bind_cb)
        col = Gtk.ColumnViewColumn(
            title=title, factory=factory,
            fixed_width=width if width else -1)
        view.append_column(col)
    return view, lst


def action_row(label_text, subtitle="", active=False, on_switch=None, key=None):
    row = Gtk.ListBoxRow()
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12,
                  margin_top=8, margin_bottom=8, margin_start=12, margin_end=12)
    vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    vb.set_hexpand(True)
    vb.append(label(label_text))
    if subtitle:
        vb.append(label(subtitle, cls="card-sub"))
    box.append(vb)
    sw = Gtk.Switch(active=active)
    sw.set_valign(Gtk.Align.CENTER)
    if on_switch and key:
        sw.connect("state-set",
                   lambda _sw, state, k=key: on_switch(k, state))
    box.append(sw)
    row.set_child(box)
    return row


# ================================================================ страница
class ShavPage(Gtk.Box):
    """Рабочая страница: категория, заголовок, описание, действия, прокрутка.

    Разметка повторяет .heading прототипа: сверху категория (.up), затем h1,
    описание и кнопки справа. Содержимое складывается в self.body."""

    def __init__(self, backend, title, subtitle="", eyebrow="ПАНЕЛЬ МОНИТОРИНГА"):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.backend = backend
        self.set_hexpand(True)
        self.set_vexpand(True)

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        inner.get_style_context().add_class("shav-page")
        inner.set_margin_top(27)
        inner.set_margin_bottom(24)
        inner.set_margin_start(30)
        inner.set_margin_end(30)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        titles.set_hexpand(True)
        titles.append(label(eyebrow, cls="shav-eyebrow"))
        titles.append(label(title, cls="shav-title", wrap=True))
        if subtitle:
            titles.append(label(subtitle, cls="shav-subtitle", wrap=True))
        header.append(titles)
        self.actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.actions.set_valign(Gtk.Align.START)
        header.append(self.actions)
        inner.append(header)

        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=19)
        inner.append(self.body)

        self._inner = inner
        target = inner
        try:
            clamp = Adw.Clamp()
            clamp.set_maximum_size(1180)
            clamp.set_tightening_threshold(760)
            clamp.set_child(inner)
            target = clamp
        except Exception:
            pass
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_child(target)
        sw.set_vexpand(True)
        self.append(sw)

    def add_action(self, widget):
        self.actions.append(widget)
        return widget

    def refresh(self):
        return None
