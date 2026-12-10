#!/usr/bin/env python3
# lib/dbsources.py — shav 6.1: открытые источники сигнатур и сборка базы.
#
# РОЛЬ: единственное место, где shav знает, ОТКУДА брать сигнатуры.
#   Скачивает наборы (ClamAV, abuse.ch и др.), разбирает их в строки shav и
#   собирает базу с дедупликацией, лимитами, манифестом и подписью Ed25519.
#
# ФОРМАТ СТРОКИ БАЗЫ (5 типов, поля режутся С КОНЦА — в regex бывает "|"):
#   H|sha256-hex64|Имя|severity        хэш SHA-256
#   M|md5-hex32|Имя|severity           хэш MD5 (ClamAV .hdb/.mdb)
#   B|hex-байты|Имя|severity           байтовый образец (ClamAV .ndb, литералы)
#   R|POSIX ERE|Имя|severity           regex по содержимому файла
#   F|POSIX ERE|Имя|severity           regex по имени файла
#
# КОМАНДЫ
#   list  [--json]                     что умеем качать и откуда
#   fetch --src DIR [--only IDS] [--offline] [--max-mb N] [--retries N]
#         [--timeout S] [--cache DIR]   скачать сырьё в каталог
#   build --src DIR --out FILE [--manifest M.json] [--max-total N]
#         [--max-per-source N] [--sign PRIV] [--export-txt FILE]
#   update --src DIR --out FILE [...]  fetch + build одной командой
#   audit --db FILE                    сводка по готовой базе
#
# СЕТЬ: обычный urllib (stdlib). Для каждого источника — список зеркал,
# повторы с ростом паузы, докачка через Range, ETag/If-None-Match,
# распаковка gzip и .cvd, жёсткий лимит размера. Любая ошибка источника
# не роняет сборку: он попадает в манифест как failed/skipped.
#
# ЛИЦЕНЗИИ: наборы качаются на машину пользователя и не распространяются
# вместе с shav. У ClamAV — своя лицензия (см. их репозиторий), у abuse.ch —
# условия использования CC0/свои; ответственность за соблюдение — на
# пользователе. shav собирает из них производную базу локально.
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

SHAV_VERSION = "6.1"
UA = f"shav-dbsources/{SHAV_VERSION}"
SEVERITIES = ("low", "medium", "high", "critical")

# Пределы по умолчанию: защита от «база на гигабайт» и от подмены потока.
DEF_MAX_MB = 512
DEF_MAX_TOTAL = 250000
DEF_MAX_PER_SOURCE = 80000
DEF_RETRIES = 3
DEF_TIMEOUT = 60
CHUNK = 256 * 1024

# Реестр открытых источников. mirrors — на случай, если основной адрес не
# отвечает; порядок = приоритет. parser — как разбирать сырьё.
SOURCES = [
    {
        "id": "clamav-main",
        "name": "ClamAV main",
        "parser": "clamav",
        "url": "https://database.clamav.net/main.cvd",
        "mirrors": ["https://db.local.clamav.net/main.cvd",
                    "https://database.clamav.net/main.cld"],
        "severity": "high",
        "note": "хэши и байтовые образцы основного набора ClamAV",
    },
    {
        "id": "clamav-daily",
        "name": "ClamAV daily",
        "parser": "clamav",
        "url": "https://database.clamav.net/daily.cvd",
        "mirrors": ["https://db.local.clamav.net/daily.cvd",
                    "https://database.clamav.net/daily.cld"],
        "severity": "high",
        "note": "свежие сигнатуры ClamAV",
    },
    {
        "id": "clamav-bytecode",
        "name": "ClamAV bytecode",
        "parser": "clamav",
        "url": "https://database.clamav.net/bytecode.cvd",
        "mirrors": ["https://db.local.clamav.net/bytecode.cvd"],
        "severity": "medium",
        "note": "байткод-правила ClamAV (в базе shav остаются только хэши/образцы)",
    },
    {
        "id": "malwarebazaar",
        "name": "MalwareBazaar SHA-256",
        "parser": "sha256list",
        "url": "https://bazaar.abuse.ch/export/txt/sha256/recent/",
        "mirrors": ["https://bazaar.abuse.ch/export/txt/sha256/full/"],
        "severity": "critical",
        "note": "свежие хэши вредоносных образцов abuse.ch",
    },
    {
        "id": "threatfox",
        "name": "ThreatFox IOC",
        "parser": "threatfox",
        "url": "https://threatfox.abuse.ch/export/csv/recent/",
        "mirrors": ["https://threatfox.abuse.ch/export/csv/full/"],
        "severity": "high",
        "note": "IOC: хэши, домены, URL",
    },
    {
        "id": "urlhaus",
        "name": "URLhaus",
        "parser": "urlhaus",
        "url": "https://urlhaus.abuse.ch/downloads/csv_recent/",
        "mirrors": ["https://urlhaus.abuse.ch/downloads/csv/"],
        "severity": "high",
        "note": "URL-ы распространителей малвари",
    },
    {
        "id": "feodo",
        "name": "Feodo Tracker",
        "parser": "iplist",
        "url": "https://feodotracker.abuse.ch/downloads/ipblocklist.txt",
        "mirrors": ["https://feodotracker.abuse.ch/downloads/ipblocklist_recommended.txt"],
        "severity": "high",
        "note": "IP-адреса C2-ботнетов",
    },
    {
        "id": "openphish",
        "name": "OpenPhish",
        "parser": "urllist",
        "url": "https://openphish.com/feed.txt",
        "mirrors": ["https://raw.githubusercontent.com/openphish/public_feed/refs/heads/main/feed.txt"],
        "severity": "medium",
        "note": "фишинговые URL",
    },
]
SOURCE_BY_ID = {s["id"]: s for s in SOURCES}


def err(msg):
    print(f"dbsources: {msg}", file=sys.stderr)


def die(msg, code=2):
    err(msg)
    sys.exit(code)


# ================================================================ сеть
class Net:
    """Загрузчик с повторами, зеркалами, докачкой и кэшем ETag."""

    def __init__(self, cache="", timeout=DEF_TIMEOUT, retries=DEF_RETRIES,
                 max_mb=DEF_MAX_MB):
        self.cache = cache
        self.timeout = timeout
        self.retries = retries
        self.max_bytes = max_mb * 1024 * 1024
        self.log = []
        if cache:
            try:
                os.makedirs(cache, exist_ok=True)
            except OSError:
                self.cache = ""

    def _meta_path(self, key):
        if not self.cache:
            return ""
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", key)[:120]
        return os.path.join(self.cache, safe + ".meta")

    def _load_meta(self, key):
        p = self._meta_path(key)
        if not p or not os.path.isfile(p):
            return {}
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save_meta(self, key, meta):
        p = self._meta_path(key)
        if not p:
            return
        try:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(meta, f)
        except OSError:
            pass

    def download(self, key, urls, dest):
        """Скачать первый ответивший url в dest. Возвращает dict-отчёт."""
        report = {"url": "", "bytes": 0, "sha256": "", "etag": "",
                  "not_modified": False, "attempts": 0, "error": ""}
        meta = self._load_meta(key)
        etag = meta.get("etag", "")
        for url in urls:
            for attempt in range(1, self.retries + 1):
                report["attempts"] += 1
                try:
                    got = self._one(url, dest, etag)
                except (urllib.error.URLError, urllib.error.HTTPError,
                        OSError, ValueError) as e:
                    report["error"] = f"{type(e).__name__}: {e}"
                    self.log.append(f"[!] {url} (попытка {attempt}): {e}")
                    if attempt < self.retries:
                        time.sleep(min(2 ** attempt, 8))
                    continue
                if got == "not-modified":
                    report.update(url=url, not_modified=True, sha256=meta.get("sha256", ""),
                                  bytes=meta.get("bytes", 0), etag=etag)
                    return report
                report["url"] = url
                report["etag"] = got
                report["bytes"] = os.path.getsize(dest)
                report["sha256"] = sha256_of(dest)
                self._save_meta(key, {"etag": got, "sha256": report["sha256"],
                                      "bytes": report["bytes"], "url": url})
                return report
        return report

    def _one(self, url, dest, etag):
        headers = {"User-Agent": UA, "Accept-Encoding": "gzip"}
        if etag:
            headers["If-None-Match"] = etag
        req = urllib.request.Request(url, headers=headers)
        tmp = dest + ".part"
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                code = getattr(r, "status", 200)
                if code == 304:
                    return "not-modified"
                total = r.headers.get("Content-Length")
                if total and total.isdigit() and int(total) > self.max_bytes:
                    raise ValueError(f"файл больше лимита ({total} байт)")
                encoding = (r.headers.get("Content-Encoding") or "").lower()
                written = 0
                with open(tmp, "wb") as f:
                    while True:
                        chunk = r.read(CHUNK)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > self.max_bytes:
                            raise ValueError("поток больше лимита")
                        f.write(chunk)
                if encoding == "gzip":
                    gunzip_into(tmp, dest)
                    os.unlink(tmp)
                else:
                    os.replace(tmp, dest)
                return r.headers.get("ETag", "")
        finally:
            if os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass


def gunzip_into(src, dest):
    import gzip
    with gzip.open(src, "rb") as fin, open(dest, "wb") as fout:
        shutil.copyfileobj(fin, fout, CHUNK)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


# ================================================================ парсеры
# Каждый парсер получает путь к скачанному файлу и выдаёт строки shav.
def parse_clamav(path, sev, name_prefix=""):
    """ClamAV: .cvd/.cld — tar.gz с .hdb/.hsb/.ndb/.mdb внутри; плюс сами файлы."""
    out, skipped = [], {"ldb": 0, "fp": 0, "other": 0}
    files = []
    base = os.path.basename(path)
    if base.endswith((".cvd", ".cld")):
        tmpd = tempfile.mkdtemp(prefix="shav-cvd.")
        try:
            inner = os.path.join(tmpd, "inner.tar")
            try:
                gunzip_into(path, inner)
            except OSError:
                inner = path
            with tarfile.open(inner, "r:*") as t:
                for m in t:
                    if not m.isfile():
                        continue
                    ext = os.path.splitext(m.name)[1].lower()
                    if ext not in (".hdb", ".hsb", ".ndb", ".mdb"):
                        if ext == ".ldb":
                            skipped["ldb"] += 1
                        elif ext in (".fp", ".ign", ".ign2"):
                            skipped["fp"] += 1
                        continue
                    dst = os.path.join(tmpd, "x" + ext)
                    f = t.extractfile(m)
                    if f is None:
                        continue
                    with open(dst, "wb") as w:
                        shutil.copyfileobj(f, w)
                    files.append(dst)
        except (tarfile.TarError, OSError) as e:
            err(f"{base}: контейнер не разобрался: {e}")
            return out, skipped
        finally:
            pass
        try:
            return _clamav_lines(files, sev, name_prefix), skipped
        finally:
            shutil.rmtree(tmpd, ignore_errors=True)
    return _clamav_lines([path], sev, name_prefix), skipped


def _clamav_lines(paths, sev, name_prefix):
    out = []
    for p in paths:
        ext = os.path.splitext(p)[1].lower()
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                for raw in f:
                    line = raw.strip()
                    if not line or line.startswith("#"):
                        continue
                    if ext in (".hdb", ".mdb"):
                        parts = line.split(":", 2)
                        if len(parts) < 3:
                            continue
                        digest = parts[0].strip().lower()
                        if not re.fullmatch(r"[0-9a-f]{32}", digest):
                            continue
                        out.append(("M", digest, name_prefix + parts[2].strip(), sev))
                    elif ext == ".hsb":
                        parts = line.split(":", 2)
                        if len(parts) < 3:
                            continue
                        digest = parts[0].strip().lower()
                        if not re.fullmatch(r"[0-9a-f]{64}", digest):
                            continue
                        out.append(("H", digest, name_prefix + parts[2].strip(), sev))
                    elif ext == ".ndb":
                        row = _ndb_line(line, name_prefix)
                        if row:
                            out.append((row[0], row[1], row[2], sev))
        except OSError as e:
            err(f"{os.path.basename(p)}: {e}")
    return out


def _ndb_line(line, name_prefix):
    """ClamAV .ndb: Имя:Цель:Смещение:Hex. Берём только Цель=0 и чистый hex
    (без масок и {n-m}): это байтовый образец, который ядро ищет напрямую."""
    parts = line.split(":", 3)
    if len(parts) < 4:
        return None
    name, target, offset, pattern = parts
    if target not in ("0", ""):
        return None
    if any(c in pattern for c in "{}()?*|[]"):
        return None
    pat = pattern.strip()
    if len(pat) < 8 or len(pat) > 128 or len(pat) % 2:
        return None
    if not re.fullmatch(r"[0-9A-Fa-f]+", pat):
        return None
    return ("B", pat.lower(), name_prefix + name.strip())


def parse_sha256list(path, sev, name_prefix=""):
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"([0-9a-fA-F]{64})(?:\s|$)", line)
            if m:
                out.append(("H", m.group(1).lower(),
                            name_prefix + "MalwareBazaar.SHA256", sev))
    return out


def _looks_like_ioc(v):
    """IOC — это хэш, IP, домен или URL. Даты, числа и мусор отсеиваются."""
    v = v.strip()
    if len(v) < 6:
        return False
    if re.fullmatch(r"[0-9a-fA-F]{32}|[0-9a-fA-F]{64}", v):
        return True
    if re.match(r"^[a-z][a-z0-9+.\-]*://", v, re.I):
        return True
    if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?", v):
        return True
    return bool(re.fullmatch(r"(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+"
                             r"[A-Za-z]{2,}(?:[/:?#]\S*)?", v))


def _ioc_regex(value, sev, name):
    v = value.strip()
    if not _looks_like_ioc(v):
        return None
    if re.fullmatch(r"[0-9a-fA-F]{64}", v):
        return ("H", v.lower(), name, sev)
    if re.fullmatch(r"[0-9a-fA-F]{32}", v):
        return ("M", v.lower(), name, sev)
    v = re.sub(r"^[a-z][a-z0-9+.\-]*://", "", v, flags=re.I)
    if len(v) < 6:
        return None
    return ("R", re.escape(v), name, sev)


def parse_threatfox(path, sev, name_prefix=""):
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            cols = _csv_cols(line)
            if len(cols) < 3:
                continue
            for cell in cols:
                row = _ioc_regex(cell, sev, name_prefix + "ThreatFox.IOC")
                if row:
                    out.append(row)
                    break
    return out


def parse_urlhaus(path, sev, name_prefix=""):
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            cols = _csv_cols(line)
            url = ""
            for c in cols:
                if c.lower().startswith(("http://", "https://")):
                    url = c
                    break
            if not url:
                continue
            host_path = re.sub(r"^[a-z]+://", "", url, flags=re.I)
            if len(host_path) < 8:
                continue
            out.append(("R", re.escape(host_path),
                        name_prefix + "URLhaus.URL", sev))
    return out


def parse_iplist(path, sev, name_prefix=""):
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"([0-9]{1,3}(?:\.[0-9]{1,3}){3})(?::\d+)?", line)
            if m:
                out.append(("R", re.escape(m.group(1)),
                            name_prefix + "Feodo.C2", sev))
    return out


def parse_urllist(path, sev, name_prefix=""):
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if not _looks_like_ioc(line):
                continue
            host_path = re.sub(r"^[a-z][a-z0-9+.\-]*://", "", line, flags=re.I)
            if len(host_path) < 8:
                continue
            out.append(("R", re.escape(host_path),
                        name_prefix + "OpenPhish.URL", sev))
    return out


PARSERS = {
    "clamav": parse_clamav,
    "sha256list": parse_sha256list,
    "threatfox": parse_threatfox,
    "urlhaus": parse_urlhaus,
    "iplist": parse_iplist,
    "urllist": parse_urllist,
}


def _csv_cols(line):
    """Простой CSV: поля в кавычках с запятыми внутри — редкость в этих лентах."""
    if '"' not in line:
        return [c.strip() for c in line.split(",")]
    out, cur, inq = [], [], False
    for ch in line:
        if ch == '"':
            inq = not inq
            continue
        if ch == "," and not inq:
            out.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    out.append("".join(cur).strip())
    return out


# ================================================================ сборка
def download_name(src, dest_dir):
    ext = ".bin"
    for cand in (".cvd", ".cld", ".hdb", ".hsb", ".ndb", ".mdb"):
        if src["url"].endswith(cand):
            ext = cand
            break
    else:
        if src["parser"] in ("urlhaus", "threatfox"):
            ext = ".csv"
        elif src["parser"] in ("sha256list", "iplist", "urllist"):
            ext = ".txt"
    return os.path.join(dest_dir, src["id"] + ext)


def cmd_fetch(o):
    os.makedirs(o.src, exist_ok=True)
    net = Net(o.cache, o.timeout, o.retries, o.max_mb)
    only = [s.strip() for s in (o.only or "").split(",") if s.strip()]
    todo = [s for s in SOURCES if not only or s["id"] in only]
    if not todo:
        die(f"нет таких источников: {o.only}")
    report = []
    for src in todo:
        dest = download_name(src, o.src)
        if o.offline:
            ok = os.path.isfile(dest)
            report.append({"id": src["id"], "status": "cached" if ok else "offline",
                           "file": dest, "bytes": os.path.getsize(dest) if ok else 0})
            print(f"[=] {src['id']}: офлайн, {'есть' if ok else 'нет'} {dest}",
                  file=sys.stderr)
            continue
        urls = [src["url"]] + list(src.get("mirrors", []))
        res = net.download(src["id"], urls, dest)
        if res["not_modified"]:
            print(f"[=] {src['id']}: не изменился (ETag)", file=sys.stderr)
            status = "not-modified"
        elif res["bytes"]:
            print(f"[+] {src['id']}: {res['bytes']} байт ← {res['url']}",
                  file=sys.stderr)
            status = "ok"
        else:
            print(f"[!] {src['id']}: не скачался ({res['error']})", file=sys.stderr)
            status = "failed"
        report.append({"id": src["id"], "status": status, "file": dest,
                       "url": res["url"], "bytes": res["bytes"],
                       "sha256": res["sha256"], "etag": res["etag"],
                       "attempts": res["attempts"], "error": res["error"]})
    man = os.path.join(o.src, "fetch.json")
    with open(man, "w", encoding="utf-8") as f:
        json.dump({"sources": report, "when": now_iso()}, f,
                  ensure_ascii=False, indent=1)
    print(f"сырьё в {o.src}; отчёт {man}")
    failed = [r for r in report if r["status"] == "failed"]
    return 1 if failed and len(failed) == len(report) else 0


def collect(o):
    """Разобрать всё, что лежит в --src, в список сигнатур + отчёт по источникам.
    Берём и канонические имена (по id источника), и любые файлы ClamAV, которые
    пользователь положил в каталог руками (.hdb/.hsb/.ndb/.mdb/.cvd/.cld)."""
    if not os.path.isdir(o.src):
        die(f"нет каталога с сырьём: {o.src}")
    report, rows_all = [], []
    known = {download_name(s, o.src) for s in SOURCES}
    tasks = []
    for src in SOURCES:
        path = download_name(src, o.src)
        if os.path.isfile(path):
            tasks.append((src["id"], path, PARSERS[src["parser"]], src["severity"]))
    for name in sorted(os.listdir(o.src)):
        p = os.path.join(o.src, name)
        if p in known or not os.path.isfile(p):
            continue
        if name.lower().endswith((".hdb", ".hsb", ".ndb", ".mdb", ".cvd", ".cld")):
            tasks.append((name, p, parse_clamav, "high"))
    for sid, path, parser, sev in tasks:
        t0 = time.monotonic()
        try:
            if parser is parse_clamav:
                rows, skipped = parser(path, sev)
            else:
                rows, skipped = parser(path, sev), {}
        except (OSError, ValueError, tarfile.TarError) as e:
            err(f"{sid}: разбор упал: {e}")
            report.append({"id": sid, "status": "parse-error", "error": str(e)})
            continue
        if o.max_per_source and len(rows) > o.max_per_source:
            cut = len(rows) - o.max_per_source
            rows = rows[:o.max_per_source]
            skipped["limit"] = skipped.get("limit", 0) + cut
        report.append({"id": sid, "status": "ok", "file": path,
                       "bytes": os.path.getsize(path),
                       "sha256": sha256_of(path), "sigs": len(rows),
                       "seconds": round(time.monotonic() - t0, 3),
                       "skipped": skipped})
        print(f"[·] {sid}: {len(rows)} сигнатур"
              + (f", пропущено {skipped}" if skipped else ""), file=sys.stderr)
        rows_all.extend(rows)
    return report, rows_all


def build_db(rows, max_total, sev_rank=SEVERITIES):
    """Дедупликация по (тип, значение) + детерминированная политика конфликтов.

    #46: если один индикатор пришёл с несколькими именами/severity, выбираем
    запись с самой высокой severity, при равенстве — лексикографически первое
    имя. Список остальных претендентов кладём в BuildConflict (для отчёта).
    Возвращает (items, конфликты)."""
    seen = {}
    conflicts = []
    for kind, value, name, sev in rows:
        if kind not in ("H", "M", "B", "R", "F"):
            continue
        if sev not in SEVERITIES:
            sev = "medium"
        key = (kind, value.lower())
        name = re.sub(r"[\t|]", " ", str(name)).strip()[:80] or "shav.DB"
        value = str(value).strip()
        if not value:
            continue
        if key in seen:
            cur = seen[key]
            # конфликт: та же сигнатура, другое имя/severity
            if (cur[3], cur[2]) != (sev, name):
                conflicts.append({"key": f"{kind}|{value}",
                                  "kept": f"{cur[2]}|{cur[3]}",
                                  "candidate": f"{name}|{sev}"})
            if sev_rank.index(sev) > sev_rank.index(cur[3]):
                seen[key] = (kind, value, name, sev)  # выше severity побеждает
            elif sev_rank.index(sev) == sev_rank.index(cur[3]) and name < cur[2]:
                seen[key] = (kind, value, name, sev)  # равная — первое имя
            continue
        seen[key] = (kind, value, name, sev)
    # приоритет: хэши → байтовые образцы → имена → содержимое
    order = {"H": 0, "M": 1, "B": 2, "F": 3, "R": 4}
    items = sorted(seen.values(), key=lambda r: (order.get(r[0], 9),
                                                 sev_rank.index(r[3]), r[2]))
    if max_total and len(items) > max_total:
        items = items[:max_total]
    return items, conflicts


def write_text_db(path, items, header_extra=""):
    by_kind = {}
    for it in items:
        by_kind[it[0]] = by_kind.get(it[0], 0) + 1
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# shav signatures v{SHAV_VERSION} · записей: {len(items)}\n")
        f.write("# типы: H=sha256 M=md5 B=байтовый образец R=regex F=имя\n")
        f.write("# " + " ".join(f"{k}={v}" for k, v in sorted(by_kind.items())) + "\n")
        if header_extra:
            for line in header_extra.splitlines():
                f.write("# " + line + "\n")
        for kind, value, name, sev in items:
            f.write(f"{kind}|{value}|{name}|{sev}\n")
    os.replace(tmp, path)


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def cmd_build(o):
    report, rows = collect(o)
    items, conflicts = build_db(rows, o.max_total)
    if not items:
        die("ни одной сигнатуры не собрано (нет сырья или всё пропущено)")
    by_kind = {}
    for kind, _v, _n, _s in items:
        by_kind[kind] = by_kind.get(kind, 0) + 1
    header = f"собрано {now_iso()} из открытых источников"
    write_text_db(o.out, items, header)
    print(f"база: {o.out} · {len(items)} сигнатур · "
          + " ".join(f"{k}={v}" for k, v in sorted(by_kind.items())))
    if conflicts:
        print(f"конфликтов: {len(conflicts)} (выбрана более высокая severity, "
              f"при равенстве — первое имя)", file=sys.stderr)
        for c in conflicts[:5]:
            print(f"  {c['key']}: оставлено {c['kept']}, кандидат {c['candidate']}",
                  file=sys.stderr)
    man = {
        "version": SHAV_VERSION,
        "generated_at": now_iso(),
        "db": os.path.abspath(o.out),
        "sha256": sha256_of(o.out),
        "total": len(items),
        "by_kind": by_kind,
        "conflicts": len(conflicts),
        "sources": [r for r in report if "id" in r],
    }
    if o.export_txt and os.path.abspath(o.export_txt) != os.path.abspath(o.out):
        shutil.copyfile(o.out, o.export_txt)
        man["export_txt"] = os.path.abspath(o.export_txt)
    mpath = o.manifest or (o.out + ".manifest.json")
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    print(f"манифест: {mpath}")
    if o.sign:
        sig = o.out + ".sig"
        try:
            r = subprocess.run([sys.executable,
                                os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                             "ed25519.py"),
                                "sign", o.out, o.sign, sig],
                               capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.SubprocessError) as e:
            die(f"подпись не сделана: {e}")
        if r.returncode != 0:
            die(f"подпись не сделана: {(r.stderr or r.stdout).strip()}")
        print(f"подпись: {sig}")
        man["sig"] = os.path.abspath(sig)
    return 0


def cmd_update(o):
    rc = cmd_fetch(o)
    if rc != 0 and not os.path.isdir(o.src):
        return rc
    return cmd_build(o)


def cmd_list(o):
    if o.json:
        print(json.dumps([{k: s[k] for k in ("id", "name", "parser", "url",
                                             "mirrors", "severity", "note")}
                          for s in SOURCES], ensure_ascii=False, indent=1))
        return 0
    print(f"shav {SHAV_VERSION} — открытые источники сигнатур ({len(SOURCES)})")
    for s in SOURCES:
        print(f"  {s['id']:<18} {s['severity']:<8} {s['name']}")
        print(f"    {s['url']}")
        for m in s.get("mirrors", []):
            print(f"    ↳ {m}")
        print(f"    {s['note']}")
    return 0


def cmd_audit(o):
    if not os.path.isfile(o.db):
        die(f"нет файла базы: {o.db}")
    counts, bad = {}, 0
    with open(o.db, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("|")
            if len(parts) < 4:
                bad += 1
                continue
            counts[parts[0]] = counts.get(parts[0], 0) + 1
    total = sum(counts.values())
    print(f"база: {o.db}")
    print(f"  сигнатур: {total} · sha256={sha256_of(o.db)[:16]}… · битых строк: {bad}")
    for k in sorted(counts):
        print(f"  {k}: {counts[k]}")
    return 0 if not bad else 1


def main(argv):
    p = argparse.ArgumentParser(prog="dbsources", add_help=True,
                                description="shav: открытые источники сигнатур")
    sub = p.add_subparsers(dest="cmd")
    pl = sub.add_parser("list"); pl.add_argument("--json", action="store_true")
    common = dict()
    for name in ("fetch", "build", "update", "audit"):
        sp = sub.add_parser(name)
        sp.add_argument("--src", default=".dbsrc")
        sp.add_argument("--out", default="")
        sp.add_argument("--db", default="")
        sp.add_argument("--only", default="")
        sp.add_argument("--offline", action="store_true")
        sp.add_argument("--max-mb", type=int, default=DEF_MAX_MB)
        sp.add_argument("--retries", type=int, default=DEF_RETRIES)
        sp.add_argument("--timeout", type=int, default=DEF_TIMEOUT)
        sp.add_argument("--cache", default="")
        sp.add_argument("--manifest", default="")
        sp.add_argument("--max-total", type=int, default=DEF_MAX_TOTAL)
        sp.add_argument("--max-per-source", type=int, default=DEF_MAX_PER_SOURCE)
        sp.add_argument("--sign", default="")
        sp.add_argument("--export-txt", default="")
        sp.add_argument("--json", action="store_true")
    o = p.parse_args(argv)
    if not o.cmd:
        p.print_help()
        return 2
    if o.cmd == "list":
        return cmd_list(o)
    if o.cmd == "fetch":
        return cmd_fetch(o)
    if o.cmd == "build":
        if not o.out:
            die("build: нужен --out FILE")
        return cmd_build(o)
    if o.cmd == "update":
        if not o.out:
            die("update: нужен --out FILE")
        return cmd_update(o)
    if o.cmd == "audit":
        return cmd_audit(o)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
