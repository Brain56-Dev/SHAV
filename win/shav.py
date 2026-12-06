#!/usr/bin/env python3
# shav.py — CLI shav для Windows (бета 4.5.1).
# Повторяет основные команды связки sh: scan, check, db, plugin, stats,
# doctor, version, selftest, net. Плагины sh-хуков не исполняются (нет sh),
# но каталог, метаданные и включение/выключение доступны.
# Ядро — тот же core-py/shav-core-py, меняется только обвязка путей и вывода.
import json
import os
import re
import shutil
import subprocess
import sys
import time

APP = os.path.dirname(os.path.abspath(__file__))
VERSION = "4.5.1"
CORE = os.path.join(APP, "core-py", "shav-core-py")
DBSTORE = os.path.join(APP, "lib", "dbstore.py")
DBSOURCES = os.path.join(APP, "lib", "dbsources.py")

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _env(name, default):
    return os.environ.get(name) or default


CONF = _env("SHAV_CONF", os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                                      "shav", "shav.conf"))
DBDIR = _env("SHAV_DB", os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                                     "shav", "db"))
STATE = _env("SHAV_STATE", os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                                        "shav", "state"))
DBFILE = os.path.join(DBDIR, "signatures.db")
QUAR = os.path.join(STATE, "quarantine")
LOGS = os.path.join(STATE, "logs")
PLUG_SYS = os.path.join(APP, "plugins")
PLUG_USER = _env("SHAV_PLUGINS", os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                                              "shav", "plugins"))
PLUG_STATE = os.path.join(STATE, "plugins")
API = 2

SEV_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


class Fail(Exception):
    def __init__(self, msg, code=2):
        self.msg = msg
        self.code = code


def mkdirs():
    for d in (os.path.dirname(CONF), DBDIR, QUAR, LOGS, PLUG_STATE):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass


def seed():
    if not os.path.exists(DBFILE):
        for src in (os.path.join(APP, "db", "signatures.db"),):
            if os.path.exists(src):
                try:
                    shutil.copyfile(src, DBFILE)
                except OSError:
                    pass
    if not os.path.exists(CONF):
        src = os.path.join(APP, "conf", "shav.conf")
        if os.path.exists(src):
            try:
                shutil.copyfile(src, CONF)
            except OSError:
                pass


def run(args, timeout=3600):
    try:
        p = subprocess.run([sys.executable, "-W", "ignore"] + args,
                           capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Fail("таймаут команды")
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    return p.returncode, out, err


def core(args, timeout=3600):
    if not os.path.exists(CORE):
        raise Fail("не найдено ядро: %s" % CORE)
    return run([CORE] + args, timeout=timeout)


def parse_kv(line, prefix):
    if not line.startswith(prefix):
        return {}
    out = {}
    for part in line.split("\t")[1:]:
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def scan_parse(argv):
    opts = {"json": False, "quar": False, "fail_on": None, "no_log": False}
    flags, paths = [], []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--json":
            opts["json"] = True
        elif a == "--quarantine":
            opts["quar"] = True
        elif a == "--no-log":
            opts["no_log"] = True
        elif a == "--fail-on":
            i += 1
            if i >= len(argv):
                raise Fail("--fail-on: нужно значение")
            opts["fail_on"] = argv[i]
        elif a.startswith("--fail-on="):
            opts["fail_on"] = a.split("=", 1)[1]
        elif a in ("--progress", "--heur", "--max-files", "--jobs", "--arch-depth",
                   "--max-mb", "--regex-kb", "--db", "--quar-dir", "--cache",
                   "--incremental"):
            flags.append(a)
            if a not in ("--progress",):
                i += 1
                if i >= len(argv):
                    raise Fail("%s: нужно значение" % a)
                flags.append(argv[i])
        elif a.startswith("-"):
            flags.append(a)
        else:
            paths.append(a)
        i += 1
    if opts["fail_on"] and opts["fail_on"] not in SEV_RANK:
        raise Fail("--fail-on: low|medium|high|critical")
    if not paths:
        paths = [os.path.expanduser("~")]
    return opts, flags, paths


def quarantine_move(path, name):
    os.makedirs(QUAR, exist_ok=True)
    base = os.path.basename(path).replace("\\", "_") or "file"
    qid = "%d-%s" % (int(time.time()), base)
    dst = os.path.join(QUAR, qid)
    while os.path.exists(dst):
        qid += "x"
        dst = os.path.join(QUAR, qid)
    try:
        shutil.move(path, dst)
    except OSError as e:
        print("shav: не удалось поместить в карантин: %s (%s)" % (path, e), file=sys.stderr)
        return ""
    try:
        os.chmod(dst, 0o444)
    except OSError:
        pass
    with open(os.path.join(QUAR, "manifest.db"), "a", encoding="utf-8") as f:
        f.write("%s|%s|%s|%s\n" % (qid, path, name,
                                   time.strftime("%Y-%m-%d %H:%M:%S")))
    print("карантин: %s -> %s" % (path, qid), file=sys.stderr)
    return qid


def cmd_scan(argv):
    opts, flags, paths = scan_parse(argv)
    rc, out, err = core(["scan", "--db", DBFILE, "--quar-dir", QUAR] + flags + paths)
    findings, qmap, summary = [], {}, {}
    for line in out.splitlines():
        parts = line.split("\t")
        if parts[0] == "THREAT" and len(parts) >= 6:
            findings.append({"path": parts[1], "name": parts[2], "severity": parts[3],
                             "type": parts[4], "detail": parts[5]})
        elif parts[0] == "DONE":
            summary = parse_kv(line, "DONE")
    if opts["quar"]:
        moved = set()
        for f in findings:
            if f["path"] in moved:
                continue
            qid = quarantine_move(f["path"], f["name"])
            if qid:
                qmap[f["path"]] = qid
                moved.add(f["path"])
    if opts["json"]:
        by = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        for f in findings:
            if f["severity"] in by:
                by[f["severity"]] += 1
        doc = {
            "tool": "shav", "version": VERSION,
            "core": summary.get("core", "py"),
            "paths": paths,
            "scanned": int(summary.get("scanned", 0) or 0),
            "skipped": int(summary.get("skipped", 0) or 0),
            "threats": len(findings),
            "quarantined": len(qmap),
            "seconds": float(summary.get("seconds", 0) or 0),
            "by_severity": by,
            "findings": [dict(f, **({"quarantine_id": qmap[f["path"]]} if f["path"] in qmap else {}))
                         for f in findings],
            "ok": not findings,
        }
        print(json.dumps(doc, ensure_ascii=False))
    else:
        sys.stdout.write(out)
        if err.strip():
            sys.stderr.write(err)
        if opts["quar"]:
            for p, qid in qmap.items():
                print("QMOV\t%s\t%s" % (p, qid))
    if not opts["no_log"]:
        try:
            os.makedirs(LOGS, exist_ok=True)
            with open(os.path.join(LOGS, "scan.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                    "scanned": len(findings), "threats": len(findings),
                                    "paths": paths}, ensure_ascii=False) + "\n")
        except OSError:
            pass
    if opts["fail_on"]:
        lim = SEV_RANK[opts["fail_on"]]
        if any(SEV_RANK.get(f["severity"], 0) >= lim for f in findings):
            return 3
    return 1 if findings else 0


def cmd_check(argv):
    json_out = "--json" in argv
    files = [a for a in argv if not a.startswith("-")]
    if not files:
        raise Fail("check: нужен файл")
    rc, out, err = core(["check", "--db", DBFILE, "--quar-dir", QUAR, files[0]])
    findings = []
    for line in out.splitlines():
        parts = line.split("\t")
        if parts[0] == "THREAT" and len(parts) >= 6:
            findings.append({"path": parts[1], "name": parts[2], "severity": parts[3],
                             "type": parts[4], "detail": parts[5]})
    if json_out:
        print(json.dumps({"tool": "shav", "version": VERSION, "findings": findings,
                          "ok": not findings}, ensure_ascii=False))
    else:
        for f in findings:
            print("THREAT\t{path}\t{name}\t{severity}\t{type}\t{detail}".format(**f))
        print("DONE\tfindings=%d" % len(findings))
    return 1 if findings else 0


def db_format():
    try:
        with open(DBFILE, "rb") as f:
            head = f.read(16)
    except OSError:
        return ""
    return "sqlite" if head.startswith(b"SQLite format 3") else "text"


def db_counts():
    fmt = db_format()
    if not fmt:
        return {"format": "", "total": 0, "by_kind": {}, "severity": {}}
    if fmt == "sqlite":
        rc, out, _err = run([DBSTORE, "stats", DBFILE, "--json"], timeout=120)
        if rc == 0:
            try:
                d = json.loads(out)
                d["format"] = "sqlite"
                return d
            except ValueError:
                pass
        return {"format": "sqlite", "total": 0, "by_kind": {}, "severity": {}}
    kinds = {"H": 0, "M": 0, "B": 0, "R": 0, "F": 0}
    sev = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    total = 0
    try:
        with open(DBFILE, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line or line.startswith("#"):
                    continue
                parts = line.split("|")
                if len(parts) < 4:
                    continue
                total += 1
                kinds[parts[0]] = kinds.get(parts[0], 0) + 1
                if parts[-1] in sev:
                    sev[parts[-1]] += 1
    except OSError:
        pass
    return {"format": "text", "total": total, "by_kind": kinds, "severity": sev}


def cmd_db(argv):
    if not argv:
        argv = ["info"]
    sub, rest = argv[0], argv[1:]
    known = {"info", "stats", "verify", "migrate", "export-text", "text-view",
             "dedup", "delta", "apply", "vacuum", "count", "add", "build"}
    if sub not in known:
        raise Fail("db: info | stats | verify | migrate | export-text | dedup | delta | vacuum | count")
    as_json = "--json" in rest
    if sub in ("info", "stats"):
        d = db_counts()
        if not d["format"]:
            raise Fail("база не найдена: %s" % DBFILE)
        if as_json:
            print(json.dumps({"tool": "shav", "db": DBFILE, "format": d["format"],
                              "total": d.get("total", 0),
                              "by_kind": d.get("by_kind", {}),
                              "severity": d.get("severity", {}),
                              "size": os.path.getsize(DBFILE)}, ensure_ascii=False))
            return 0
        print("[*] база: %s" % DBFILE)
        print("  формат: %s · размер: %d Б · записей: %d" %
              (d["format"], os.path.getsize(DBFILE), d.get("total", 0)))
        k = d.get("by_kind") or {}
        s = d.get("severity") or {}
        print("  по типам: H=%d M=%d B=%d R=%d F=%d" %
              (k.get("H", 0), k.get("M", 0), k.get("B", 0), k.get("R", 0), k.get("F", 0)))
        print("  severity: critical %d, high %d, medium %d, low %d" %
              (s.get("critical", 0), s.get("high", 0), s.get("medium", 0), s.get("low", 0)))
        return 0
    if sub == "verify" and db_format() == "text":
        bad = 0
        total = 0
        try:
            with open(DBFILE, encoding="utf-8", errors="replace") as f:
                for n, line in enumerate(f, 1):
                    line = line.rstrip("\n")
                    if not line or line.startswith("#"):
                        continue
                    total += 1
                    parts = line.split("|")
                    if len(parts) < 4 or parts[0] not in ("H", "M", "B", "R", "F") \
                       or parts[-1] not in SEV_RANK:
                        bad += 1
                        print("[!!] строка %d: формат" % n)
                        continue
                    if parts[0] == "H" and len(parts[1]) != 64:
                        bad += 1
                        print("[!!] строка %d: не hex64" % n)
                    if parts[0] == "M" and len(parts[1]) != 32:
                        bad += 1
                        print("[!!] строка %d: не md5" % n)
        except OSError as e:
            raise Fail("база не читается: %s" % e)
        print("[*] записей: %d, ошибок: %d" % (total, bad))
        return 1 if bad else 0
    if sub == "migrate":
        src = rest[0] if rest else DBFILE
        if db_format() == "sqlite" and src == DBFILE:
            print("уже SQLite: %s" % DBFILE)
            return 0
        tmp = DBFILE + ".new"
        if os.path.exists(tmp):
            os.remove(tmp)
        rc, out, err = run([DBSTORE, "migrate", src, tmp], timeout=600)
        if rc != 0:
            sys.stderr.write(err or out)
            if os.path.exists(tmp):
                os.remove(tmp)
            return rc
        try:
            shutil.copyfile(DBFILE, DBFILE + ".bak")
        except OSError:
            pass
        os.replace(tmp, DBFILE)
        print("база переведена в SQLite: %s (текстовая копия: .bak)" % DBFILE)
        return 0
    if sub == "add":
        if len(rest) < 4:
            raise Fail("db add: <тип> <значение> <имя> <severity>")
        argv2 = [DBSTORE, "add", DBFILE] + rest
    elif sub in ("delta", "apply"):
        argv2 = [DBSTORE, sub] + rest
        if len(rest) < 3:
            raise Fail("db %s: нужно три пути" % sub)
    elif sub == "build":
        argv2 = [DBSOURCES, "build"] + rest
    else:
        rest2 = list(rest)
        if not rest2 or rest2[0].startswith("-"):
            rest2 = [DBFILE] + rest2
        argv2 = [DBSTORE, sub] + rest2
    rc, out, err = run(argv2, timeout=3600)
    sys.stdout.write(out)
    if err.strip():
        sys.stderr.write(err)
    return rc


def plugin_dirs():
    return [("система", PLUG_SYS), ("пользователь", PLUG_USER)]


def plugin_meta(path, key):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line.startswith("#"):
                    break
                if line.startswith("# shav-plugin: " + key + "="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def plugin_disabled():
    p = os.path.join(PLUG_STATE, "disabled")
    try:
        with open(p, encoding="utf-8") as f:
            return set(x.strip() for x in f if x.strip())
    except OSError:
        return set()


def plugin_scan():
    dis = plugin_disabled()
    rows, seen = [], set()
    for src, d in plugin_dirs():
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if not name.endswith(".sh"):
                continue
            pid = name[:-3]
            if pid in seen:
                continue
            seen.add(pid)
            path = os.path.join(d, name)
            rows.append({
                "id": pid,
                "name": plugin_meta(path, "name") or pid,
                "version": plugin_meta(path, "version") or "0",
                "api": plugin_meta(path, "api") or "1",
                "tags": plugin_meta(path, "tags") or "-",
                "description": plugin_meta(path, "description") or "-",
                "enabled": pid not in dis,
                "source": src,
                "path": path,
            })
    return rows


def user_plugin_path(pid):
    for _src, d in plugin_dirs():
        p = os.path.join(d, pid + ".sh")
        if os.path.exists(p):
            return p
    return ""


def cmd_plugin(argv):
    sub = argv[0] if argv else "list"
    rest = argv[1:]
    rows = plugin_scan()
    if sub in ("list", "ls"):
        as_json = "--json" in rest
        tags = ""
        state = ""
        src = ""
        i = 0
        while i < len(rest):
            a = rest[i]
            if a == "--tags":
                tags = rest[i + 1] if i + 1 < len(rest) else ""
                i += 1
            elif a.startswith("--tags="):
                tags = a.split("=", 1)[1]
            elif a == "--enabled":
                state = "on"
            elif a == "--disabled":
                state = "off"
            elif a == "--user":
                src = "пользователь"
            elif a == "--system":
                src = "система"
            i += 1
        def keep(r):
            if tags and tags not in [t.strip() for t in r["tags"].split(",")]:
                return False
            if state == "on" and not r["enabled"]:
                return False
            if state == "off" and r["enabled"]:
                return False
            if src and r["source"] != src:
                return False
            return True
        rows = [r for r in rows if keep(r)]
        if as_json:
            print(json.dumps({"tool": "shav", "version": VERSION, "api": API,
                              "plugins": rows, "total": len(rows),
                              "enabled": sum(1 for r in rows if r["enabled"])},
                             ensure_ascii=False))
            return 0
        on = sum(1 for r in rows if r["enabled"])
        print("Плагины shav (API %d): %d · включено %d · выключено %d" %
              (API, len(rows), on, len(rows) - on))
        print("системные: %s" % PLUG_SYS)
        print("пользовательские: %s" % PLUG_USER)
        print()
        for r in rows:
            print("%s %s (api %s, %s, %s) — %s" % (r["id"], r["version"], r["api"],
                                                   "вкл" if r["enabled"] else "выкл",
                                                   r["source"], r["description"]))
        return 0
    if sub == "info":
        pid = rest[0] if rest else ""
        if not pid:
            raise Fail("plugin info: нужен id")
        path = user_plugin_path(pid)
        if not path:
            raise Fail("плагин не найден: %s" % pid)
        hooks = []
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if "shav_on " in line:
                        parts = line.split()
                        if len(parts) >= 3:
                            hooks.append(parts[1])
        except OSError:
            pass
        print("плагин:      %s" % pid)
        print("файл:        %s" % path)
        print("имя:         %s" % (plugin_meta(path, "name") or "-"))
        print("версия:      %s" % (plugin_meta(path, "version") or "-"))
        print("api:         %s" % (plugin_meta(path, "api") or "-"))
        print("теги:        %s" % (plugin_meta(path, "tags") or "-"))
        print("описание:    %s" % (plugin_meta(path, "description") or "-"))
        print("состояние:   %s" % ("выкл" if pid in plugin_disabled() else "вкл"))
        print("события:     %s" % " ".join(sorted(set(hooks))))
        return 0
    if sub == "new":
        pid = rest[0] if rest else ""
        if not pid:
            raise Fail("plugin new: нужен id")
        if not re.match(r"^[a-z][a-z0-9_]*$", pid):
            raise Fail("plugin new: id — латиница, цифры и _, начиная с буквы")
        if user_plugin_path(pid):
            raise Fail("плагин уже есть: %s" % pid)
        os.makedirs(PLUG_USER, exist_ok=True)
        path = os.path.join(PLUG_USER, pid + ".sh")
        tmpl = (
            "#!/bin/sh\n"
            "# shav-plugin: name=%s\n"
            "# shav-plugin: version=0.1\n"
            "# shav-plugin: api=2\n"
            "# shav-plugin: description=Мой плагин %s\n"
            "# shav-plugin: tags=example\n"
            "#\n"
            "# Заготовка плагина shav: docs/PLUGINS.md, wiki «Plugin-API».\n"
            "\n"
            "shav_plugin_%s_on_detect() {\n"
            "  shav_log %s \"находка: $2 в $1 ($3)\"\n"
            "}\n"
            "shav_on on_detect shav_plugin_%s_on_detect\n"
        ) % (pid, pid, pid, pid, pid)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(tmpl)
        print("создан: %s" % path)
        print("дальше: проверь метаданные в шапке и shav plugin info %s" % pid)
        return 0
    if sub == "path":
        for _src, d in plugin_dirs():
            print(d)
        return 0
    if sub == "doctor":
        bad = 0
        print("shav %s (Windows beta) — плагины (API %d)" % (VERSION, API))
        print("[ок] каталог: %s" % PLUG_SYS if os.path.isdir(PLUG_SYS)
              else "[!!] нет каталога: %s" % PLUG_SYS)
        if not os.path.isdir(PLUG_SYS):
            bad = 1
        print("[ок] пользовательские: %s" % PLUG_USER if os.path.isdir(PLUG_USER)
              else "[~~] пользовательский каталог не создан (не обязателен)")
        print("[ок] проиндексировано: %d" % len(rows))
        old = [r["id"] for r in rows if r["api"] not in ("2",)]
        print("[ок] все на API 2" if not old else "[~~] старый API: %s" % ", ".join(old))
        try:
            os.makedirs(PLUG_STATE, exist_ok=True)
            print("[ок] состояние: %s" % PLUG_STATE)
        except OSError:
            print("[!!] нет записи в %s" % PLUG_STATE)
            bad = 1
        print("итог: %s" % ("есть ошибки" if bad else "всё в порядке"))
        return 1 if bad else 0
    if sub in ("on", "off", "enable", "disable"):
        pid = rest[0] if rest else ""
        if not pid:
            raise Fail("plugin on|off: нужен id")
        if not user_plugin_path(pid):
            raise Fail("плагин не найден: %s" % pid)
        os.makedirs(PLUG_STATE, exist_ok=True)
        p = os.path.join(PLUG_STATE, "disabled")
        dis = plugin_disabled()
        want_on = sub in ("on", "enable")
        if want_on and pid in dis:
            dis.discard(pid)
            with open(p, "w", encoding="utf-8") as f:
                for x in sorted(dis):
                    f.write(x + "\n")
            print("включён: %s" % pid)
        elif not want_on and pid not in dis:
            dis.add(pid)
            with open(p, "w", encoding="utf-8") as f:
                for x in sorted(dis):
                    f.write(x + "\n")
            print("выключен: %s" % pid)
        else:
            print("уже %s: %s" % ("включён" if want_on else "выключен", pid))
        return 0
    raise Fail("plugin: list | info <id> | new <id> | on|off <id> | doctor | path")


def quar_read():
    man = os.path.join(QUAR, "manifest.db")
    rows = []
    if not os.path.exists(man):
        return rows
    try:
        with open(man, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line:
                    continue
                p = line.split("|", 3)
                if len(p) == 4:
                    rows.append(p)
    except OSError:
        pass
    return rows


def quar_write(rows):
    man = os.path.join(QUAR, "manifest.db")
    os.makedirs(QUAR, exist_ok=True)
    with open(man, "w", encoding="utf-8") as f:
        for qid, path, name, ts in rows:
            f.write("%s|%s|%s|%s\n" % (qid, path, name, ts))


def cmd_quarantine(argv):
    sub = argv[0] if argv else "list"
    rows = quar_read()
    if sub == "list":
        alive = [r for r in rows if os.path.exists(os.path.join(QUAR, r[0]))]
        if "--json" in argv:
            print(json.dumps({"tool": "shav", "version": VERSION, "dir": QUAR,
                              "total": len(alive),
                              "items": [{"id": r[0], "path": r[1], "name": r[2],
                                         "ts": r[3]} for r in alive],
                              "ok": True}, ensure_ascii=False))
            return 0
        if not alive:
            print("карантин пуст (%s)" % QUAR)
            return 0
        print("карантин: %d объектов (%s)" % (len(alive), QUAR))
        for qid, path, name, ts in alive:
            print("  %s  %s  %s  <- %s" % (ts, qid, name, path))
        stale = len(rows) - len(alive)
        if stale:
            print("  (устаревших записей: %d — файлов уже нет)" % stale)
        return 0
    if sub == "restore":
        want = [a for a in argv[1:] if not a.startswith("--")]
        if not want:
            raise Fail("quarantine restore <id|all>")
        if want[0] == "all":
            targets = list(rows)
        else:
            targets = [r for r in rows if r[0] == want[0]]
            if not targets:
                raise Fail("в карантине нет записи: %s" % want[0])
        rest = [r for r in rows if r not in targets]
        done = skipped = failed = 0
        for qid, path, name, ts in targets:
            src = os.path.join(QUAR, qid)
            if not os.path.exists(src):
                skipped += 1
                continue
            if os.path.exists(path):
                print("пропуск, файл уже на месте: %s" % path, file=sys.stderr)
                skipped += 1
                rest.append([qid, path, name, ts])
                continue
            try:
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                shutil.move(src, path)
                try:
                    os.chmod(path, 0o666)
                except OSError:
                    pass
                done += 1
            except OSError as e:
                print("ошибка: %s (%s)" % (path, e), file=sys.stderr)
                failed += 1
                rest.append([qid, path, name, ts])
        quar_write(rest)
        print("возвращено: %d, пропущено: %d, ошибок: %d" % (done, skipped, failed))
        return 0 if not failed else 1
    if sub == "purge":
        if "--yes" not in argv:
            raise Fail("quarantine purge --yes (удаление безвозвратно)")
        n = failed = 0
        for qid, path, name, ts in rows:
            p = os.path.join(QUAR, qid)
            try:
                if os.path.exists(p):
                    os.chmod(p, 0o666)
                    os.remove(p)
                    n += 1
            except OSError as e:
                print("ошибка: %s (%s)" % (qid, e), file=sys.stderr)
                failed += 1
        quar_write([])
        print("удалено из карантина: %d" % n)
        return 0 if not failed else 1
    raise Fail("quarantine: list | restore <id|all> | purge --yes")


def cmd_stats(argv):
    as_json = "--json" in argv
    counts = db_counts()
    qn = 0
    man = os.path.join(QUAR, "manifest.db")
    if os.path.exists(man):
        try:
            with open(man, encoding="utf-8", errors="replace") as f:
                qn = sum(1 for line in f if line.strip())
        except OSError:
            pass
    scans, last, threats = 0, "-", 0
    log = os.path.join(LOGS, "scan.jsonl")
    if os.path.exists(log):
        try:
            with open(log, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    scans += 1
                    try:
                        d = json.loads(line)
                        threats += int(d.get("threats") or 0)
                        last = d.get("ts") or last
                    except ValueError:
                        pass
        except OSError:
            pass
    total = int(counts.get("total") or 0)
    by = counts.get("by_kind") or {}
    sv = counts.get("severity") or {}
    if as_json:
        print(json.dumps({"tool": "shav", "version": VERSION,
                          "db": {"total": total, "hash": by.get("H", 0),
                                 "regex": by.get("R", 0), "name": by.get("F", 0),
                                 "severity": sv},
                          "quarantine": qn,
                          "log": {"scans": scans, "last": last, "threats": threats},
                          "ok": True}, ensure_ascii=False))
        return 0
    print("shav %s (Windows beta) — сводка" % VERSION)
    print("  база:      %d сигнатур (H %d, R %d, F %d)" %
          (total, by.get("H", 0), by.get("R", 0), by.get("F", 0)))
    print("  severity:  critical %d, high %d, medium %d, low %d" %
          (sv.get("critical", 0), sv.get("high", 0), sv.get("medium", 0), sv.get("low", 0)))
    print("  карантин:  %d объектов" % qn)
    print("  журнал:    %d сканов, последний %s, находок %d" % (scans, last, threats)
          if scans else "  журнал:    пусто (%s)" % log)
    return 0


def cmd_doctor(argv):
    ok = True
    print("shav %s — диагностика (Windows beta)" % VERSION)
    print("[ок] ядро Python: %s" % CORE if os.path.exists(CORE)
          else "[!!] нет ядра: %s" % CORE)
    ok = ok and os.path.exists(CORE)
    print("[ок] база: %s" % DBFILE if os.path.exists(DBFILE)
          else "[!!] база не найдена: %s" % DBFILE)
    ok = ok and os.path.exists(DBFILE)
    print("[ок] конфиг: %s" % CONF if os.path.exists(CONF)
          else "[~~] конфига нет — работают умолчания")
    print("[ок] плагинов: %d" % len(plugin_scan()))
    print("[~~] скан-хуки плагинов в Windows не исполняются (нужен sh)")
    print("[~~] TUI и GUI в Windows-бете недоступны")
    print("карантин: %s" % QUAR)
    print("журналы:  %s" % LOGS)
    print("итог: %s" % ("можно работать" if ok else "не хватает компонентов"))
    return 0 if ok else 1


def cmd_net(argv):
    if not argv:
        raise Fail("net: sources | doctor | update | check")
    sub = argv[0]
    if sub == "sources":
        rc, out, err = run([DBSOURCES, "list"] + argv[1:], timeout=600)
    elif sub == "doctor":
        rc, out, err = core(["net", "doctor"] + argv[1:], timeout=120)
    elif sub == "update":
        url = ""
        try:
            with open(CONF, encoding="utf-8") as f:
                for line in f:
                    if line.startswith("db_update_url="):
                        url = line.split("=", 1)[1].strip()
        except OSError:
            pass
        if not url:
            raise Fail("обновление выключено — задай db_update_url в %s" % CONF)
        rc, out, err = core(["net", "update", "--url", url, "--db", DBFILE] + argv[1:])
    elif sub == "check":
        rc, out, err = core(["net", "check"] + argv[1:], timeout=120)
    else:
        raise Fail("net: sources | doctor | update | check")
    sys.stdout.write(out)
    if err.strip():
        sys.stderr.write(err)
    return rc


# ------------------------------------------------------- журналы запусков (#10)
# <logs>\ДДММГГГГ-runN.log: один файл на запуск, как в Linux-связке.
_RUNLOG = {"path": None}


def conf_get(key, default=""):
    try:
        with open(CONF, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line.startswith(key + "="):
                    val = line.split("=", 1)[1]
                    return val if val else default
    except OSError:
        pass
    return default


def log_dir():
    d = os.environ.get("SHAV_LOGDIR") or conf_get("log_dir", "")
    return d or os.path.join(STATE, "logs")


def rlog(kind, text):
    path = _RUNLOG["path"]
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8", errors="replace") as f:
            f.write("%s %s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), kind, text))
    except OSError:
        pass


def runlog_prune(keep=None):
    d = log_dir()
    try:
        keep = int(keep if keep is not None else conf_get("log_keep", "50"))
    except (TypeError, ValueError):
        keep = 50
    if keep <= 0:
        return
    try:
        names = [n for n in os.listdir(d) if n.endswith(".log") and "-run" in n]
    except OSError:
        return
    try:
        names.sort(key=lambda n: os.path.getmtime(os.path.join(d, n)))
    except OSError:
        pass
    for name in names[:-keep]:
        path = os.path.join(d, name)
        if path != _RUNLOG["path"]:
            try:
                os.remove(path)
            except OSError:
                pass


def runlog_start(argv):
    if conf_get("log_enabled", "1") != "1":
        return
    # вложенный запуск (меню, GUI-скрипт уже открыли журнал) — дописываем в него
    inherited = os.environ.get("SHAV_RUNLOG") or ""
    if inherited and os.path.isdir(os.path.dirname(inherited) or "."):
        _RUNLOG["path"] = inherited
        rlog("start", "вложенный запуск: shav %s" % " ".join(argv))
        return
    d = log_dir()
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        return
    day = time.strftime("%d%m%Y")
    n = 1
    while os.path.exists(os.path.join(d, "%s-run%d.log" % (day, n))):
        n += 1
    path = os.path.join(d, "%s-run%d.log" % (day, n))
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("# shav %s · запуск %s-run%d · %s\n"
                    % (VERSION, day, n, time.strftime("%Y-%m-%dT%H:%M:%S")))
            f.write("# argv: shav %s\n" % " ".join(argv))
            f.write("# cwd: %s · pid: %s\n" % (os.getcwd(), os.getpid()))
    except OSError:
        return
    _RUNLOG["path"] = path
    os.environ["SHAV_RUNLOG"] = path
    rlog("start", "запуск shav %s" % " ".join(argv))
    runlog_prune()


def cmd_logs(argv):
    sub = argv[0] if argv else "list"
    rest = argv[1:]
    d = log_dir()
    files = []
    try:
        files = [os.path.join(d, n) for n in os.listdir(d) if n.endswith(".log") and "-run" in n]
    except OSError:
        pass
    files.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)
    if sub in ("path", "dir"):
        print(d)
        return 0
    if sub in ("list", "ls"):
        if not files:
            print("журналов пока нет: %s" % d)
            return 0
        limit = 20
        if rest:
            try:
                limit = max(1, int(rest[0]))
            except ValueError:
                limit = 20
        for path in files[:limit]:
            print("%8d  %s" % (os.path.getsize(path), os.path.basename(path)))
        return 0
    if sub in ("tail", "show"):
        n = 40
        name = ""
        if rest:
            try:
                n = int(rest[0])
                name = rest[1] if len(rest) > 1 else ""
            except ValueError:
                name = rest[0]
        target = name or (files[0] if files else "")
        if target and not os.path.isabs(target) and not os.path.exists(target):
            target = os.path.join(d, target)
        if not target or not os.path.exists(target):
            print("журналов пока нет: %s" % d, file=sys.stderr)
            return 1
        print("# %s" % target)
        try:
            with open(target, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError as e:
            print("shav: не прочитан журнал: %s" % e, file=sys.stderr)
            return 1
        for line in lines[-n:]:
            print(line)
        return 0
    if sub == "open":
        target = rest[0] if rest else (files[0] if files else "")
        if target and not os.path.isabs(target):
            target = os.path.join(d, target)
        if not target or not os.path.exists(target):
            print("журналов пока нет: %s" % d, file=sys.stderr)
            return 1
        print(target)
        if hasattr(os, "startfile"):
            try:
                os.startfile(target)  # noqa: S606 — открыть в блокноте
            except OSError:
                pass
        return 0
    if sub in ("clean", "prune"):
        keep = rest[0] if rest else None
        runlog_prune(keep)
        print("оставлено не больше %s файлов в %s" % (keep or conf_get("log_keep", "50"), d))
        return 0
    if sub in ("line", "add"):
        target = os.environ.get("SHAV_RUNLOG") or (files[0] if files else "")
        if not target:
            runlog_start(["logs", "line"])
            target = _RUNLOG["path"] or ""
        _RUNLOG["path"] = target or None
        rlog(rest[0] if rest else "info", rest[1] if len(rest) > 1 else "")
        return 0
    print("shav: logs: path | list [N] | tail [N] [файл] | open [файл] | clean [N]", file=sys.stderr)
    return 2


def main(argv):
    if argv and argv[0] != "logs":
        mkdirs()
        seed()
        runlog_start(argv)
        rlog("cmd", " ".join(argv))
        rc = _dispatch(argv)
        rlog("exit", "код %s" % rc)
        return rc
    return _dispatch(argv)


def usage():
    print("""shav %s — антивирус (Windows beta)

  shav scan <путь>... [--json] [--quarantine] [--fail-on SEV] [--progress]
  shav check <файл> [--json]
  shav db info | stats | verify | migrate | export-text | dedup | delta | vacuum | count
  shav plugin list [--json] [--tags T] [--enabled] [--user] | info <id> | on|off <id> | doctor | path
  shav quarantine list [--json] | restore <id|all> | purge --yes
  shav logs [path|list|tail|open|clean]            журналы запусков: ДДММГГГГ-runN.log
  shav stats [--json]
  shav net sources | doctor | update | check
  shav doctor
  shav selftest
  shav version

Пути: SHAV_CONF %%APPDATA%%\\shav\\shav.conf ·
      SHAV_DB %%LOCALAPPDATA%%\\shav\\db · SHAV_STATE %%LOCALAPPDATA%%\\shav\\state
Плагины: каталог и метаданные доступны, sh-хуки в Windows не исполняются.
""" % VERSION)


def _dispatch(argv):
    mkdirs()
    seed()
    if not argv:
        usage()
        return 0
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd in ("version", "--version", "-V"):
            rc, out, _ = core(["version"])
            print("shav %s (Windows beta)" % VERSION)
            for line in out.splitlines():
                print("  " + line)
            return 0
        if cmd in ("help", "-h", "--help"):
            usage()
            return 0
        if cmd == "scan":
            return cmd_scan(rest)
        if cmd == "check":
            return cmd_check(rest)
        if cmd == "db":
            return cmd_db(rest)
        if cmd == "plugin":
            return cmd_plugin(rest)
        if cmd == "quarantine":
            return cmd_quarantine(rest)
        if cmd == "logs":
            return cmd_logs(rest)
        if cmd == "stats":
            return cmd_stats(rest)
        if cmd == "doctor":
            return cmd_doctor(rest)
        if cmd == "net":
            return cmd_net(rest)
        if cmd == "selftest":
            rc, out, err = core(["selftest", "--db", DBFILE])
            sys.stdout.write(out)
            if err.strip():
                sys.stderr.write(err)
            return rc
        if cmd in ("tui", "gui"):
            print("shav: %s в Windows-бете недоступен (нужны curses/GTK)" % cmd, file=sys.stderr)
            return 2
        raise Fail("неизвестная команда: %s (shav help)" % cmd)
    except Fail as e:
        print("shav: %s" % e.msg, file=sys.stderr)
        return e.code
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
