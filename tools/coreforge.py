#!/usr/bin/env python3
# tools/coreforge.py — Конструктор ядер shav 4.3.1 («shav forge»).
#
# Что делает: собирает СВОЕ ядро скана на одном из трёх языков, встраивая
# только выбранные модули. Готовое ядро говорит тем же протоколом, что и
# штатные (PROG/SKIP/THREAT/DONE, коды 0/1/2), поэтому связка shav, отчёты
# --json, карантин и TUI работают с ним без изменений.
#
# Языки:
#   py  — Python 3 (stdlib): единственный с архивами, кэшем вердиктов,
#         сетью и автономным карантином; компилятор не нужен.
#   rs  — Rust: быстрый скан; генерация = копия проверенного ядра с нужными
#         модулями-константами, компиляция rustc.
#   cpp — C++17: компактный сканер; генерация из forge/templates/scan.cpp,
#         компиляция g++.
# Модули см. CATALOG ниже; часть — только для Python (langs).
#
# CLI:
#   coreforge.py                       — TUI (в терминале)
#   coreforge.py --lang py|rs|cpp --modules id,id --name ИМЯ \
#                --out ФАЙЛ [--build] [--test] [--set-default]
#   coreforge.py --list-modules
# Лицензия: MIT.
import curses
import os
import re
import subprocess
import sys
import tempfile
import time

VERSION = "4.3.1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LANGS = {
    "py":  ("Python 3 (stdlib)", "всё самое мощное: архивы, кэш, сеть, карантин"),
    "rs":  ("Rust (stdlib)",     "быстрый скан, нужен rustc"),
    "cpp": ("C++17",             "компактный сканер, нужен g++"),
}

# (id, описание, доступные языки)
CATALOG = [
    ("hash_scan",      "sha256-хэши из базы (H|)",              {"py", "rs", "cpp"}),
    ("regex_content",  "regex по содержимому (R|)",             {"py", "rs", "cpp"}),
    ("filename_regex", "regex по имени файла (F|)",             {"py", "rs", "cpp"}),
    ("progress",       "прогресс PROG и SKIP с причинами",      {"py", "rs", "cpp"}),
    ("selftest",       "самопроверка sha256/regex/базы",        {"py", "rs", "cpp"}),
    ("entropy",        "эвристика энтропии: упаковщики",        {"py", "rs", "cpp"}),
    ("elf_heuristic",  "ELF-сегменты W+X (инжекты)",            {"py", "rs", "cpp"}),
    ("dbl_ext",        "двойное расширение photo.jpg.exe",      {"py", "rs", "cpp"}),
    ("zip_scan",       "скан внутри ZIP-архивов",               {"py"}),
    ("tar_scan",       "скан внутри tar/tar.gz/tar.bz2",        {"py"}),
    ("verdict_cache",  "кэш вердиктов: неизменное не пересчёт",  {"py"}),
    ("net_update",     "сеть: обновление базы, зеркала, Ed25519", {"py"}),
    ("quarantine",     "автономный карантин (--quarantine)",    {"py"}),
]
DEFAULT_SEL = ["hash_scan", "regex_content", "filename_regex", "progress", "selftest"]
MOD_IDS = [m[0] for m in CATALOG]


def catalog_line(mid):
    for i, t, langs in CATALOG:
        if i == mid:
            return i, t, langs
    raise KeyError(mid)


# ================================================================ Python
# Шаблон py-ядра: функции включаются по MODS (множество выбранных модулей),
# генератор вставляет только код выбранных функций.
PY_HEAD = '''#!/usr/bin/env python3
# shav-forge: @@NAME@@ — своё ядро shav
# язык: python3 (stdlib) · модули: @@MODS@@
# сгенерировано tools/coreforge.py (shav @@VER@@, @@DATE@@)
# Протокол связки (не менять число таб-полей!):
#   PROG\\t<путь> | SKIP\\t<путь>\\t<причина> | THREAT\\t<путь>\\t<имя>\\t<sev>\\t<тип>\\t<детали>
#   DONE\\tscanned=N\\tskipped=M\\tthreats=K\\tseconds=T\\tcore=forge
# Коды: 0 чисто, 1 угрозы, 2 ошибка. Лицензия: MIT.
import hashlib
import os
@@EXTRA_IMPORTS@@
import re
import sys
import time

SHAV_VERSION = "@@VER@@"
MODS = frozenset(@@MODSET@@)
SEVERITIES = ("low", "medium", "high", "critical")
@@EXEC_SAFE@@
@@HEUR_FNS@@
@@DB_SECTION@@
def err(msg):
    print(f"shav: {msg}", file=sys.stderr)


def die(msg, code=2):
    err(msg)
    sys.exit(code)


def excluded(path, qu_dir):
    """Карантин не сканируем — иначе найдём сами себя."""
    q = qu_dir.rstrip("/")
    if not q:
        return False
    try:
        return os.path.commonpath([os.path.abspath(path),
                                   os.path.abspath(q)]) == os.path.abspath(q)
    except ValueError:
        return False


def emit_threat(path, name, sev, typ, detail):
    path = str(path).replace("\\t", " ").replace("\\n", " ")
    detail = str(detail).replace("\\t", " ").replace("\\n", " ")
    print(f"THREAT\\t{path}\\t{name}\\t{sev}\\t{typ}\\t{detail}")


class Stats:
    def __init__(self):
        self.scanned = 0
        self.skipped = 0
        self.threats = 0


@@SHA_FN@@@@CACHE_FNS@@@@QUAR_FN@@@@ARCHIVE_FNS@@
def scan_file(path, db, o, st):
    """Один файл. Максимум один PROG; находки THREAT-ами; SKIP — с причиной."""
    if "progress" in MODS:
        if o.progress:
            print(f"PROG\\t{path}")
    if excluded(path, o.qu_dir):
        return
    try:
        md = os.stat(path)
    except OSError:
        return
    if not os.path.isfile(path):
        return
    size = md.st_size
    if size > o.max_bytes:
        st.skipped += 1
        if "progress" in MODS and o.progress:
            print(f"SKIP\\t{path}\\tкрупный файл ({size} байт)")
        return
    if not os.access(path, os.R_OK):
        st.skipped += 1
        if "progress" in MODS and o.progress:
            print(f"SKIP\\t{path}\\tне читается")
        return
    ckey = None
    if "verdict_cache" in MODS and o.cache_path:
        ckey = o.cache_key(md)
        cached = o.cache_get(ckey)
        if cached is not None:
            st.scanned += 1
            for name, sev, typ, det in cached[1]:
                emit_threat(path, name, sev, typ, det)
            st.threats += len(cached[1])
            return
    st.scanned += 1
    findings = []
    hexd = "-"
    if "hash_scan" in MODS:
        hexd = sha256_file(path)
        if hexd is None:
            st.scanned -= 1
            st.skipped += 1
            if "progress" in MODS and o.progress:
                print(f"SKIP\\t{path}\\tне читается")
            return
        hit = db[0].get(hexd)
        if hit is not None:
            findings.append((hit[0], hit[1], "hash", hexd))
    if "regex_content" in MODS and db[1] and size > 0:
        try:
            with open(path, "rb") as f:
                text = f.read(min(o.regex_bytes, size)).decode("utf-8", "replace")
            for sig in db[1]:
                if sig.rx.search(text):
                    findings.append((sig.name, sig.sev, "content", "regex"))
        except OSError:
            pass
    if "filename_regex" in MODS and db[2]:
        base = os.path.basename(path)
        for sig in db[2]:
            if sig.rx.search(base):
                findings.append((sig.name, sig.sev, "name", "regex"))
    if not findings:
        # эвристики: только когда сигнатуры молчат (сигнатура важнее)
        if "dbl_ext" in MODS and is_double_ext(os.path.basename(path)):
            findings.append(("Heuristic.Double-Ext", "low", "heuristic", "двойное расширение"))
        if "elf_heuristic" in MODS and elf_wx(path) is True:
            findings.append(("Heuristic.ELF-WX", "medium", "heuristic", "сегмент W+X"))
        if "entropy" in MODS and size >= 4096:
            try:
                with open(path, "rb") as f:
                    head = f.read(min(256 * 1024, size))
                e = entropy_of(head)
                if e >= 7.5:
                    findings.append(("Heuristic.Packed", "medium", "heuristic", f"энтропия {e:.2f}"))
                elif e >= 7.2:
                    findings.append(("Heuristic.High-Entropy", "low", "heuristic", f"энтропия {e:.2f}"))
            except OSError:
                pass
    for name, sev, typ, det in findings:
        emit_threat(path, name, sev, typ, det)
    st.threats += len(findings)
    if findings and "quarantine" in MODS and o.quarantine:
        qmove(path, o)
    if ckey:
        o.cache_put(ckey, hexd, findings)
    if "zip_scan" in MODS and path.lower().endswith(".zip"):
        scan_zip(path, db, o, st)
    if "tar_scan" in MODS and path.lower().endswith(
            (".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
        scan_tar(path, db, o, st)


def iter_files(path):
    if os.path.isdir(path) and not os.path.islink(path):
        for root, _dirs, files in os.walk(path, followlinks=False):
            for fn in files:
                yield os.path.join(root, fn)
    else:
        yield path


class Options:
    def __init__(self):
        self.max_bytes = 200 * 1024 * 1024
        self.regex_bytes = 512 * 1024
        self.progress = False
        self.qu_dir = ""
        self.quarantine = False
        self.cache_path = ""
        self.dbsha = ""
        self._cache = None

    def cache_conn(self):
        import sqlite3
        if self._cache is None and self.cache_path:
            try:
                c = sqlite3.connect(self.cache_path, timeout=2)
                c.execute("CREATE TABLE IF NOT EXISTS vc ("
                          "key TEXT PRIMARY KEY, hash TEXT, findings TEXT, ts REAL)")
                self._cache = c
            except Exception:
                self._cache = None
        return self._cache

    def cache_key(self, md):
        return f"{md.st_dev}:{md.st_ino}:{md.st_size}:{md.st_mtime_ns}:{self.dbsha[:16]}"

    def cache_get(self, key):
        import json
        c = self.cache_conn()
        if not c:
            return None
        try:
            row = c.execute("SELECT hash, findings FROM vc WHERE key=?", (key,)).fetchone()
            return (row[0], json.loads(row[1])) if row else None
        except Exception:
            return None

    def cache_put(self, key, hexd, findings):
        import json
        c = self.cache_conn()
        if not c:
            return
        try:
            c.execute("INSERT OR REPLACE INTO vc VALUES (?,?,?,?)",
                      (key, hexd, json.dumps(findings), time.time()))
            c.commit()
        except Exception:
            pass


def run_scan(mode, args):
    o = Options()
    dbfile = None
    paths = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--db" and i + 1 < len(args):
            dbfile = args[i + 1]; i += 2
        elif a == "--quar-dir" and i + 1 < len(args):
            o.qu_dir = args[i + 1]; i += 2
        elif a == "--max-mb" and i + 1 < len(args):
            o.max_bytes = int(args[i + 1]) * 1024 * 1024; i += 2
        elif a == "--regex-kb" and i + 1 < len(args):
            o.regex_bytes = int(args[i + 1]) * 1024; i += 2
        elif a == "--progress":
            o.progress = True; i += 1
        elif a == "--cache" and "verdict_cache" in MODS and i + 1 < len(args):
            o.cache_path = args[i + 1]; i += 2
        elif a == "--quarantine" and "quarantine" in MODS:
            o.quarantine = True; i += 1
        elif a.startswith("--"):
            i += 1
        else:
            paths.append(a); i += 1
    if dbfile is None:
        die("не задана база: --db ФАЙЛ")
    if not paths:
        die("не задан путь сканирования")
    if mode == "check" and not os.path.exists(paths[0]):
        die(f"check: файла нет: {paths[0]}")
    if o.cache_path:
        import hashlib as _h
        o.dbsha = _h.sha256(open(dbfile, "rb").read(1 << 20)).hexdigest() \
            if os.path.isfile(dbfile) else "-"
    t0 = time.monotonic()
    db = load_db(dbfile)
    st = Stats()
    for p in paths:
        for fp in iter_files(p) if mode == "scan" else [p]:
            scan_file(fp, db, o, st)
    secs = time.monotonic() - t0
    print(f"DONE\\tscanned={st.scanned}\\tskipped={st.skipped}\\t"
          f"threats={st.threats}\\tseconds={secs:.4f}\\tcore=forge")
    sys.exit(1 if st.threats > 0 else 0)


def main(argv):
    if not argv:
        print("usage: ядро scan|check|selftest|version", file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "version":
        print(f"shav-forge @@NAME@@ {SHAV_VERSION} (py)")
        return 0
    if cmd in ("scan", "check"):
        run_scan(cmd, rest)
    if cmd == "selftest" and "selftest" in MODS:
        cmd_selftest(rest)
    if cmd == "net" and "net_update" in MODS and rest:
        if rest[0] == "update":
            return net_update(rest[1:])
        if rest[0] == "check":
            return net_check(rest[1:])
    print(f"shav-forge: неизвестная команда: {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''

PY_SHA = '''
def sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()

'''

PY_DB = '''
def posix_to_py(pat):
    """POSIX ERE -> Python re (классы [:...:], границы \\< \\>)."""
    import string
    repl = {"space": r"\\t\\n\\x0b\\f\\r ", "digit": "0-9", "xdigit": "0-9A-Fa-f",
            "alpha": "A-Za-z", "alnum": "0-9A-Za-z", "upper": "A-Z", "lower": "a-z",
            "blank": r"\\t ", "cntrl": r"\\x00-\\x1f\\x7f", "graph": r"\\x21-\\x7e",
            "print": r"\\x20-\\x7e", "punct": re.escape(string.punctuation)}
    pat = re.sub(r"\\[:([a-z]+):\\]", lambda m: repl.get(m.group(1), m.group(0)), pat)
    return pat.replace("\\\\<", "\\\\b").replace("\\\\>", "\\\\b")


class Sig:
    __slots__ = ("kind", "value", "name", "sev", "rx")

    def __init__(self, kind, value, name, sev):
        self.kind, self.value, self.name, self.sev = kind, value, name, sev
        self.rx = None
        if kind in ("R", "F"):
            try:
                self.rx = re.compile(posix_to_py(value), re.IGNORECASE | re.MULTILINE)
            except re.error:
                self.rx = None


def load_db(path):
    """Формат H|R|F|значение|Имя|severity — поля режем С КОНЦА (в regex бывает |)."""
    hashes, content, names = {}, [], []
    bad = 0
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for raw in f:
                line = raw.rstrip("\\n").rstrip("\\r")
                if not line or line.lstrip().startswith("#"):
                    continue
                parts = line.split("|")
                if len(parts) < 4 or parts[0] not in ("H", "R", "F"):
                    bad += 1
                    continue
                kind, sev, name = parts[0], parts[-1], parts[-2]
                value = "|".join(parts[1:-2])
                if sev not in SEVERITIES:
                    bad += 1
                    continue
                if kind == "H" and not re.fullmatch(r"[0-9a-fA-F]{64}", value):
                    bad += 1
                    continue
                sig = Sig(kind, value, name, sev)
                if kind in ("R", "F") and sig.rx is None:
                    bad += 1
                    continue
                if kind == "H":
                    hashes[value.lower()] = (name, sev)
                elif kind == "R":
                    content.append(sig)
                else:
                    names.append(sig)
    except OSError as e:
        die(f"база не читается: {path} ({e})")
    return hashes, content, names, bad

'''

PY_ENTROPY = '''
def entropy_of(data):
    """Энтропия Шеннона (0..8). Упаковщики дают >= 7.2."""
    import math
    if len(data) < 256:
        return 0.0
    hist = [0] * 256
    for b in data:
        hist[b] += 1
    n = len(data)
    h = 0.0
    for c in hist:
        if c:
            p = c / n
            h -= p * math.log2(p)
    return h

'''

PY_ELF = '''
def elf_wx(path):
    """True — у ELF есть PT_LOAD с W+X (упаковщик/инжект). None — не ELF."""
    try:
        with open(path, "rb") as f:
            head = f.read(1024 * 1024)
    except OSError:
        return None
    if len(head) < 52 or head[:4] != b"\\x7fELF":
        return None
    rd = lambda off, ln: int.from_bytes(head[off:off + ln], "little") \\
        if off + ln <= len(head) else None
    is64 = head[4] == 2
    if is64:
        phoff, phes, phnum = rd(0x20, 8), rd(0x36, 2), rd(0x38, 2)
    else:
        phoff, phes, phnum = rd(0x1C, 4), rd(0x2A, 2), rd(0x2C, 2)
    if not phoff or not phnum or phnum > 96 or not phes:
        return None
    for i in range(phnum):
        base = phoff + i * phes
        if rd(base, 4) != 1:
            continue
        flags = rd(base + (4 if is64 else 24), 4)
        if flags is not None and flags & 1 and flags & 2:
            return True
    return False

'''

PY_DBL_HEAD = '''EXEC_EXTS = {"exe", "scr", "com", "pif", "bat", "cmd", "js", "jse", "vbs", "vbe", "ps1"}
SAFE_EXTS = {"jpg", "jpeg", "png", "gif", "bmp", "webp", "pdf", "txt", "doc", "docx",
             "xls", "xlsx", "ppt", "pptx", "mp3", "mp4", "avi", "mkv"}

'''
PY_DBL = '''
def is_double_ext(name):
    parts = name.lower().split(".")
    if len(parts) < 3 or parts[-1] not in EXEC_EXTS:
        return False
    return any(p in SAFE_EXTS for p in parts[1:-1])

'''

PY_QUAR = '''
def qmove(path, o):
    """Автономный карантин: chmod 000 + перенос, строка QMOV для связки."""
    dst = os.path.join(o.qu_dir, f"{int(time.time())}-{os.path.basename(path)}")
    try:
        os.chmod(path, 0)
        os.replace(path, dst)
    except OSError:
        return
    print(f"QMOV\\t{path}\\t{dst}")

'''

PY_ZIP = '''
def scan_zip(path, db, o, st):
    """Хэш/regex по каждому члену ZIP; путь находки — zip://архив!член."""
    try:
        import zipfile
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                try:
                    with z.open(info) as f:
                        data = f.read(min(info.file_size, o.regex_bytes, 8 << 20))
                except Exception:
                    st.skipped += 1
                    continue
                st.scanned += 1
                label = f"zip://{path}!{info.filename}"
                if "hash_scan" in MODS:
                    hit = db[0].get(hashlib.sha256(data).hexdigest())
                    if hit is not None:
                        emit_threat(label, hit[0], hit[1], "zip", "hash")
                        st.threats += 1
                if data and "regex_content" in MODS:
                    text = data.decode("utf-8", "replace")
                    for sig in db[1]:
                        if sig.rx.search(text):
                            emit_threat(label, sig.name, sig.sev, "zip", "regex")
                            st.threats += 1
                if "filename_regex" in MODS:
                    mb = os.path.basename(info.filename)
                    for sig in db[2]:
                        if sig.rx.search(mb):
                            emit_threat(label, sig.name, sig.sev, "zip", "regex")
                            st.threats += 1
    except Exception:
        st.skipped += 1

'''

PY_TAR = '''
def scan_tar(path, db, o, st):
    """Хэш/regex по членам tar/tar.gz; путь — tar://архив!член."""
    try:
        import tarfile
        with tarfile.open(path, "r:*") as t:
            for m in t:
                if not m.isfile():
                    continue
                try:
                    f = t.extractfile(m)
                    data = f.read(min(m.size, o.regex_bytes, 8 << 20)) if f else b""
                except Exception:
                    st.skipped += 1
                    continue
                st.scanned += 1
                label = f"tar://{path}!{m.name}"
                if "hash_scan" in MODS:
                    hit = db[0].get(hashlib.sha256(data).hexdigest())
                    if hit is not None:
                        emit_threat(label, hit[0], hit[1], "tar", "hash")
                        st.threats += 1
                if data and "regex_content" in MODS:
                    text = data.decode("utf-8", "replace")
                    for sig in db[1]:
                        if sig.rx.search(text):
                            emit_threat(label, sig.name, sig.sev, "tar", "regex")
                            st.threats += 1
                if "filename_regex" in MODS:
                    mb = os.path.basename(m.name)
                    for sig in db[2]:
                        if sig.rx.search(mb):
                            emit_threat(label, sig.name, sig.sev, "tar", "regex")
                            st.threats += 1
    except Exception:
        st.skipped += 1

'''

PY_SELFTEST = '''
def cmd_selftest(args):
    dbfile = "db/signatures.db"
    i = 0
    while i < len(args):
        if args[i] == "--db" and i + 1 < len(args):
            dbfile = args[i + 1]; i += 2
        else:
            i += 1
    ok = True
    if hashlib.sha256(b"abc").hexdigest() != \\
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad":
        print("SELFTEST FAIL: sha256('abc')")
        ok = False
    _h, content, names, bad = load_db(dbfile)
    if bad:
        print(f"SELFTEST FAIL: {bad} битых строк в базе")
        ok = False
    eicar = "X5O!P%@AP[4\\\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    if content and not any(s.rx.search(eicar) for s in content):
        print("SELFTEST FAIL: EICAR не пойман")
        ok = False
    if not ok:
        sys.exit(1)
    print("SELFTEST RESULT OK")
    sys.exit(0)

'''


def generate_py(sel, name, out):
    mods = ", ".join(sorted(sel))
    heur = ""
    if "entropy" in sel:
        heur += PY_ENTROPY
    if "elf_heuristic" in sel:
        heur += PY_ELF
    if "dbl_ext" in sel:
        heur += PY_DBL_HEAD + PY_DBL
    need_db = bool({"hash_scan", "regex_content", "filename_regex"} & set(sel))
    text = (PY_HEAD.replace("@@NAME@@", name)
            .replace("@@VER@@", VERSION)
            .replace("@@DATE@@", time.strftime("%Y-%m-%d %H:%M"))
            .replace("@@MODS@@", mods)
            .replace("@@MODSET@@", repr(sorted(sel)))
            .replace("@@EXTRA_IMPORTS@@", "import string" if need_db else "")
            .replace("@@EXEC_SAFE@@", PY_DBL_HEAD if "dbl_ext" in sel else "")
            .replace("@@HEUR_FNS@@", heur)
            .replace("@@DB_SECTION@@", PY_DB if need_db else
                     "def load_db(path):\n    return {}, [], [], 0\n\n\n")
            .replace("@@SHA_FN@@", PY_SHA if {"hash_scan", "zip_scan", "tar_scan"} & set(sel) else "")
            .replace("@@CACHE_FNS@@", "")
            .replace("@@QUAR_FN@@", PY_QUAR if "quarantine" in sel else "")
            .replace("@@ARCHIVE_FNS@@",
                     (PY_ZIP if "zip_scan" in sel else "") + (PY_TAR if "tar_scan" in sel else "")))
    if "selftest" in sel:
        text = text.replace("def main(argv):", PY_SELFTEST + "def main(argv):")
    if "net_update" in sel:
        net = extract_net()
        if net is None:
            die("нет блока FORGE:NET в core-py/shav-core-py — модуль net_update недоступен")
        text = text.replace("def main(argv):", net + "def main(argv):")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(out, 0o755)


def extract_net():
    """Вырезать сетевой блок из штатного py-ядра по маркерам FORGE:NET."""
    src = None
    for p in (os.path.join(ROOT, "core-py", "shav-core-py"),
              os.path.join(ROOT, "core-py", "shav-core-py")):
        if os.path.isfile(p):
            src = p
            break
    if not src:
        return None
    text = open(src, encoding="utf-8").read()
    m = re.search(r"# ==== FORGE:NET-BEGIN.*?\n(.*?)# ==== FORGE:NET-END ===", text, re.S)
    return m.group(1) if m else None


# ================================================================ Rust / C++
RS_CONSTS = {m: f"pub const {m}: bool = " for m in
             ("MOD_HASH", "MOD_REGEX", "MOD_NAME", "MOD_PROGRESS",
              "MOD_SELFTEST", "MOD_ENTROPY", "MOD_ELF", "MOD_DBL")}
CPP_CONSTS = {m: f"static const bool {m} = " for m in
              ("MOD_HASH", "MOD_REGEX", "MOD_NAME", "MOD_PROGRESS",
               "MOD_ENTROPY", "MOD_ELF", "MOD_DBL")}
LANG_MODS = {"rs": ("MOD_HASH", "hash_scan"), "cpp": ("MOD_HASH", "hash_scan")}


def generate_flag(lang, sel, name, out):
    """rs/cpp: копия проверенного ядра, в котором Конструктор выставляет
    константы выбранных модулей (неиспрользуемые ветки отключены)."""
    tpath = {"rs": os.path.join(ROOT, "core-rs", "src", "main.rs"),
             "cpp": os.path.join(ROOT, "forge", "templates", "scan.cpp")}[lang]
    if not os.path.isfile(tpath):
        die(f"нет шаблона: {tpath}")
    s = open(tpath, encoding="utf-8").read()
    consts = RS_CONSTS if lang == "rs" else CPP_CONSTS
    flagmap = {"hash_scan": "MOD_HASH", "regex_content": "MOD_REGEX",
               "filename_regex": "MOD_NAME", "progress": "MOD_PROGRESS",
               "selftest": "MOD_SELFTEST", "entropy": "MOD_ENTROPY",
               "elf_heuristic": "MOD_ELF", "dbl_ext": "MOD_DBL"}
    n = 0
    for mid, const in flagmap.items():
        pat = consts.get(const)
        if pat is None or pat not in s:
            continue
        val = "true" if mid in sel else "false"
        s = re.sub(re.escape(pat) + r"(true|false);", pat + val + ";", s, count=1)
        n += 1
    if n == 0:
        die(f"в шаблоне {lang} нет констант модулей")
    head = (f"// ==== shav-forge: {name} ====\n"
            f"// язык: {LANGS[lang][0]}; модули: {', '.join(sorted(sel))}\n"
            f"// сгенерировано coreforge.py (shav {VERSION}); выключенные модули: "
            f"{', '.join(sorted(set(flagmap) - set(sel))) or 'нет'}\n"
            f"// протокол и коды возврата — как у штатных ядер shav\n")
    with open(out, "w", encoding="utf-8") as f:
        f.write(head + s)


# ================================================================ сборка/тест
def build(lang, src, out_bin):
    if lang == "py":
        os.chmod(src, 0o755)
        return src
    if lang == "rs":
        cmd = ["rustc", "-O", "--edition", "2021", "-C", "strip=symbols",
               "-o", out_bin, src]
    else:
        cmd = ["g++", "-O2", "-std=c++17", "-o", out_bin, src]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        die(f"сборка не удалась:\n{r.stderr[-3000:]}")
    return out_bin


def run_selftest(core, db):
    r = subprocess.run([core, "selftest", "--db", db],
                       capture_output=True, text=True, timeout=120)
    both = r.stdout + r.stderr
    if "отключён" in both:
        # модуль selftest не выбран при генерации — проверка не требуется
        return True, ["selftest: модуль не выбран — пропускаю"]
    ok = re.search(r"RESULT[ \t]OK", r.stdout) is not None
    return ok, r.stdout.strip().splitlines()[-1:] or [""]

def run_check(core, db, path):
    """Число угроз от готового ядра на одном файле (строка DONE threats=N)."""
    r = subprocess.run([core, "check", "--db", db, path],
                       capture_output=True, text=True, timeout=120)
    threats = 0
    for line in r.stdout.splitlines():
        if line.startswith("DONE") and "threats=" in line:
            for kv in line.split("\t"):
                if kv.startswith("threats="):
                    threats = int(kv.split("=")[1])
    return threats


def forge_test(core, db):
    """Самопроверка готового ядра: selftest + детект EICAR."""
    ok1, last1 = run_selftest(core, db)
    ok2, last2 = run_selftest(core, db)
    d = tempfile.mkdtemp(prefix="forge-test.")
    eicar = os.path.join(d, "e.com")
    with open(eicar, "w") as f:
        f.write("X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
    threats = run_check(core, db, eicar)
    print(f"  selftest: {'OK' if ok1 and ok2 else last1}")
    print(f"  EICAR: угроз {threats} (>=1 — {'ок' if threats >= 1 else 'ПРОВАЛ'})")
    return ok1 and ok2 and threats >= 1


def set_default(path):
    conf = os.environ.get("SHAV_CONF", os.path.expanduser("~/.config/shav/shav.conf"))
    val = f"custom:{os.path.abspath(path)}"
    try:
        lines = open(conf, encoding="utf-8").read().splitlines(True) \
            if os.path.isfile(conf) else []
    except OSError:
        lines = []
    out, done = [], False
    for ln in lines:
        if ln.startswith("engine_default="):
            out.append(f"engine_default={val}\n")
            done = True
        else:
            out.append(ln)
    if not done:
        out.append(f"\n# ядро по умолчанию (поставил Конструктор)\nengine_default={val}\n")
    with open(conf, "w", encoding="utf-8") as f:
        f.writelines(out)
    print(f"→ ядро по умолчанию: {val} ({conf})")


# ================================================================ CLI
def die(msg):
    print(f"coreforge: {msg}", file=sys.stderr)
    sys.exit(2)


def cli(argv):
    lang, sel, name = None, None, "my-core"
    out_path = ""
    do_build = do_test = do_set = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--lang" and i + 1 < len(argv):
            lang = argv[i + 1]; i += 2
        elif a == "--modules" and i + 1 < len(argv):
            sel = [m.strip() for m in argv[i + 1].split(",") if m.strip()]; i += 2
        elif a == "--name" and i + 1 < len(argv):
            name = argv[i + 1]; i += 2
        elif a == "--out" and i + 1 < len(argv):
            out_path = argv[i + 1]; i += 2
        elif a == "--build":
            do_build = True; i += 1
        elif a == "--test":
            do_test = True; i += 1
        elif a == "--set-default":
            do_set = True; i += 1
        elif a == "--list-modules":
            for mid, t, langs in CATALOG:
                mark = " ".join(sorted(langs))
                print(f"  {mid:16} {t}  [{mark}]")
            return 0
        else:
            die(f"неизвестный аргумент: {a} (см. шапку файла)")
    if lang not in LANGS:
        die("--lang py|rs|cpp")
    sel = sel or list(DEFAULT_SEL)
    for m in sel:
        if m not in MOD_IDS:
            die(f"неизвестный модуль: {m} (--list-modules)")
        if lang not in dict((c[0], c[2]) for c in CATALOG)[m]:
            die(f"модуль {m} недоступен для {lang} (только py)")
    ext = {"py": ".py", "rs": ".rs", "cpp": ".cpp"}[lang]
    src = out_path or os.path.join(".", name + ext)
    print(f"→ генерирую {lang}-ядро «{name}» → {src}")
    print(f"  модули: {', '.join(sel)}")
    if lang == "py":
        generate_py(sel, name, src)
    else:
        generate_flag(lang, sel, name, src)
    target = src
    if do_build:
        binp = os.path.splitext(src)[0] if lang != "py" else src
        print(f"→ собираю → {binp}")
        target = build(lang, src, binp)
    if do_test:
        db = os.path.join(ROOT, "db", "signatures.db")
        print("→ проверка готового ядра:")
        if not forge_test(target, db):
            die("проверка не пройдена")
        print("  ВСЁ ОК")
    if do_set:
        set_default(target)
    return 0


# ================================================================ TUI
def tui(stdscr):
    curses.curs_set(0)
    lang_i, sel, name_i = 0, set(DEFAULT_SEL), 0
    names = ["my-core", "fast-core", "net-core", "mini-core"]
    screen, row = 0, 0
    K = lambda: stdscr.getch()
    while True:
        stdscr.erase()
        h, w = stdscr.getmaxyx()
        def bar(t, hint):
            stdscr.attron(curses.A_REVERSE)
            stdscr.addnstr(0, 0, f" {t} ".ljust(w), w - 1)
            stdscr.addnstr(h - 1, 0, f" {hint} ".ljust(w), w - 1)
            stdscr.attroff(curses.A_REVERSE)
        if screen == 0:
            bar("Конструктор ядер · язык", "↑↓ выбрать · Enter далее · q выход")
            for i, (lid, (t, d)) in enumerate(LANGS.items()):
                mark = "►" if i == lang_i else " "
                extra = "  ← рекомендую" if lid == "py" else ""
                stdscr.addnstr(2 + i, 2, f"{mark} {t} — {d}{extra}", w - 4)
            stdscr.addnstr(7, 2, "Штатные ядра остаются на месте; своё — отдельный файл.", w - 4)
        elif screen == 1:
            lang = list(LANGS)[lang_i]
            bar(f"Модули · {LANGS[lang][0]}", "Space вкл/выкл · a всё · n ничего · Enter далее · q назад")
            items = [m for m in CATALOG if lang in m[2]]
            for i, (mid, t, _ls) in enumerate(items):
                mark = "[x]" if mid in sel else "[ ]"
                if i == row:
                    stdscr.attron(curses.A_REVERSE)
                stdscr.addnstr(2 + i, 2, f"{mark} {mid:16} {t}", w - 4)
                if i == row:
                    stdscr.attroff(curses.A_REVERSE)
        else:
            lang = list(LANGS)[lang_i]
            bar("Готово к сборке", "g сгенерировать · b +собрать · t +проверить · d ядро по умолчанию · q назад")
            stdscr.addnstr(2, 2, f"язык:   {LANGS[lang][0]}", w - 4)
            stdscr.addnstr(3, 2, f"модули: {', '.join(sorted(sel)) or 'нет'}", w - 4)
            stdscr.addnstr(4, 2, f"имя:    {names[name_i]}", w - 4)
            stdscr.addnstr(6, 2, "Enter/g — сгенерировать в текущий каталог", w - 4)
        stdscr.refresh()
        k = K()
        if k in (ord("q"), 27):
            if screen == 0:
                return 0
            screen, row = max(0, screen - 1), 0
        elif screen == 0 and k in (curses.KEY_DOWN, ord("j")):
            lang_i = min(lang_i + 1, len(LANGS) - 1)
        elif screen == 0 and k in (curses.KEY_UP, ord("k")):
            lang_i = max(lang_i - 1, 0)
        elif screen == 0 and k in (10, curses.KEY_ENTER, ord("g")):
            screen, row = 1, 0
        elif screen == 1:
            lang = list(LANGS)[lang_i]
            items = [m[0] for m in CATALOG if lang in m[2]]
            if k in (curses.KEY_DOWN, ord("j")):
                row = min(row + 1, len(items) - 1)
            elif k in (curses.KEY_UP, ord("k")):
                row = max(row - 1, 0)
            elif k == ord(" "):
                mid = items[row]
                sel ^= {mid}
            elif k == ord("a"):
                sel |= set(items)
            elif k == ord("n"):
                sel -= set(items)
            elif k in (10, curses.KEY_ENTER):
                screen = 2
        else:
            if k in (curses.KEY_DOWN, ord("j")):
                name_i = (name_i + 1) % len(names)
            elif k in (curses.KEY_UP, ord("k")):
                name_i = (name_i - 1) % len(names)
            elif k in (10, ord("g"), ord("b"), ord("t"), ord("d")):
                lang = list(LANGS)[lang_i]
                name = names[name_i]
                src = os.path.join(os.getcwd(), name + {"py": ".py", "rs": ".rs", "cpp": ".cpp"}[lang])
                try:
                    if lang == "py":
                        generate_py(sorted(sel), name, src)
                    else:
                        generate_flag(lang, sorted(sel), name, src)
                    msg = f"сгенерировано: {src}"
                    if k in (ord("b"), ord("t")):
                        target = build(lang, src, os.path.splitext(src)[0] if lang != "py" else src)
                        msg = f"собрано: {target}"
                    if k == ord("t"):
                        db = os.path.join(ROOT, "db", "signatures.db")
                        msg += " · " + ("тест ОК" if forge_test(target, db) else "ТЕСТ ПРОВАЛЕН")
                    if k == ord("d"):
                        set_default(target)
                        msg += " · назначено по умолчанию"
                    stdscr.addnstr(h - 3, 2, msg, w - 4)
                    stdscr.refresh()
                    stdscr.getch()
                except SystemExit as e:
                    stdscr.addnstr(h - 3, 2, f"ошибка: {e}", w - 4)
                    stdscr.refresh()
                    stdscr.getch()


def main():
    argv = sys.argv[1:]
    if not argv and sys.stdin.isatty() and sys.stdout.isatty():
        return curses.wrapper(tui) or 0
    if not argv:
        print("coreforge: запусти в терминале для TUI или передай --lang/--modules", file=sys.stderr)
        return 2
    return cli(argv)


if __name__ == "__main__":
    sys.exit(main())
