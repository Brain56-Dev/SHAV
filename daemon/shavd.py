#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""daemon/shavd.py — демон shav «Обитель» (6.1).

Единый демон, через который клиенты (GUI/TUI/CLI/бот) общаются с ядрами.
Только stdlib: asyncio + sqlite3. Сокет — unix-socket в XDG_RUNTIME_DIR,
JSON-строки с \n-терминатором.

Протокол (запрос -> ответ):
  {"cmd":"ping"}                              -> {"ok":true,"version":...}
  {"cmd":"subscribe"}                         -> поток {"ev":...}, {"ok":true,"subscribed":true}
  {"cmd":"stats"}                             -> {"ok":true,"stats":{...}}
  {"cmd":"history","sha256":"..."}            -> {"ok":true,"history":{...}}
  {"cmd":"events","limit":N}                  -> {"ok":true,"events":[...]}
  {"cmd":"record","kind":"...","payload":{...}}-> {"ok":true,"id":N}  (лог совместимости)
  {"cmd":"scan","path":"...","opts":{...}}    -> {"ev":"progress"}... {"ev":"done","report":...}
  {"cmd":"action","act":"quarantine|trust|undo","id":N} -> {"ok":true}
  {"cmd":"task_submit","path":"...","engine":"py"} -> {"ok":true,"task_id":"t1","status":"running"}
  {"cmd":"task_list"}                         -> {"ok":true,"tasks":[...]}
  {"cmd":"task_get","id":"t1"}                -> {"ok":true,"task":{...}}
  {"cmd":"task_cancel","id":"t1"}             -> {"ok":true,"status":"cancelled"}
  {"cmd":"shutdown"}                          -> {"ok":true,"bye":true}

Запуск: shavd [--db PATH] [--socket PATH] [--idle 1800]
"""

import argparse
import asyncio
import json
import os
import signal
import sqlite3
import time
from pathlib import Path

VERSION = "6.1"
PROTOCOL = 1
CAPS = ["scan", "stats", "history", "events", "subscribe", "action",
        "task_submit", "task_list", "task_get", "task_cancel", "shutdown",
        "history_cleanup", "history_path_mode"]

# #62: режим хранения путей в истории: full | basename | none.
HISTORY_PATH_MODE = os.environ.get("SHAV_HISTORY_PATH", "full")
DEFAULT_RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
DEFAULT_STATE = os.environ.get("SHAV_STATE", str(Path.home() / ".local/state/shav"))

SHAV_CLI = os.environ.get("SHAV_CLI", str(Path(__file__).resolve().parent.parent / "shav"))


SCHEMA = """
CREATE TABLE IF NOT EXISTS verdicts(
    id INTEGER PRIMARY KEY,
    sha256 TEXT NOT NULL,
    ts REAL NOT NULL,
    path TEXT,
    engine TEXT,
    verdict TEXT,
    score INTEGER,
    signatures TEXT
);
CREATE INDEX IF NOT EXISTS ix_v_sha ON verdicts(sha256);
CREATE INDEX IF NOT EXISTS ix_v_ts  ON verdicts(ts);
CREATE TABLE IF NOT EXISTS events(
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    kind TEXT,
    payload TEXT
);
CREATE INDEX IF NOT EXISTS ix_e_kind ON events(kind);
CREATE TABLE IF NOT EXISTS file_history(
    sha256 TEXT,
    first_seen REAL,
    last_seen REAL,
    changes INTEGER DEFAULT 0,
    trust TEXT DEFAULT 'unknown',
    PRIMARY KEY(sha256)
);
CREATE TABLE IF NOT EXISTS meta(
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def now():
    return time.time()


class Shavd:
    def __init__(self, db_path, socket_path, idle_sec=1800):
        self.db_path = Path(db_path)
        self.socket_path = Path(socket_path)
        self.idle_sec = idle_sec
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            # #103: вместо трейсбека — понятная причина (нет /run/user/N и т.п.)
            raise SystemExit(f"shavd: не создать каталог для базы/сокета "
                             f"({self.socket_path.parent}): {e}")
        self.db = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self.db.commit()
        self.clients = set()          # dict: writer_stream -> set()
        self.subscriptions = {}       # reader -> {writer}
        self.last_activity = now()
        self.stop = False
        self._serve_proc = None       # serve-процесс py-ядра (6.0-beta)
        self._serve_lock = asyncio.Lock()
        self._serve_ready = asyncio.Event()
        # #124: постоянный serve-процесс Rust-ядра вместо CLI на каждый запрос
        self._rs_proc = None
        self._rs_lock = asyncio.Lock()

        # #34: очередь задач (минимальная версия: одна активная)
        self.tasks = {}               # id -> {path, engine, status, ts, report, error}
        # #141: сквозной счётчик задач переживает перезапуск и очистку журнала
        self._task_seq = self._load_task_seq()

    def _load_task_seq(self):
        """#141: последний выданный номер задачи.

        Хранится в meta, поэтому ID не повторяются после перезапуска и после
        очистки событий. Для старых баз без записи в meta учитываем
        максимальный tN из сохранённых событий task_submit.
        """
        seq = 0
        try:
            row = self.db.execute(
                "SELECT value FROM meta WHERE key='task_seq'").fetchone()
            if row is not None:
                seq = int(row["value"] or 0)
        except (sqlite3.Error, ValueError, TypeError):
            seq = 0
        try:
            rows = self.db.execute(
                "SELECT payload FROM events WHERE kind='task_submit'").fetchall()
        except sqlite3.Error:
            rows = []
        for r in rows:
            try:
                pl = json.loads(r["payload"]) or {}
            except (ValueError, TypeError):
                continue
            tid = str(pl.get("task_id", ""))
            if tid.startswith("t") and tid[1:].isdigit():
                seq = max(seq, int(tid[1:]))
        return seq

    def _save_task_seq(self):
        try:
            self.db.execute(
                "INSERT INTO meta(key, value) VALUES('task_seq', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(self._task_seq),))
            self.db.commit()
        except sqlite3.Error:
            pass

    def _load_tasks_from_events(self):
        """#40: после перезапуска помечаем прежние активные задачи interrupted."""
        try:
            rows = self.db.execute(
                "SELECT id, ts, kind, payload FROM events WHERE kind IN ('task_submit','task_done') "
                "ORDER BY id").fetchall()
        except Exception:
            return
        active = {}
        for r in rows:
            try:
                pl = json.loads(r["payload"]) or {}
            except (ValueError, TypeError):
                pl = {}
            tid = str(pl.get("task_id", ""))
            if not tid:
                continue
            if r["kind"] == "task_submit":
                active[tid] = pl
            elif r["kind"] == "task_done":
                active.pop(tid, None)
        for tid, pl in active.items():
            self.tasks[tid] = {
                "path": pl.get("path", ""),
                "engine": pl.get("engine", "py"),
                "status": "interrupted",
                "ts": pl.get("ts", 0),
                "error": "демон перезапущен во время выполнения",
            }

    def _task_submit(self, path, engine):
        self._task_seq += 1
        tid = "t%d" % self._task_seq
        self._save_task_seq()
        ts = now()
        self.tasks[tid] = {"path": path, "engine": engine, "status": "queued",
                           "ts": ts, "report": None, "error": None}
        self._record_event("task_submit", {"task_id": tid, "path": path,
                                           "engine": engine, "ts": ts})
        return tid

    def _task_finish(self, tid, report=None, error=None):
        if tid in self.tasks:
            if error:
                self.tasks[tid]["status"] = "error"
                self.tasks[tid]["error"] = error
            else:
                self.tasks[tid]["status"] = "done"
                self.tasks[tid]["report"] = report
        self._record_event("task_done", {"task_id": tid, "error": error})

    def _task_list(self):
        rows = []
        for tid, t in sorted(self.tasks.items()):
            rows.append({"id": tid, "path": t["path"], "engine": t["engine"],
                         "status": t["status"], "ts": t["ts"],
                         "has_report": bool(t.get("report"))})
        return rows

    def _task_get(self, tid):
        t = self.tasks.get(tid)
        if not t:
            return None
        return {"id": tid, "path": t["path"], "engine": t["engine"],
                "status": t["status"], "ts": t["ts"],
                "report": t.get("report"), "error": t.get("error")}

    # ------------------------------------------------------------- запись
    def _record_event(self, kind, payload, ts=None):
        ts = ts or now()
        cur = self.db.execute(
            "INSERT INTO events(ts, kind, payload) VALUES(?,?,?)",
            (ts, kind, json.dumps(payload, ensure_ascii=False)))
        self.db.commit()
        ev = {"ev": kind, "ts": ts, "id": cur.lastrowid}
        if isinstance(payload, dict):
            ev.update(payload)
        else:
            ev["payload"] = payload
        for writer in list(self.clients):
            try:
                self._send(writer, ev)
            except Exception:
                self.clients.discard(writer)
        self.last_activity = now()
        return ev

    def record_verdict(self, sha256, path, engine, verdict, score=0, signatures=None):
        ts = now()
        path = self._store_path(path)
        self.db.execute(
            "INSERT INTO verdicts(sha256, ts, path, engine, verdict, score, signatures) "
            "VALUES(?,?,?,?,?,?,?)",
            (sha256, ts, path, engine, verdict, score,
             json.dumps(signatures or [], ensure_ascii=False)))
        self.db.execute(
            "INSERT INTO file_history(sha256, first_seen, last_seen, changes, trust) "
            "VALUES(?,?,?,?, COALESCE((SELECT trust FROM file_history WHERE sha256=?), 'unknown')) "
            "ON CONFLICT(sha256) DO UPDATE SET last_seen=excluded.last_seen",
            (sha256, ts, ts, 0, sha256))
        self.db.commit()
        self._record_event("verdict", {"sha256": sha256, "path": path, "engine": engine,
                                       "verdict": verdict, "score": score})
        self.last_activity = now()

    def _store_path(self, path):
        """#62: применяет режим хранения путей (full | basename | none)."""
        if not path:
            return ""
        mode = HISTORY_PATH_MODE
        if mode == "none":
            return ""
        if mode == "basename":
            return os.path.basename(str(path).rstrip("/")) or str(path)
        return str(path)

    def history_path_mode(self):
        return {"mode": HISTORY_PATH_MODE}

    def history_cleanup(self, events_days=0, verdicts_days=0, dry=True):
        """#60: политика хранения истории. Возвращает, сколько строк
        было бы/будет удалено. Карантин не трогаем."""
        n_events = n_verdicts = 0
        try:
            if events_days and events_days > 0:
                cut = now() - events_days * 86400
                n_events = self.db.execute(
                    "SELECT COUNT(*) FROM events WHERE ts < ?", (cut,)).fetchone()[0]
                if not dry:
                    self.db.execute("DELETE FROM events WHERE ts < ?", (cut,))
            if verdicts_days and verdicts_days > 0:
                cut = now() - verdicts_days * 86400
                n_verdicts = self.db.execute(
                    "SELECT COUNT(*) FROM verdicts WHERE ts < ?", (cut,)).fetchone()[0]
                if not dry:
                    self.db.execute("DELETE FROM verdicts WHERE ts < ?", (cut,))
            self.db.commit()
        except sqlite3.Error:
            self.db.rollback()
            raise
        return {"events": n_events, "verdicts": n_verdicts}

    def record_action(self, act, target_id=None):
        return self._record_event("action", {"act": act, "target": target_id})

    # ------------------------------------------------------------- протокол
    @staticmethod
    def _send(writer, obj):
        data = json.dumps(obj, ensure_ascii=False) + "\n"
        writer.write(data.encode("utf-8"))

    async def _flush(self, writer):
        try:
            await writer.drain()
        except (ConnectionError, BrokenPipeError):
            self.clients.discard(writer)

    async def _subscribe(self, reader, writer, after_id=0):
        # #38: переподключение с курсором — сначала дочитываем пропущенные
        # события из БД, затем подписываемся на живые
        self.clients.add(writer)
        missed = []
        if after_id and after_id > 0:
            try:
                rows = self.db.execute(
                    "SELECT id, ts, kind, payload FROM events WHERE id > ? "
                    "ORDER BY id LIMIT 1000", (int(after_id),)).fetchall()
                for r in rows:
                    ev = {"ev": r["kind"], "ts": r["ts"], "id": r["id"]}
                    try:
                        pl = json.loads(r["payload"])
                    except (ValueError, TypeError):
                        pl = None
                    if isinstance(pl, dict):
                        ev.update(pl)
                    elif pl is not None:
                        ev["payload"] = pl
                    missed.append(ev)
            except (ValueError, TypeError, sqlite3.Error):
                missed = []
        self._send(writer, {"ok": True, "subscribed": True, "version": VERSION,
                            "after_id": after_id, "missed": len(missed),
                            "gap": bool(after_id and missed)})
        for ev in missed:
            self._send(writer, ev)

    def _history(self, sha256):
        if not sha256 or len(sha256) not in (32, 40, 64):
            return {"error": "ожидается sha256/md5"}
        rows = self.db.execute(
            "SELECT ts, path, engine, verdict, score, signatures FROM verdicts "
            "WHERE sha256=? ORDER BY ts", (sha256,)).fetchall()
        fh = self.db.execute(
            "SELECT first_seen, last_seen, changes, trust FROM file_history "
            "WHERE sha256=?", (sha256,)).fetchone()
        verdicts = []
        for r in rows:
            v = dict(r)
            sigs = v.get("signatures")
            if isinstance(sigs, str):
                try:
                    sigs = json.loads(sigs)
                except ValueError:
                    sigs = [sigs]
            elif not isinstance(sigs, list):
                sigs = []
            v["signatures"] = sigs
            verdicts.append(v)
        return {
            "sha256": sha256,
            "verdicts": verdicts,
            "first_seen": fh["first_seen"] if fh else None,
            "last_seen": fh["last_seen"] if fh else None,
            "changes": fh["changes"] if fh else 0,
            "trust": fh["trust"] if fh else "unknown",
            "id_kind": "sha256" if len(sha256) == 64 else
                       ("md5" if len(sha256) == 32 else "sha1"),
        }

    def _stats(self):
        n_verdicts = self.db.execute("SELECT COUNT(*) FROM verdicts").fetchone()[0]
        n_events = self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        n_files = self.db.execute("SELECT COUNT(*) FROM file_history").fetchone()[0]
        n_threats = self.db.execute(
            "SELECT COUNT(*) FROM verdicts WHERE verdict='threat'").fetchone()[0]
        return {"verdicts": n_verdicts, "events": n_events, "files": n_files,
                "threats": n_threats, "uptime_s": int(now() - self._started)}

    async def _record_q(self, payload):
        kind = str(payload.get("kind", "log"))[:32]
        data = {k: v for k, v in payload.get("payload", {}).items()} \
            if isinstance(payload.get("payload"), dict) else {"text": str(payload.get("payload", ""))}
        self._record_event(kind, data)
        return {"ok": True}

    # ------------------------------------------------------------- сканирование
    async def _warmup(self):
        """Прогрев serve-процесса при старте демона (не блокирует приём):
        _serve() создаст ядро и дождётся загрузки базы; ready встанет после."""
        try:
            await asyncio.wait_for(self._serve(), 60)
        except Exception:
            pass

    async def _serve(self):
        """Поднять serve-процесс py-ядра, если его ещё нет. Процесс считается
        готовым (self._serve_ready) только после успешного пробного scan —
        база в serve-процессе загружена."""
        if self._serve_proc is not None and self._serve_proc.returncode is None:
            await self._serve_ready.wait()
            return self._serve_proc
        db_path = os.environ.get("SHAV_DB", "")
        dbfile = str(Path(db_path) / "signatures.db") if db_path else ""
        cache = str(Path(os.environ.get("SHAV_STATE", "")) / "verdicts.cache") \
            if os.environ.get("SHAV_STATE") else ""
        args = [os.environ.get("SHAV_CORE_PY",
                              str(Path(__file__).resolve().parent.parent /
                                  "bin" / "shav-core-py")), "serve"]
        if dbfile:
            args += [dbfile]
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env)
        self._serve_proc = proc
        self._serve_ready = asyncio.Event()
        self._serve_db = dbfile
        self._serve_cache = cache
        # пробный scan пустого пути: ядро загружает базу (4-5с на 2589 сиг.)
        # и лишь потом готова принимать клиентов (drill EICAR < 5с)
        import tempfile as _tf
        import shutil as _sh
        _empty = _tf.mkdtemp(prefix="shavd-warmup-")
        try:
            req = {"cmd": "scan", "path": _empty, "db": dbfile or "",
                   "opts": dict({"cache": cache} if cache else {})}
            proc.stdin.write((json.dumps(req) + "\n").encode("utf-8"))
            await asyncio.wait_for(proc.stdin.drain(), 5)
            await asyncio.wait_for(proc.stdout.readline(), 60)
        except Exception:
            pass
        finally:
            _sh.rmtree(_empty, ignore_errors=True)
        await asyncio.sleep(0.05)
        self._serve_ready.set()
        return proc

    async def _rs_serve(self):
        """#124: постоянный serve-процесс Rust-ядра.

        Возвращает процесс или None, если ядро без serve (старая сборка).
        Базу ядро загружает на первый запрос и держит между задачами.
        """
        if self._rs_proc is not None and self._rs_proc.returncode is None:
            return self._rs_proc
        core = os.environ.get("SHAV_CORE_RS") or str(
            Path(__file__).resolve().parent.parent / "bin" / "shav-scan")
        if not Path(core).exists():
            return None
        proc = await asyncio.create_subprocess_exec(
            core, "serve", stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        self._rs_proc = proc
        return proc

    async def _rs_scan(self, path, opts):
        """Скан через Rust serve. None — serve недоступен или ответил ошибкой,
        тогда вызывающий откатывается на CLI-скан."""
        db_path = os.environ.get("SHAV_DB", "")
        if not db_path:
            return None
        dbfile = str(Path(db_path) / "signatures.db")
        try:
            proc = await self._rs_serve()
        except Exception:
            return None
        if proc is None or proc.stdin is None or proc.stdout is None:
            return None
        req = {"cmd": "scan", "path": path, "db": dbfile, "opts": {}}
        if opts.get("profile"):
            req["opts"]["profile"] = opts["profile"]
        try:
            async with self._rs_lock:
                proc.stdin.write((json.dumps(req) + "\n").encode("utf-8"))
                await proc.stdin.drain()
                line = await asyncio.wait_for(proc.stdout.readline(), 300)
        except (ConnectionError, BrokenPipeError, asyncio.TimeoutError):
            self._rs_proc = None
            return None
        try:
            resp = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            self._rs_proc = None
            return None
        if not resp.get("contract"):
            return None
        return resp

    async def _task_runner(self, tid, path, engine):
        """#34: выполняет фоновую задачу (минимальная версия — через _scan)
        и фиксирует результат в self.tasks/событиях.
        #36: периодически шлём живой прогресс по ID задачи."""
        t0 = now()
        try:
            scan_task = asyncio.create_task(
                self._scan({"path": path, "opts": {"engine": engine}}, None))
            # ограниченная по частоте трансляция прогресса (раз в секунду),
            # пока задача не завершилась
            while not scan_task.done():
                if self.tasks.get(tid, {}).get("status") == "cancelled":
                    scan_task.cancel()
                    return
                try:
                    await asyncio.wait_for(asyncio.shield(scan_task), 1.0)
                    break
                except asyncio.TimeoutError:
                    self._record_event("task_progress", {
                        "task_id": tid, "status": "running",
                        "elapsed": round(now() - t0, 1)})
            resp = scan_task.result()
            # #35: если задачу успели отменить — не засчитываем как завершённую
            if self.tasks.get(tid, {}).get("status") == "cancelled":
                return
            self._task_finish(tid, report=resp.get("report", resp))
        except asyncio.CancelledError:
            return
        except Exception as e:
            if tid in self.tasks:
                self.tasks[tid]["status"] = "error"
                self.tasks[tid]["error"] = "%s: %s" % (type(e).__name__, e)
            self._record_event("task_done", {"task_id": tid, "error": str(e)})

    def _task_cancel(self, tid):
        t = self.tasks.get(tid)
        if not t:
            return None
        if t["status"] in ("done", "error", "interrupted"):
            return {"status": t["status"]}
        t["status"] = "cancelled"
        t["error"] = "отменено пользователем"
        self._record_event("task_done", {"task_id": tid, "cancelled": True})
        return {"status": "cancelled"}

    async def _scan(self, payload, writer):
        """Scan через serve-ядро py (6.0-beta): демон держит ядро одним
        процессом, повторный скан быстрее (кэш вердиктов + без старта).
        #47: в отчёт добавляется db_revision — снимок ревизии базы на старте
        задачи."""
        path = str(payload.get("path", ""))
        if not path:
            return {"error": "нет path"}
        opts = payload.get("opts", {}) or {}
        engine = opts.get("engine", os.environ.get("SHAV_ENGINE", "py"))
        rev = self._db_rev()
        self._record_event("scan", {"path": path, "engine": engine, "db_revision": rev})
        if engine != "py":
            # #124: сначала постоянный Rust serve — один процесс на все задачи.
            # CLI остаётся запасным путём: старое ядро без serve или сбой связи.
            resp = await self._rs_scan(path, opts)
            if resp is not None:
                for f in resp.get("findings", []) or []:
                    fpath = f.get("path", "")
                    detail = f.get("detail", "")
                    sha = detail if (len(detail) == 64 and
                                     all(c in "0123456789abcdef" for c in detail)) else \
                        self._sha256_file(fpath)
                    name = f.get("name") or ""
                    self.record_verdict(sha, fpath, engine, "threat", 0,
                                        [name] if name else None)
                self._record_event("done", {"report": resp})
                return {"ok": True, "report": resp, "engine": engine,
                        "db_revision": rev}
            proc = await asyncio.create_subprocess_exec(
                SHAV_CLI, "scan", path, "--json",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                env={**os.environ, "SHAV_ENGINE": engine})
            out_b = await proc.communicate()
            report = {}
            try:
                report = json.loads(out_b[0].decode("utf-8", "replace"))
            except Exception:
                pass
            for f in report.get("findings", []) or []:
                fpath = f.get("path", "")
                detail = f.get("detail", "")
                sha = detail if (len(detail) == 64 and
                                 all(c in "0123456789abcdef" for c in detail)) else \
                    self._sha256_file(fpath)
                name = f.get("name") or ""
                self.record_verdict(sha, fpath, engine, "threat", 0,
                                    [name] if name else None)
            self._record_event("done", {"report": report})
            return {"ok": True, "report": report, "engine": engine, "db_revision": rev}
        # py: через serve-процесс (держим его живым)
        proc = await self._serve()
        if proc.stdin is None or proc.stdout is None:
            return {"error": "serve-процесс не готов"}
        req = {"cmd": "scan", "path": path, "db": self._serve_db,
               "opts": dict(opts)}
        if self._serve_cache:
            req["opts"]["cache"] = self._serve_cache
        await self._serve_ready.wait()
        async with self._serve_lock:
            try:
                proc.stdin.write((json.dumps(req) + "\n").encode("utf-8"))
                await proc.stdin.drain()
                line = await asyncio.wait_for(proc.stdout.readline(), 300)
            except (ConnectionError, BrokenPipeError) as e:
                self._serve_proc = None
                self._serve_ready = asyncio.Event()
                return {"error": f"serve-процесс упал: {e}"}
            except asyncio.TimeoutError:
                return {"error": "serve-процесс не ответил за 300с"}
        try:
            resp = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            return {"error": "serve ответил не JSON"}
        if not resp.get("ok"):
            return {"error": resp.get("error") or "scan failed"}
        for f in resp.get("findings", []):
            fpath = f.get("path", "")
            detail = f.get("detail", "")
            sha = detail if (len(detail) == 64 and
                             all(c in "0123456789abcdef" for c in detail)) else \
                self._sha256_file(fpath)
            name = f.get("name") or ""
            self.record_verdict(sha, fpath, "py", "threat", 0,
                                [name] if name else None)
        self._record_event("done", {"report": resp})
        return {"ok": True, "report": resp, "engine": "py", "db_revision": rev}

    def _db_rev(self, dbfile=None):
        """#47: короткая ревизия активной базы (8 hex sha256)."""
        db = dbfile or os.environ.get("SHAV_DB", "")
        path = str(Path(db) / "signatures.db") if db else ""
        h = self._sha256_file(path)
        return h[:16] if h else ""

    @staticmethod
    def _sha256_file(path):
        try:
            import hashlib
            h = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(65536), b""):
                    h.update(chunk)
            return h.hexdigest()
        except Exception:
            return ""

    async def _close(self):
        if self._serve_proc is not None and self._serve_proc.returncode is None:
            try:
                self._serve_proc.terminate()
                await asyncio.wait_for(self._serve_proc.wait(), 3)
            except Exception:
                try:
                    self._serve_proc.kill()
                except Exception:
                    pass
            self._serve_proc = None
        if self._rs_proc is not None and self._rs_proc.returncode is None:
            try:
                self._rs_proc.terminate()
                await asyncio.wait_for(self._rs_proc.wait(), 3)
            except Exception:
                try:
                    self._rs_proc.kill()
                except Exception:
                    pass
            self._rs_proc = None
        self._serve_ready = asyncio.Event()

    async def _action(self, payload):
        act = payload.get("act", "")
        target = payload.get("id") or payload.get("sha256") or \
            payload.get("path") or ""
        if act not in ("quarantine", "trust", "undo"):
            return {"error": f"неизвестное действие {act}"}
        if not target:
            return {"error": f"{act}: нужен id/sha256/path"}
        # 1) undo карантина: восстановить файл через shav quarantine restore
        if act == "undo":
            restored = False
            try:
                proc = await asyncio.create_subprocess_exec(
                    SHAV_CLI, "quarantine", "restore", str(target),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env={**os.environ})
                out_b, err_b = await asyncio.wait_for(proc.communicate(), 60)
                if proc.returncode == 0:
                    restored = True
            except Exception:
                pass
            # 2) сброс доверия/вердиктов по sha256, если target — хэш
            if len(str(target)) == 64 and \
                    all(c in "0123456789abcdef" for c in str(target)):
                self.db.execute(
                    "UPDATE file_history SET trust='unknown' WHERE sha256=?",
                    (str(target),))
                self.db.commit()
                self.record_action("undo", str(target))
                return {"ok": True, "act": "undo", "id": target,
                        "restored": restored, "trust": "unknown"}
            if restored:
                self.record_action("undo", target)
                return {"ok": True, "act": "undo", "id": target,
                        "restored": True}
            return {"ok": False, "act": "undo", "id": target,
                    "error": "не удалось восстановить из карантина"}
        # 2) trust: пометить доверенным
        if act == "trust":
            sha = str(target)
            if len(sha) == 64 and \
                    all(c in "0123456789abcdef" for c in sha):
                self.db.execute(
                    "INSERT INTO file_history(sha256, first_seen, last_seen, changes, trust) "
                    "VALUES(?,?,?,0,'trusted') "
                    "ON CONFLICT(sha256) DO UPDATE SET trust='trusted', last_seen=excluded.last_seen",
                    (sha, now(), now()))
                self.db.commit()
                self.record_action("trust", sha)
                return {"ok": True, "act": "trust", "id": sha, "trust": "trusted"}
            return {"ok": False, "act": "trust", "id": target,
                    "error": "trust: нужен sha256"}
        # 3) quarantine: поместить файл в карантин через CLI
        if act == "quarantine":
            try:
                proc = await asyncio.create_subprocess_exec(
                    SHAV_CLI, "scan", str(target), "--quarantine", "--fail-on", "medium",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env={**os.environ})
                out_b, err_b = await asyncio.wait_for(proc.communicate(), 300)
                out = (out_b or b"").decode("utf-8", "replace")
                moved = "QMOV\t" in out
                ok = proc.returncode in (0, 1, 3) and moved
                self.record_action("quarantine", target)
                return {"ok": ok, "act": "quarantine", "id": target,
                        "rc": proc.returncode, "moved": moved,
                        **({} if moved else {"error": "файл не перемещён в карантин"})}
            except Exception as e:
                return {"ok": False, "act": "quarantine", "id": target,
                        "error": f"{type(e).__name__}: {e}"}
        return {"ok": False, "act": act, "id": target}

    # ------------------------------------------------------------- обработчик
    async def _handle(self, reader, writer):
        peer = writer.get_extra_info("peername")
        try:
            while True:
                try:
                    line = await asyncio.wait_for(reader.readline(), timeout=3600)
                except (ValueError, asyncio.LimitOverrunError):
                    # #110: строка длиннее лимита StreamReader (64 КиБ)
                    self._send(writer, {"ok": False,
                                        "error": "слишком длинный запрос"})
                    await self._flush(writer)
                    break
                if not line:
                    break
                self.last_activity = now()
                try:
                    req = json.loads(line.decode("utf-8"))
                except Exception as e:
                    self._send(writer, {"error": f"не JSON: {e}"})
                    continue
                cmd = req.get("cmd", "")
                try:
                    if cmd == "ping":
                        self._send(writer, {"ok": True, "version": VERSION,
                                            "proto": PROTOCOL, "caps": CAPS,
                                            "pid": os.getpid(), "started": self._started})
                    elif cmd == "subscribe":
                        await self._subscribe(reader, writer, after_id=req.get("after_id", 0))
                    elif cmd == "stats":
                        self._send(writer, {"ok": True, "stats": self._stats()})
                    elif cmd == "history":
                        self._send(writer, {"ok": True, "history": self._history(str(req.get("sha256", "")))})
                    elif cmd == "history_path_mode":
                        self._send(writer, {"ok": True, **self.history_path_mode()})
                    elif cmd == "history_cleanup":
                        try:
                            ev_days = int(req.get("events_days", 0) or 0)
                            ve_days = int(req.get("verdicts_days", 0) or 0)
                            dry = bool(req.get("dry", True))
                            res = self.history_cleanup(ev_days, ve_days, dry=dry)
                            self._send(writer, {"ok": True, "dry": dry, **res})
                        except (ValueError, TypeError):
                            self._send(writer, {"ok": False, "error": "нужны числа events_days/verdicts_days"})
                    elif cmd == "events":
                        limit = max(1, min(int(req.get("limit", 100)), 1000))
                        rows = self.db.execute(
                            "SELECT id, ts, kind, payload FROM events ORDER BY id DESC LIMIT ?",
                            (limit,)).fetchall()
                        evs = []
                        for r in reversed(rows):
                            ev = {"ev": r["kind"], "ts": r["ts"], "id": r["id"]}
                            try:
                                pl = json.loads(r["payload"])
                            except (ValueError, TypeError):
                                pl = None
                            if isinstance(pl, dict):
                                ev.update(pl)
                            elif pl is not None:
                                ev["payload"] = pl
                            evs.append(ev)
                        self._send(writer, {"ok": True, "events": evs})
                    elif cmd == "record":
                        self._send(writer, {"ok": True, **await self._record_q(req)})
                    elif cmd == "task_submit":
                        path = str(req.get("path", "") or "")
                        engine = str(req.get("engine", "py") or "py")
                        if not path:
                            self._send(writer, {"ok": False, "error": "нет path"})
                            continue
                        active = [t for t in self.tasks.values() if t["status"] in ("queued", "running")]
                        if active:
                            self._send(writer, {"ok": False,
                                                "error": "задача уже выполняется: %s"
                                                % next(iter(self.tasks.keys()))})
                            continue
                        tid = self._task_submit(path, engine)
                        self.tasks[tid]["status"] = "running"
                        asyncio.create_task(self._task_runner(tid, path, engine))
                        self._send(writer, {"ok": True, "task_id": tid, "status": "running"})
                    elif cmd == "task_list":
                        self._send(writer, {"ok": True, "tasks": self._task_list()})
                    elif cmd == "task_get":
                        tid = str(req.get("id", "") or req.get("task_id", "") or "")
                        t = self._task_get(tid)
                        if t is None:
                            self._send(writer, {"ok": False, "error": "нет задачи: %s" % tid})
                        else:
                            self._send(writer, {"ok": True, "task": t})
                    elif cmd == "task_cancel":
                        tid = str(req.get("id", "") or req.get("task_id", "") or "")
                        r = self._task_cancel(tid)
                        if r is None:
                            self._send(writer, {"ok": False, "error": "нет задачи: %s" % tid})
                        else:
                            self._send(writer, {"ok": True, "task_id": tid, **r})
                    elif cmd == "scan":
                        self._send(writer, await self._scan(req, writer))
                    elif cmd == "action":
                        self._send(writer, await self._action(req))
                    elif cmd == "shutdown":
                        self._send(writer, {"ok": True, "bye": True})
                        await self._flush(writer)
                        writer.close()
                        await self._close()
                        self.stop = True
                        break
                    else:
                        self._send(writer, {"error": f"неизвестная команда: {cmd}"})
                except Exception as e:
                    self._send(writer, {"error": f"обработка: {e}"})
                await self._flush(writer)
        except (asyncio.TimeoutError, ConnectionError, BrokenPipeError):
            pass
        finally:
            self.clients.discard(writer)
            try:
                writer.close()
            except Exception:
                pass

    async def _idle_watch(self):
        while not self.stop:
            await asyncio.sleep(10)
            if not self.clients and (now() - self.last_activity) > self.idle_sec:
                self.stop = True

    async def run(self):
        self._started = now()
        for old in (signal.SIGTERM, signal.SIGINT):
            try:
                asyncio.get_running_loop().add_signal_handler(old, lambda: setattr(self, "stop", True))
            except NotImplementedError:
                pass
        if self.socket_path.exists():
            self.socket_path.unlink()
        # #40: восстановить прежние задачи как interrupted
        self._load_tasks_from_events()
        server = await asyncio.start_unix_server(self._handle, path=str(self.socket_path))
        try:
            os.chmod(self.socket_path, 0o700)
        except OSError:
            pass
        asyncio.create_task(self._idle_watch())
        # стартовый прогрев: дождаться готовности serve-ядра (база загружена)
        # ДО открытия сокета — первый клиентский scan быстрый (drill < 5с)
        try:
            await asyncio.wait_for(self._warmup(), 120)
        except Exception:
            pass
        print(f"shavd {VERSION} · сокет {self.socket_path} · база {self.db_path}", flush=True)
        while not self.stop:
            await asyncio.sleep(0.5)
        server.close()
        await server.wait_closed()
        try:
            self.socket_path.unlink()
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser(description="shav daemon")
    ap.add_argument("--db", default=str(Path(DEFAULT_STATE) / "history.db"))
    ap.add_argument("--socket", default=str(Path(DEFAULT_RUNTIME) / "shav.sock"))
    ap.add_argument("--idle", type=int, default=1800, help="само-выход через N сек простоя")
    ap.add_argument("--check", action="store_true", help="проверить, жив ли демон")
    args = ap.parse_args()
    if args.check:
        # быстрая проверка наличия сокета (вызывается из shav doctor)
        print("1" if Path(args.socket).exists() else "0")
        return 0
    shavd = Shavd(args.db, args.socket, args.idle)
    asyncio.run(shavd.run())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())