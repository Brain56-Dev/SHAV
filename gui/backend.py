#!/usr/bin/env python3
# gui/backend.py — ЕДИНСТВЕННОЕ место связи GUI с бэкендом (6.1).
# Все страницы получают данные только через Backend.
# Связь: unix-socket shavd (JSON-протокол); при отсутствии демона — fallback subprocess.
import json
import os
import shutil
import socket
import subprocess
import threading
from pathlib import Path

from gi.repository import GLib

HOME = Path(os.path.expanduser("~"))


def _path_env(name: str, default: str) -> Path:
    return Path(os.environ.get(name) or default).expanduser()


CONF = _path_env("SHAV_CONF", "~/.config/shav/shav.conf")
DB_DIR = _path_env("SHAV_DB", "~/.local/share/shav/db")
DB_FILE = DB_DIR / "signatures.db"
STATE = _path_env("SHAV_STATE", "~/.local/state/shav")
LOGFILE = STATE / "logs" / "scan.jsonl"


def find_shav() -> str:
    env = os.environ.get("SHAV_BIN")
    if env and os.access(env, os.X_OK):
        return env
    local = Path(__file__).resolve().parent.parent / "shav"
    if os.access(str(local), os.X_OK):
        return str(local)
    return shutil.which("shav") or "shav"


def shavd_socket() -> str:
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%s" % os.getuid()
    return os.path.join(runtime, "shav.sock")


class Backend:
    """Единый доступ GUI к данным.

    Методы кэшируют ответ демона на ~500 мс, чтобы страницы
    (дашборд и камера) не дёргали сокет каждую миллисекунду.
    """

    def __init__(self):
        self._cache = {}
        self._lock = threading.Lock()
        # #137: ошибка чтения — не то же самое, что пустой список. Страница
        # спрашивает error("ключ") и показывает недоступность вместо нуля.
        self._errors = {}

    def _set_error(self, name, exc=None):
        if exc is None:
            self._errors.pop(name, None)
        else:
            self._errors[name] = str(exc) or type(exc).__name__

    def error(self, name):
        return self._errors.get(name, "")

    # ------------------------------------------------------------ протокол
    def _rpc(self, req, timeout=10):
        sk = shavd_socket()
        if not os.path.exists(sk):
            raise ConnectionError("shavd сокета нет")
        c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        c.settimeout(timeout)
        try:
            c.connect(sk)
            c.sendall((json.dumps(req) + "\n").encode("utf-8"))
            buf = b""
            while True:
                chunk = c.recv(65536)
                if not chunk:
                    break
                buf += chunk
                if b"\n" in buf:
                    break
            line = buf.decode("utf-8", "replace").strip().splitlines()[0]
            return json.loads(line)
        finally:
            c.close()

    def _cli(self, args, timeout=180, env=None):
        try:
            p = subprocess.run([find_shav()] + list(args), capture_output=True,
                               text=True, timeout=timeout, env=env)
            return p.returncode, p.stdout or "", p.stderr or ""
        except FileNotFoundError:
            return 2, "", "shav не найден"
        except subprocess.TimeoutExpired:
            return 2, "", "таймаут"

    def _call(self, proto_f, cli_args, timeout=180):
        """Сначала демон, при недоступности — CLI."""
        try:
            return ("proto", self._rpc(proto_f(), timeout=5))
        except Exception:
            return ("cli", self._cli(cli_args, timeout))

    # ------------------------------------------------------------ публичное API
    def daemon_running(self) -> bool:
        try:
            return bool(self._rpc({"cmd": "ping"}, timeout=2).get("ok"))
        except Exception:
            return False

    def stats(self):
        with self._lock:
            now = GLib.get_monotonic_time() // 1000
            cached = self._cache.get("stats")
            if cached and now - cached[0] < 500:
                return cached[1]
        # #142: отсутствие ответа и достоверный ноль — разные состояния.
        # Ответ помечается ok/source; при отказе обоих транспортов — ok False,
        # чтобы дашборд не показывал «угроз нет» вместо «данных нет».
        resp = None
        rpc_err = ""
        try:
            r = self._rpc({"cmd": "stats"}, timeout=5)
            if not isinstance(r, dict):
                raise ValueError("пустой ответ демона")
            if r.get("ok") is False:
                raise RuntimeError(r.get("error") or "демон вернул ошибку")
            resp = {"ok": True, "source": "daemon", "stats": r.get("stats") or {}}
        except Exception as e:  # noqa: BLE001 — причина уходит в UI
            rpc_err = str(e) or type(e).__name__
        if resp is None:
            try:
                rc, out, err = self._cli(["stats"])
            except Exception as e:  # noqa: BLE001
                rc, out, err = 2, "", str(e) or type(e).__name__
            parsed = self._parse_cli_stats(out) if rc == 0 else {}
            need = ("verdicts", "events", "files", "threats")
            if rc == 0 and any(k in parsed for k in need):
                resp = {"ok": True, "source": "cli", "stats": parsed}
            else:
                reason = (err.strip() or rpc_err or
                          "локальный запуск не вернул показатели")
                resp = {"ok": False, "source": "none", "stats": {},
                        "error": reason}
        with self._lock:
            self._cache["stats"] = (now, resp)
        return resp

    @staticmethod
    def _parse_cli_stats(out):
        d = {}
        for line in out.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                d[k.strip().lower().replace(" ", "_")] = v.strip()
        return d

    def events(self, limit=200):
        kind, data = self._call(lambda: {"cmd": "events", "limit": limit},
                                ["daemon", "rpc",
                                 json.dumps({"cmd": "events", "limit": limit})])
        if kind == "proto":
            return (data.get("events") or [])[::-1]
        return []

    def history(self, sha256):
        kind, data = self._call(lambda: {"cmd": "history", "sha256": sha256},
                                ["history", sha256])
        return data.get("history") if kind == "proto" else {}

    def run_async(self, fn, on_done):
        """#132: выполнить блокирующий вызов вне главного потока GTK.

        Страницы не должны замирать на RPC/CLI: результат приходит через
        GLib.idle_add, исключение передаётся объектом Exception."""
        def job():
            try:
                res = fn()
            except Exception as e:  # noqa: BLE001 — исключение уходит в UI
                res = e
            GLib.idle_add(on_done, res)
        threading.Thread(target=job, daemon=True).start()

    def scan(self, path, engine="py", cb=None):
        """Скан через демон (serve) или CLI. Результат — в callback(rc, report_dict).
        Нормализованный отчёт: один тип результата с фактическим движком,
        счётчиками, находками, списком ошибок и состоянием ошибки.
        rc — код скана (1 при находке, 4 при непроверенных путях, 2 при ошибке RPC/CLI)."""
        def job():
            try:
                resp = self._rpc({"cmd": "scan", "path": path,
                                  "opts": {"engine": engine}}, timeout=600)
                report = self._normalize_proto_scan(resp)
                GLib.idle_add(cb, report.get("rc", 0), report)
            except Exception:
                try:
                    # #140: выбранное ядро передаётся локальному CLI
                    env = dict(os.environ)
                    env["SHAV_ENGINE"] = str(engine)
                    rc, out, err = self._cli(["scan", path, "--json"],
                                             timeout=600, env=env)
                    report = {}
                    try:
                        report = json.loads(out)
                    except Exception:
                        report = {}
                    report["_rc_process"] = rc
                    report["_err"] = err.strip()
                    norm = self._normalize_report(report)
                    # #140: если CLI молча подменил движок — явная ошибка,
                    # а не unnoticed fallback на py
                    if (engine and str(engine) not in ("py", "py-core")
                            and norm.get("engine") != str(engine)):
                        norm["rc"] = 2
                        norm["ok"] = False
                        msg = ("запрошено ядро %s, но локальный запуск "
                               "использовал %s" % (engine,
                                                   norm.get("engine") or "?"))
                        norm["errmsg"] = ((norm.get("errmsg") + "; ")
                                          if norm.get("errmsg") else "") + msg
                    GLib.idle_add(cb, norm.get("rc", 0), norm)
                except Exception as e:
                    # #134: кнопка «Сканировать» не должна оставаться
                    # заблокированной, если упал и CLI
                    GLib.idle_add(cb, 2, {
                        "rc": 2, "ok": False, "engine": engine,
                        "scanned": 0, "skipped": 0, "threats": 0,
                        "errors": 0, "quarantined": 0, "seconds": 0,
                        "by_severity": {}, "findings": [],
                        "errmsg": "%s: %s" % (type(e).__name__, e)})
        threading.Thread(target=job, daemon=True).start()

    @staticmethod
    def _num(v, default=0):
        try:
            return int(v)
        except (TypeError, ValueError):
            try:
                return int(float(v))
            except (TypeError, ValueError):
                return default

    @classmethod
    def _normalize_report(cls, report):
        if not isinstance(report, dict):
            report = {}
        findings = report.get("findings") or []
        if not isinstance(findings, list):
            findings = []
        by_sev = report.get("by_severity") or {}
        if not isinstance(by_sev, dict):
            by_sev = {}
        errs = report.get("errors", 0)
        errs = cls._num(errs) if errs is not None else 0
        threat_count = cls._num(report.get("threats"), len(findings) if findings else 0)
        scanned = cls._num(report.get("scanned"), 0)
        skipped = cls._num(report.get("skipped"), 0)
        processed_err = bool(report.get("_err")) or bool(report.get("_rc_process") not in (0, None) and threat_count == 0 and scanned == 0)
        rc = report.get("rc")
        if rc is None:
            rc_proc = report.get("_rc_process")
            if rc_proc in (0, None) and threat_count == 0 and errs == 0 and not processed_err:
                rc = 0
            elif threat_count > 0:
                rc = 1
            elif errs > 0 or processed_err:
                rc = 4
            else:
                rc = 0
        return {
            "rc": rc,
            "ok": (threat_count == 0 and errs == 0 and not processed_err),
            "engine": report.get("core") or "py",
            "scanned": scanned,
            "skipped": skipped,
            "threats": threat_count,
            "errors": errs,
            "quarantined": cls._num(report.get("quarantined"), 0),
            "seconds": report.get("seconds", 0),
            "by_severity": by_sev,
            "findings": findings,
            "errmsg": report.get("_err") or "",
        }

    @classmethod
    def _normalize_proto_scan(cls, resp):
        """Ответ демона оборачивает отчёт ядра в report: {rc, stats, findings}."""
        if not isinstance(resp, dict):
            return {"rc": 2, "ok": False, "errmsg": "пустой ответ демона",
                    "engine": "py", "scanned": 0, "skipped": 0, "threats": 0,
                    "errors": 0, "quarantined": 0, "seconds": 0,
                    "by_severity": {}, "findings": []}
        inner = resp.get("report")
        if not isinstance(inner, dict):
            inner = {}
        report = dict(inner)
        stats = report.get("stats") or {}
        if isinstance(stats, dict):
            report.setdefault("scanned", stats.get("scanned"))
            report.setdefault("skipped", stats.get("skipped"))
            report.setdefault("threats", stats.get("threats"))
        norm = cls._normalize_report(report)
        if resp.get("ok") is False and norm.get("rc") == 0:
            norm["rc"] = 2
            norm["ok"] = False
            norm["errmsg"] = resp.get("error") or norm.get("errmsg") or "демон вернул ошибку"
        if norm["rc"] == 0 and norm.get("findings"):
            norm["rc"] = 1
            norm["ok"] = False
        return norm

    def action(self, act, target):
        kind, data = self._call(lambda: {"cmd": "action", "act": act, "id": target},
                                ["quarantine", "restore", str(target)])
        return data

    def quarantine_list(self):
        rc, out, err = self._cli(["quarantine", "list"])
        rows = []
        for line in out.splitlines():
            if line.startswith("QITEM\t"):
                parts = line.split("\t")
                if len(parts) >= 4:
                    rows.append({"id": parts[1], "orig": parts[2],
                                 "sig": parts[3],
                                 "when": parts[4] if len(parts) > 4 else "",
                                 "status": parts[5] if len(parts) > 5 else ""})
        if rc != 0:
            self._set_error("quarantine", err.strip() or "код %d" % rc)
        else:
            self._set_error("quarantine")
        return rows

    def quarantine_restore(self, qid, cb=None):
        def job():
            rc, out, err = self._cli(["quarantine", "restore", str(qid)])
            if cb:
                GLib.idle_add(cb, rc, out, err)
        threading.Thread(target=job, daemon=True).start()

    def quarantine_purge(self, cb=None):
        def job():
            rc, out, err = self._cli(["quarantine", "purge"])
            if cb:
                GLib.idle_add(cb, rc, out, err)
        threading.Thread(target=job, daemon=True).start()

    def db_export(self):
        rc, out, err = self._cli(["db", "export-text"])
        rows = []
        for line in out.splitlines():
            if line.startswith(("H|", "M|", "R|", "F|", "B|")):
                kind, rest = line.split("|", 1)
                # значение, имя и (опционально) severity режем справа:
                # поле severity и имя не содержат "|", значение regex может
                tail = rest.rsplit("|", 2)
                if len(tail) == 3:
                    value, name, sev = tail
                else:
                    value, name = tail
                    sev = ""
                rows.append({"kind": kind, "value": value,
                             "name": name, "sev": sev})
        if rc != 0:
            self._set_error("db", err.strip() or "код %d" % rc)
        else:
            self._set_error("db")
        return rows

    def conf_list(self):
        rc, out, err = self._cli(["conf", "list"])
        d = {}
        for line in out.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip()
        if rc != 0:
            self._set_error("conf", err.strip() or "код %d" % rc)
        elif not d:
            self._set_error("conf", "конфигурация пуста")
        else:
            self._set_error("conf")
        return d

    def conf_set(self, key, value):
        return self._cli(["conf", "set", "%s=%s" % (key, value)])

    def log_lines(self, limit=400):
        try:
            if LOGFILE.exists():
                with open(LOGFILE, encoding="utf-8", errors="replace") as f:
                    return f.readlines()[-limit:]
            logs = sorted(STATE.joinpath("logs").glob("*.jsonl"))
            if logs:
                with open(logs[-1], encoding="utf-8", errors="replace") as f:
                    return f.readlines()[-limit:]
        except Exception as e:  # noqa: BLE001 — причина нужна странице
            self._set_error("log", "%s: %s" % (type(e).__name__, e))
            return []
        self._set_error("log")
        return []

    def version(self):
        rc, out, err = self._cli(["version"])
        return out.strip()

    def daemon_start(self):
        return self._cli(["daemon", "start"])

    def daemon_stop(self):
        try:
            return ("proto", self._rpc({"cmd": "shutdown"}, timeout=5))
        except Exception:
            return ("cli", self._cli(["daemon", "stop"]))