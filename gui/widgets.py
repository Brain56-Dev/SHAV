#!/usr/bin/env python3
# gui/widgets.py — фабрики виджетов для экранов (6.1).
from gi.repository import GdkPixbuf, Gio, GObject, Gtk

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


def logo_texture(size=96):
    import base64
    data = base64.b64decode(LOGO_PNG_B64)
    loader = GdkPixbuf.PixbufLoader.new()
    loader.write(data)
    loader.close()
    pb = loader.get_pixbuf()
    if size and size != pb.get_width():
        pb = pb.scale_simple(size, size, GdkPixbuf.InterpType.NEAREST)
    from gi.repository import Gdk
    return Gdk.Texture.new_for_pixbuf(pb)


def label(text="", cls=None, xalign=0.0, wrap=False, selectable=False):
    lab = Gtk.Label(label=text, xalign=xalign, wrap=wrap)
    if selectable:
        lab.set_selectable(True)
    if cls:
        lab.get_style_context().add_class(cls)
    return lab


def card(spacing=8):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    b.get_style_context().add_class("card")
    return b


def stat_card(title, value_class=""):
    c = card()
    c.get_style_context().add_class("card")
    c.append(label(title, cls="card-title"))
    v = label("", cls="card-value" + (" " + value_class if value_class else ""))
    c.append(v)
    return c, v


def sev_badge(sev):
    sev = str(sev).lower() if sev else ""
    # вердикт (threat) ≠ шкала severity: threat показываем как угрозу,
    # неизвестное никогда не выдаём за clean
    if sev in ("threat", "clean", "unknown"):
        cls = styles.SEV_PILL.get(sev, styles.SEV_PILL["unknown"])
    else:
        cls = styles.SEV_PILL.get(sev, styles.SEV_PILL["unknown"])
    lbl = label(sev.upper() if sev else "", cls=cls, xalign=0.5)
    # #55: текстовое пояснение для скринридера и пользователей без цветового
    # восприятия — тяжесть читается независимо от цвета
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


def scrolled(widget, width=-1, height=-1):
    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    sw.set_child(widget)
    if width > 0 or height > 0:
        sw.set_size_request(width, height)
    return sw


def clear_listbox(box):
    """Удалить все строки ListBox, не полагаясь на remove_all (GTK < 4.12)."""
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
    """Удалить все элементы gio.ListStore без remove_all (GLib < 2.76)."""
    if hasattr(store, "remove_all"):
        try:
            store.remove_all()
            return
        except Exception:
            pass
    while store.get_n_items() > 0:
        store.remove(0)


class Row(GObject.Object):
    """Строка в gio.ListStore для ColumnView. Колонки задаются kwargs."""
    def __init__(self, **cols):
        super().__init__()
        self.__dict__.update(cols)

    def get(self, key):
        return self.__dict__.get(key, "")


def make_column_view(columns, rows=None):
    """Единая фабрика таблиц ColumnView.

    columns: list[(key, title, width)] — порядок колонок.
    rows:    список dict с теми же ключами.
    """
    lst = Gio.ListStore.new(Row)
    if rows:
        for r in rows:
            lst.append(Row(**r))
    sel = Gtk.SingleSelection(model=lst)
    view = Gtk.ColumnView(model=sel, reorderable=False)
    for key, title, width in columns:
        factory = Gtk.SignalListItemFactory()

        def setup_cb(_fac, item):
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                          spacing=8, margin_top=4, margin_bottom=4,
                          margin_start=6, margin_end=6)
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
                old = box.get_first_child()
                box.remove(old)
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