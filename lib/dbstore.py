#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lib/dbstore.py — хранилище сигнатур shav на SQLite (только stdlib).

Зачем: текстовый формат `H|значение|Имя|severity` хорош как обменный, но
плохо масштабируется — каждая строка парсится при запуске, дедупликация и
дельта делаются полным перебором, а параллельные записи ломают файл.

Схема (SQLite 3, WAL):

    meta(key TEXT PRIMARY KEY, value TEXT)      — schema, tool, created, …
    sigs(id INTEGER PRIMARY KEY AUTOINCREMENT,
         kind TEXT, value TEXT, name TEXT, severity TEXT, source TEXT, added TEXT,
         UNIQUE(kind, value))
    + индексы по kind, name, severity, source

Типы сигнатур те же: H sha256, M md5, B байтовый образец, R regex содержимого,
F regex имени. Поля разделяются столбцами, поэтому «|» внутри regex больше не
ломает разбор.

Команды CLI (то, что зовёт `shav`):

    version                        версия хранилища
    info    <db>                   формат, размер, записи по типам
    count   <db>                   "<всего> <хэшей>" — как раньше
    stats   <db> [--json]          подробная статистика
    verify  <db>                   проверка целостности и значений
    add     <db> <тип> <знач> <имя> <sev> [--source S]
    migrate <text> <db>            текст → SQLite
    export-text <db> [--out F]     SQLite → текст
    dedup   <db>                   убрать дубли (kind,value)
    delta   <old> <new> <out|->    текстовые строки "-…" и "+…"
    apply   <base> <delta> <out>   применить дельту к копии базы
    vacuum  <db>                   сжать файл
    build   --src DIR --out FILE   сборка из сырья (через lib/dbsources.py)
"""

import argparse
import json
import os
import re
import shutil
import sqlite3
import string
import sys
import time

STORE_VERSION = "1.0"
SHAV_VERSION = "6.0-alpha"
MAGIC = b"SQLite format 3\x00"
KINDS = ("H", "M", "B", "R", "F")
SEVERITIES = ("low", "medium", "high", "critical")
KIND_NAMES = {"H": "sha256", "M": "md5", "B": "bytes", "R": "regex", "F": "name"}

_POSIX_REPL = {
    "space": r"\t\n\x0b\f\r ",
    "digit": "0-9",
    "xdigit": "0-9A-Fa-f",
    "alpha": "A-Za-z",
    "alnum": "0-9A-Za-z",
    "upper": "A-Z",
    "lower": "a-z",
    "blank": r"\t ",
    "cntrl": r"\x00-\x1f\x7f",
    "graph": r"\x21-\x7e",
    "print": r"\x20-\x7e",
    "punct": re.escape(string.punctuation),
}


def compile_regex(value):
    """POSIX ERE -> Python re, как в ядре: без трансляции `[[:space:]]`
    Python 3.12 ругается FutureWarning на вложенный set в stderr."""
    pat = re.sub(r"\[:([a-z]+):\]",
                 lambda m: _POSIX_REPL.get(m.group(1), m.group(0)), value)
    pat = pat.replace("\\<", "\\b").replace("\\>", "\\b")
    return re.compile(pat)

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sigs (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  kind     TEXT NOT NULL,
  value    TEXT NOT NULL,
  name     TEXT NOT NULL,
  severity TEXT NOT NULL,
  source   TEXT NOT NULL DEFAULT '',
  added    TEXT NOT NULL DEFAULT '',
  UNIQUE (kind, value)
);
CREATE INDEX IF NOT EXISTS sigs_kind  ON sigs(kind);
CREATE INDEX IF NOT EXISTS sigs_name  ON sigs(name);
CREATE INDEX IF NOT EXISTS sigs_sev   ON sigs(severity);
CREATE INDEX IF NOT EXISTS sigs_src   ON sigs(source);
"""

HEX64 = re.compile(r"[0-9a-fA-F]{64}\Z")
HEX32 = re.compile(r"[0-9a-fA-F]{32}\Z")
BYTES = re.compile(r"(?:[0-9a-fA-F]{2}|\?\?)+\Z")


def die(msg, code=2):
    print(f"[x] {msg}", file=sys.stderr)
    raise SystemExit(code)


def now_iso(t=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def is_sqlite(path):
    """Похож ли файл на SQLite — по 16-байтовому заголовку."""
    try:
        with open(path, "rb") as f:
            return f.read(16) == MAGIC
    except OSError:
        return False


def connect(path, create=False):
    if not create and not os.path.isfile(path):
        die(f"нет файла базы: {path}")
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    if create or _empty(conn):
        conn.executescript(SCHEMA)
        set_meta(conn, "schema", STORE_VERSION)
        set_meta(conn, "tool", f"shav {SHAV_VERSION}")
        set_meta(conn, "created", now_iso())
    return conn


def _empty(conn):
    try:
        return not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sigs'"
        ).fetchone()
    except sqlite3.DatabaseError:
        return True


def set_meta(conn, key, value):
    conn.execute("INSERT INTO meta(key, value) VALUES(?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, str(value)))


def get_meta(conn, key, default=""):
    try:
        row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    except sqlite3.DatabaseError:
        return default
    return row["value"] if row else default


# ------------------------------------------------------------------ запись


def add_rows(conn, rows, source="", batch=2000):
    """Добавить [(kind, value, name, sev)] пачкой. Возвращает (added, dup)."""
    added = dup = 0
    stamp = now_iso()
    buf = []
    for kind, value, name, sev in rows:
        kind = str(kind).upper()
        if kind not in KINDS:
            continue
        sev = str(sev).lower()
        if sev not in SEVERITIES:
            sev = "medium"
        value = str(value).strip()
        name = re.sub(r"[\t|]", " ", str(name)).strip()[:120] or "shav.DB"
        if not value:
            continue
        buf.append((kind, value, name, sev, source, stamp))
        if len(buf) >= batch:
            a, d = _flush(conn, buf)
            added, dup = added + a, dup + d
            buf = []
    if buf:
        a, d = _flush(conn, buf)
        added, dup = added + a, dup + d
    conn.commit()
    return added, dup


def _flush(conn, buf):
    before = conn.total_changes
    conn.executemany("INSERT OR IGNORE INTO sigs"
                     "(kind, value, name, severity, source, added) "
                     "VALUES(?,?,?,?,?,?)", buf)
    added = conn.total_changes - before
    return added, len(buf) - added


def write_db(path, rows, source="", replace=True):
    """Собрать базу с нуля (атомарно через .tmp + os.replace)."""
    tmp = path + ".tmp"
    if os.path.exists(tmp):
        os.unlink(tmp)
    conn = connect(tmp, create=True)
    added, dup = add_rows(conn, rows, source=source)
    set_meta(conn, "total", added)
    set_meta(conn, "built", now_iso())
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    for junk in (tmp + "-wal", tmp + "-shm"):
        if os.path.exists(junk):
            os.unlink(junk)
    if os.path.exists(path) and not replace:
        die(f"файл уже есть: {path}")
    if os.path.exists(path):
        shutil.copyfile(path, path + ".bak")
    os.replace(tmp, path)
    return added, dup


# ------------------------------------------------------------------ чтение


def iter_rows(path):
    """Строки (kind, value, name, severity) из SQLite или текстового файла."""
    if is_sqlite(path):
        conn = sqlite3.connect(path, timeout=30)
        try:
            for kind, value, name, sev in conn.execute(
                    "SELECT kind, value, name, severity FROM sigs "
                    "ORDER BY id"):
                yield (kind, value, name, sev)
        finally:
            conn.close()
        return
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.rstrip("\n").rstrip("\r")
            if not line or line.lstrip().startswith("#"):
                continue
            parts = line.split("|")
            if len(parts) < 4 or parts[0] not in KINDS:
                continue
            yield (parts[0], "|".join(parts[1:-2]), parts[-2], parts[-1])


def text_line(row):
    kind, value, name, sev = row
    return f"{kind}|{value}|{name}|{sev}"


def counts(path):
    if is_sqlite(path):
        conn = sqlite3.connect(path, timeout=30)
        try:
            out = {r[0]: r[1] for r in conn.execute(
                "SELECT kind, COUNT(*) FROM sigs GROUP BY kind")}
        finally:
            conn.close()
        return out
    out = {}
    for kind, _v, _n, _s in iter_rows(path):
        out[kind] = out.get(kind, 0) + 1
    return out


def load_rows(path):
    """Список строк базы (для ядра скана)."""
    return list(iter_rows(path))


# ------------------------------------------------------------------ проверка


def verify(path):
    """Проверка базы. Возвращает (ok, errors[list[str]], stats[dict])."""
    errors = []
    stats = {"format": "sqlite" if is_sqlite(path) else "text",
             "total": 0, "errors": 0}
    by_kind = {k: 0 for k in KINDS}
    if not os.path.isfile(path):
        return False, [f"нет файла: {path}"], stats
    if not is_sqlite(path):
        return _verify_text(path, errors, stats, by_kind)
    try:
        conn = sqlite3.connect(path, timeout=30)
        conn.row_factory = sqlite3.Row
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            errors.append(f"integrity_check: {integrity}")
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "sigs" not in names:
            errors.append("нет таблицы sigs")
            conn.close()
            return False, errors, stats
        seen = set()
        for n, row in enumerate(conn.execute(
                "SELECT id, kind, value, name, severity FROM sigs ORDER BY id"), 1):
            kind, value = row["kind"], row["value"]
            sev, name = row["severity"], row["name"]
            stats["total"] += 1
            if kind not in KINDS:
                errors.append(f"id={row['id']}: неизвестный тип {kind!r}")
                continue
            by_kind[kind] += 1
            if sev not in SEVERITIES:
                errors.append(f"id={row['id']}: severity {sev!r}")
            if not value:
                errors.append(f"id={row['id']}: пустое значение")
            elif kind == "H" and not HEX64.match(value):
                errors.append(f"id={row['id']}: sha256 не hex64")
            elif kind == "M" and not HEX32.match(value):
                errors.append(f"id={row['id']}: md5 не hex32")
            elif kind == "B" and (len(value) % 2 or not BYTES.match(value)):
                errors.append(f"id={row['id']}: байтовый образец не hex/??")
            elif kind in ("R", "F"):
                try:
                    compile_regex(value)
                except re.error as e:
                    errors.append(f"id={row['id']}: regex не компилируется ({e})")
            if not name:
                errors.append(f"id={row['id']}: пустое имя")
            key = (kind, value.lower())
            if key in seen:
                errors.append(f"id={row['id']}: дубль {kind}/{value[:16]}…")
            seen.add(key)
        conn.close()
    except sqlite3.DatabaseError as e:
        errors.append(f"не читается как SQLite: {e}")
    stats["errors"] = len(errors)
    return not errors, errors, _with_kinds(stats, by_kind)


def _verify_text(path, errors, stats, by_kind):
    seen = set()
    with open(path, encoding="utf-8", errors="replace") as f:
        for n, raw in enumerate(f, 1):
            line = raw.rstrip("\n").rstrip("\r")
            if not line or line.lstrip().startswith("#"):
                continue
            stats["total"] += 1
            parts = line.split("|")
            if len(parts) < 4 or parts[0] not in KINDS:
                errors.append(f"строка {n}: не разобрана")
                continue
            kind, sev, name = parts[0], parts[-1], parts[-2]
            value = "|".join(parts[1:-2])
            by_kind[kind] += 1
            if sev not in SEVERITIES:
                errors.append(f"строка {n}: severity {sev!r}")
            if kind == "H" and not HEX64.match(value):
                errors.append(f"строка {n}: sha256 не hex64")
            elif kind == "M" and not HEX32.match(value):
                errors.append(f"строка {n}: md5 не hex32")
            elif kind == "B" and (len(value) % 2 or not BYTES.match(value)):
                errors.append(f"строка {n}: байтовый образец не hex/??")
            elif kind in ("R", "F"):
                try:
                    compile_regex(value)
                except re.error as e:
                    errors.append(f"строка {n}: regex не компилируется ({e})")
            if not name:
                errors.append(f"строка {n}: пустое имя")
            key = (kind, value.lower())
            if key in seen:
                errors.append(f"строка {n}: дубль {kind}/{value[:16]}…")
            seen.add(key)
    stats["errors"] = len(errors)
    return not errors, errors, _with_kinds(stats, by_kind)


def _with_kinds(stats, by_kind):
    out = dict(stats)
    out["by_kind"] = {k: v for k, v in by_kind.items() if v}
    return out


# ------------------------------------------------------------------ операции


def dedup(path):
    """Убрать дубли (kind, value); остаётся первая по id. Возвращает removed."""
    if not is_sqlite(path):
        return _dedup_text(path)
    conn = connect(path)
    before = conn.execute("SELECT COUNT(*) FROM sigs").fetchone()[0]
    conn.execute("DELETE FROM sigs WHERE id NOT IN "
                 "(SELECT MIN(id) FROM sigs GROUP BY kind, lower(value))")
    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM sigs").fetchone()[0]
    conn.close()
    return before - after


def _dedup_text(path):
    seen, kept, removed = set(), [], 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.rstrip("\n").rstrip("\r")
            if not line or line.lstrip().startswith("#"):
                kept.append(line)
                continue
            parts = line.split("|")
            key = (parts[0], "|".join(parts[1:-2]).lower()) if len(parts) >= 4 else None
            if key and key in seen:
                removed += 1
                continue
            if key:
                seen.add(key)
            kept.append(line)
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        for line in kept:
            f.write(line + "\n")
    os.replace(path + ".tmp", path)
    return removed


def delta(old, new, out):
    """Текстовые строки '-старая' и '+новая' — формат совместим с 3.x."""
    a = [text_line(r) for r in iter_rows(old)]
    b = [text_line(r) for r in iter_rows(new)]
    sa, sb = set(a), set(b)
    lines = ["-" + x for x in a if x not in sb] + \
            ["+" + x for x in b if x not in sa]
    if out == "-":
        for line in lines:
            print(line)
        return len(lines)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        for line in lines:
            f.write(line + "\n")
    return len(lines)


def apply_delta(base, delta_path, out):
    """Применить текстовую дельту к базе (текст или SQLite) → новый файл."""
    rows = list(iter_rows(base))
    index = {text_line(r): r for r in rows}
    order = [text_line(r) for r in rows]
    with open(delta_path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.rstrip("\n").rstrip("\r")
            if len(line) < 2 or line[0] not in "+-":
                continue
            sign, body = line[0], line[1:]
            if sign == "-":
                if body in index:
                    index.pop(body)
                    order.remove(body)
                continue
            parts = body.split("|")
            if len(parts) < 4:
                continue
            row = (parts[0], "|".join(parts[1:-2]), parts[-2], parts[-1])
            if body not in index:
                index[body] = row
                order.append(body)
    merged = [index[k] for k in order if k in index]
    if out.lower().endswith(".db") and is_sqlite(base):
        write_db(out, merged)
        return len(merged)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        for row in merged:
            f.write(text_line(row) + "\n")
    return len(merged)


def migrate(text_path, out_path):
    """Текст → SQLite. Возвращает (added, skipped)."""
    if is_sqlite(text_path):
        if os.path.abspath(text_path) != os.path.abspath(out_path):
            shutil.copyfile(text_path, out_path)
        return counts(out_path), 0
    rows = list(iter_rows(text_path))
    added, dup = write_db(out_path, rows, source="migrate")
    return added, dup


def stats(path):
    st = {"db": os.path.abspath(path), "format": "sqlite" if is_sqlite(path) else "text",
          "size": os.path.getsize(path), "sha256": _sha256(path)}
    by_kind = counts(path)
    st["total"] = sum(by_kind.values())
    st["by_kind"] = by_kind
    if is_sqlite(path):
        conn = sqlite3.connect(path, timeout=30)
        try:
            st["sources"] = {r[0] or "—": r[1] for r in conn.execute(
                "SELECT source, COUNT(*) FROM sigs GROUP BY source ORDER BY 2 DESC")}
            st["severity"] = {r[0]: r[1] for r in conn.execute(
                "SELECT severity, COUNT(*) FROM sigs GROUP BY severity")}
            st["meta"] = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM meta")}
            st["pages"] = {"page_size": conn.execute("PRAGMA page_size").fetchone()[0],
                           "page_count": conn.execute("PRAGMA page_count").fetchone()[0]}
            st["wal"] = conn.execute("PRAGMA journal_mode").fetchone()[0]
        finally:
            conn.close()
    return st


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def vacuum(path):
    conn = connect(path)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("VACUUM")
    conn.close()


def text_view(path, out_dir):
    """Текстовый вид базы для ядер, читающих только текст (Rust, C++).

    Кэшируется рядом с базой и пересобирается при изменении исходника."""
    os.makedirs(out_dir, exist_ok=True)
    view = os.path.join(out_dir, os.path.basename(path) + ".txt")
    stamp = view + ".stamp"
    src = f"{os.path.getsize(path)}:{os.path.getmtime(path):.0f}"
    try:
        with open(stamp, encoding="utf-8") as f:
            if f.read().strip() == src and os.path.isfile(view):
                return view
    except OSError:
        pass
    tmp = view + ".tmp"
    by_kind = {}
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# shav signature view v{SHAV_VERSION} — только для текстовых ядер\n")
        for row in iter_rows(path):
            by_kind[row[0]] = by_kind.get(row[0], 0) + 1
            f.write(text_line(row) + "\n")
    os.replace(tmp, view)
    with open(stamp, "w", encoding="utf-8") as f:
        f.write(src)
    return view


# ------------------------------------------------------------------ CLI


def cmd_info(o):
    path = o.db
    fmt = "sqlite" if is_sqlite(path) else "text"
    by_kind = counts(path)
    total = sum(by_kind.values())
    size = os.path.getsize(path) if os.path.isfile(path) else 0
    print(f"база: {path}")
    print(f"  формат: {fmt} · размер: {size} Б · записей: {total}")
    if by_kind:
        print("  по типам: " + " ".join(f"{k}={v}" for k, v in sorted(by_kind.items())))
    if fmt == "sqlite":
        conn = sqlite3.connect(path, timeout=30)
        try:
            meta = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM meta")}
        finally:
            conn.close()
        if meta.get("created"):
            print(f"  создана: {meta['created']} · инструмент: {meta.get('tool', '—')}")
    return 0


def cmd_stats(o):
    st = stats(o.db)
    if o.json:
        print(json.dumps(st, ensure_ascii=False, indent=1))
        return 0
    print(f"база: {st['db']}")
    print(f"  формат: {st['format']} · {st['size']} Б · sha256 {st['sha256'][:16]}…")
    print(f"  сигнатур: {st['total']}")
    for k in KINDS:
        if st["by_kind"].get(k):
            print(f"    {k} ({KIND_NAMES[k]}): {st['by_kind'][k]}")
    for key, val in (st.get("severity") or {}).items():
        print(f"  {key}: {val}")
    for src, n in (st.get("sources") or {}).items():
        print(f"  источник {src}: {n}")
    if st.get("pages"):
        p = st["pages"]
        print(f"  страниц: {p['page_count']} × {p['page_size']} Б · журнал {st.get('wal')}")
    return 0


def cmd_verify(o):
    ok, errors, st = verify(o.db)
    for e in errors[:200]:
        print(f"E|{e}")
    if len(errors) > 200:
        print(f"E|… и ещё {len(errors) - 200} ошибок")
    by = st.get("by_kind", {})
    print("total=%d hash=%d md5=%d bytes=%d regex=%d name=%d errors=%d"
          % (st.get("total", 0), by.get("H", 0), by.get("M", 0), by.get("B", 0),
             by.get("R", 0), by.get("F", 0), len(errors)))
    return 0 if ok else 1


def cmd_count(o):
    by_kind = counts(o.db)
    print(f"{sum(by_kind.values())} {by_kind.get('H', 0)}")
    return 0


def cmd_add(o):
    if o.kind not in KINDS:
        die(f"тип: {'|'.join(KINDS)}")
    if o.kind == "H" and not HEX64.match(o.value):
        die("нужен sha256 hex64")
    if is_sqlite(o.db):
        conn = connect(o.db)
        added, dup = add_rows(conn, [(o.kind, o.value, o.name, o.severity)],
                              source=o.source)
        conn.close()
        print(f"DBADD\t{o.name}" if added else f"DBSKIP\t{o.name}")
        return 0
    line = f"{o.kind}|{o.value}|{o.name}|{o.severity}"
    try:
        with open(o.db, encoding="utf-8") as f:
            for raw in f:
                if raw.rstrip("\n") == line:
                    print(f"DBSKIP\t{o.name}")
                    return 0
    except OSError:
        pass
    with open(o.db, "a", encoding="utf-8", newline="\n") as f:
        f.write(line + "\n")
    print(f"DBADD\t{o.name}")
    return 0


def cmd_migrate(o):
    by_kind, dup = migrate(o.text, o.db)
    by_kind = by_kind if isinstance(by_kind, dict) else counts(o.db)
    total = sum(by_kind.values())
    print(f"база: {o.db} · {total} сигнатур · "
          + " ".join(f"{k}={v}" for k, v in sorted(by_kind.items())))
    return 0


def cmd_export_text(o):
    lines = [text_line(r) for r in iter_rows(o.db)]
    if o.out:
        with open(o.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(f"# shav signatures v{SHAV_VERSION} · записей: {len(lines)}\n")
            for line in lines:
                f.write(line + "\n")
        print(f"текст: {o.out} · строк: {len(lines)}")
        return 0
    for line in lines:
        print(line)
    return 0


def cmd_dedup(o):
    removed = dedup(o.db)
    left = sum(counts(o.db).values())
    print(f"removed={removed} kept={left}")
    return 0


def cmd_delta(o):
    n = delta(o.old, o.new, o.out)
    print(f"delta={n}", file=sys.stderr)
    return 0


def cmd_apply(o):
    n = apply_delta(o.base, o.delta, o.out)
    print(f"apply={n}")
    return 0


def cmd_vacuum(o):
    vacuum(o.db)
    print(f"сжато: {o.db} · {os.path.getsize(o.db)} Б")
    return 0


def cmd_build(o):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import dbsources  # noqa: E402 — локальный модуль
    argv = ["build", "--src", o.src, "--out", o.out]
    for flag in ("only", "manifest", "sign"):
        val = getattr(o, flag, "")
        if val:
            argv += ["--" + flag.replace("_", "-"), val]
    argv += ["--max-total", str(o.max_total),
             "--max-per-source", str(o.max_per_source),
             "--format", o.format]
    if o.offline:
        argv.append("--offline")
    return dbsources.main(argv)


def main(argv):
    p = argparse.ArgumentParser(prog="dbstore", add_help=True,
                                description="shav: хранилище сигнатур (SQLite)")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("version")
    for name in ("info", "count", "vacuum"):
        sp = sub.add_parser(name)
        sp.add_argument("db")
    sp = sub.add_parser("stats"); sp.add_argument("db"); sp.add_argument("--json", action="store_true")
    sp = sub.add_parser("verify"); sp.add_argument("db")
    sp = sub.add_parser("dedup"); sp.add_argument("db")
    sp = sub.add_parser("add")
    sp.add_argument("db"); sp.add_argument("kind"); sp.add_argument("value")
    sp.add_argument("name"); sp.add_argument("severity"); sp.add_argument("--source", default="manual")
    sp = sub.add_parser("migrate")
    sp.add_argument("text"); sp.add_argument("db")
    sp = sub.add_parser("export-text")
    sp.add_argument("db"); sp.add_argument("--out", default="")
    sp = sub.add_parser("delta")
    sp.add_argument("old"); sp.add_argument("new"); sp.add_argument("out")
    sp = sub.add_parser("apply")
    sp.add_argument("base"); sp.add_argument("delta"); sp.add_argument("out")
    sp = sub.add_parser("text-view")
    sp.add_argument("db"); sp.add_argument("--dir", default="")
    sp = sub.add_parser("build")
    sp.add_argument("--src", default=".dbsrc"); sp.add_argument("--out", default="")
    sp.add_argument("--only", default=""); sp.add_argument("--manifest", default="")
    sp.add_argument("--sign", default=""); sp.add_argument("--format", default="sqlite")
    sp.add_argument("--max-total", type=int, default=200000)
    sp.add_argument("--max-per-source", type=int, default=60000)
    sp.add_argument("--offline", action="store_true")
    o = p.parse_args(argv)
    if not o.cmd:
        p.print_help()
        return 2
    if o.cmd == "version":
        print(f"shav-dbstore {STORE_VERSION} (shav {SHAV_VERSION})")
        return 0
    if o.cmd == "text-view":
        out = o.dir or os.path.join(os.path.dirname(os.path.abspath(o.db)), ".view")
        print(text_view(o.db, out))
        return 0
    table = {"info": cmd_info, "stats": cmd_stats, "verify": cmd_verify,
             "count": cmd_count, "add": cmd_add, "migrate": cmd_migrate,
             "export-text": cmd_export_text, "dedup": cmd_dedup,
             "delta": cmd_delta, "apply": cmd_apply, "vacuum": cmd_vacuum,
             "build": cmd_build}
    return table[o.cmd](o)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1:]))
