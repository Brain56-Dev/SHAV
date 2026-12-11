#!/usr/bin/env python3
# tui/shav_tui.py — shav TUI 6.1: современный curses-интерфейс, только stdlib.
#
# АРХИТЕКТУРА (для будущих разработчиков):
#   Часть 1 (этот файл): пути, конфиг-хелперы, темы, глифы, утилиты.
#   Часть 2 (ui.py):     App (цвета, шапка/подвал, модалки), Table, загрузчики данных.
#   Часть 3 (handlers.py): h_* функции действий + экраны (draw) + раскладка клавиш.
#   Часть 4 (registry.py): РЕЕСТР ДЕЙСТВИЙ ACTIONS (одна запись = одно реальное
#                          действие), диспетчер, main(), --smoke.
#
# РЕЕСТР — источник правды: палитра команд (^K), справка «?» и счётчик
# `--count-actions` читают его. Добавляя функцию — добавь запись в ACTIONS.
# Каждая запись: (id, экран, подпись, обработчик, params, клавиша, safe).
#   safe=True  — действие можно выполнить без терминального ввода (для --smoke).
#
# Запуск: shav-tui [--theme midnight] [--smoke] [--count-actions] [--list-actions]
# Лицензия: MIT
import curses, locale, os, sys, time, json, glob, subprocess, select, re, threading

locale.setlocale(locale.LC_ALL, "")

VERSION = "6.2.1"
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.expanduser("~")
SHAV_BIN = os.path.join(APP_DIR, "shav") if os.path.exists(os.path.join(APP_DIR, "shav")) else "shav"

def _env_or_xdg(env, xdg_rel):
    v = os.environ.get(env)
    return v or os.path.join(HOME, xdg_rel)

CONF = _env_or_xdg("SHAV_CONF", ".config/shav/shav.conf")
DBF = (os.environ.get("SHAV_DB") or os.path.join(HOME, ".local/share/shav/db")) + "/signatures.db"
STATE = _env_or_xdg("SHAV_STATE", ".local/state/shav")
LOGF = os.path.join(STATE, "logs", "scan.jsonl")
QDIR = os.path.join(STATE, "quarantine")
QMAN = os.path.join(QDIR, "manifest.db")
EXPORTS = os.path.join(STATE, "exports")
DOCS = os.path.join(APP_DIR, "docs")
SEVS = ("low", "medium", "high", "critical")

for _d in (EXPORTS,):
    try: os.makedirs(_d, exist_ok=True)
    except OSError: pass

# ---------------------------------------------------------------- конфиг ----
def read_conf():
    """Читает KEY=VALUE конфиг, сохраняя порядок; возвращает [(k, v)]."""
    out = []
    try:
        with open(CONF, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln or ln.startswith("#") or "=" not in ln: continue
                k, v = ln.split("=", 1)
                out.append((k.strip(), v.strip()))
    except OSError: pass
    return out

def conf_get(key, default=""):
    val = default
    for k, v in read_conf():
        if k == key: val = v  # последнее вхождение побеждает (как CLI)
    return val

def conf_set(key, value):
    """Пишет ключ в конфиг (создаёт .bak). Заменяет все вхождения ключа
    одним (последним) — как CLI conf set. Комментарии сохраняются."""
    try: shutil.copy2(CONF, CONF + ".bak")
    except OSError: pass
    lines = []
    try:
        with open(CONF, encoding="utf-8") as f: lines = f.readlines()
    except OSError: pass
    hit = False
    out = []
    for ln in lines:
        s = ln.strip()
        if s and not s.startswith("#") and "=" in s and s.split("=", 1)[0].strip() == key:
            hit = True
            continue  # все старые вхождения удаляем
        out.append(ln)
    out.append("%s=%s\n" % (key, value))
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    with open(CONF, "w", encoding="utf-8") as f: f.writelines(out)

def cli(args, timeout=240):
    """Запускает пускач shav с аргументами; возвращает (код, вывод)."""
    try:
        p = subprocess.run([SHAV_BIN] + list(args), capture_output=True, text=True,
                           timeout=timeout, stdin=subprocess.DEVNULL)
        return p.returncode, (p.stdout + p.stderr)
    except subprocess.TimeoutExpired: return 124, "таймаут команды"
    except OSError as e: return 127, "не удалось запустить: %s" % e

# ---------------------------------------------------------------- утилиты ---
import shutil
def human(n):
    n = float(n)
    for u in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024 or u == "ТБ": return ("%.0f %s" % (n, u)) if u == "Б" else ("%.1f %s" % (n, u))
        n /= 1024

def fnow(): return time.strftime("%Y-%m-%d %H:%M:%S")

def fuzzy(needle, hay):
    """Подпоследовательность с оценкой: чем меньше разброс — тем выше."""
    if not needle: return 1
    n, h = needle.lower(), hay.lower()
    pos, score, prev = h.find(n[0]), 0, -2
    if pos < 0: return 0
    for ch in n:
        i = h.find(ch, pos)
        if i < 0: return 0
        score += 2 if i == prev + 1 else 1
        prev, pos = i, i + 1
    return score

SQLITE_MAGIC = b"SQLite format 3\x00"


def db_is_sqlite(path=None):
    """База в SQLite? Определяем по сигнатуре файла, без внешних утилит."""
    p = path or DBF
    try:
        with open(p, "rb") as f:
            return f.read(16) == SQLITE_MAGIC
    except OSError:
        return False


def load_db_rows():
    """Строки базы: тип, значение, severity и имя. Понимает SQLite (4.1+) и
    текстовый формат (H/M/B/R/F, два последних поля — имя и severity)."""
    rows = []
    if db_is_sqlite():
        try:
            import sqlite3
            c = sqlite3.connect("file:%s?mode=ro" % DBF, uri=True, timeout=5)
            try:
                for kind, val, name, sev in c.execute(
                        "SELECT kind, value, name, severity FROM sigs"):
                    rows.append({"typ": kind, "val": val or "",
                                 "sev": sev or "?", "name": name or ""})
            finally:
                c.close()
        except Exception:
            pass
        return rows
    try:
        with open(DBF, encoding="utf-8", errors="replace") as f:
            for ln in f:
                s = ln.rstrip("\n")
                if not s or s.startswith("#"): continue
                p = s.split("|")
                if len(p) < 3 or p[0] not in ("H", "M", "B", "R", "F"): continue
                typ = p[0]; name = p[-1]; sev = p[-2] if p[-2] in SEVS else ""
                val = "|".join(p[1:-1]) if sev else "|".join(p[1:])
                rows.append({"typ": typ, "val": val, "sev": sev or "?", "name": name})
    except OSError: pass
    return rows


def db_meta():
    """Короткая сводка базы для статус-бара и Сводки: формат, записей, размер."""
    try:
        size = os.path.getsize(DBF)
    except OSError:
        size = 0
    fmt = "SQLite" if db_is_sqlite() else "текст"
    return {"fmt": fmt, "size": size, "sqlite": fmt == "SQLite"}


def db_count():
    """Число сигнатур без выгрузки всех строк (SQLite — COUNT(*))."""
    if db_is_sqlite():
        try:
            import sqlite3
            c = sqlite3.connect("file:%s?mode=ro" % DBF, uri=True, timeout=5)
            try:
                return int(c.execute("SELECT COUNT(*) FROM sigs").fetchone()[0])
            finally:
                c.close()
        except Exception:
            return 0
    n = 0
    try:
        with open(DBF, encoding="utf-8", errors="replace") as f:
            for ln in f:
                s = ln.strip()
                if s and not s.startswith("#"):
                    n += 1
    except OSError:
        pass
    return n


def num(n):
    """Число с пробелами: 1234567 -> '1 234 567' (для счётчиков, не байт)."""
    try:
        return "{:,}".format(int(n)).replace(",", " ")
    except (TypeError, ValueError):
        return str(n)


def sev_counts(findings):
    """Счётчики severity по находкам сессии (для цвета статус-бара)."""
    c = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for f in findings or []:
        s = (f.get("sev") or "").lower()
        if s in c:
            c[s] += 1
    return c


def overall_role(counts):
    """Цвет статуса: зелёный — чисто, жёлтый — незначительные, красный — критично."""
    if counts.get("critical") or counts.get("high"):
        return "err"
    if counts.get("medium") or counts.get("low"):
        return "warn"
    return "ok"


def upd_cache_path():
    return os.path.join(STATE, "update_check.json")


def upd_cached():
    """Последний известный результат проверки обновлений (не ходит в сеть)."""
    try:
        with open(upd_cache_path(), encoding="utf-8") as f:
            d = json.load(f)
        return bool(d.get("available")), str(d.get("latest") or "")
    except (OSError, ValueError):
        return False, ""


def spawn_update_check(app):
    """Фоновая проверка обновлений: TUI не должен ждать сеть."""
    if getattr(app, "_upd_started", False) or app.headless:
        return
    app._upd_started = True

    def run():
        rc, out = cli(["update-check", "--json"], timeout=25)
        avail, latest, err = False, "", ""
        if rc == 0 and "{" in out:
            try:
                d = json.loads(out[out.find("{"):out.rfind("}") + 1])
                latest = str(d.get("available") or "")
                avail = (d.get("state") == "new")
            except ValueError as e:
                err = str(e)
        elif rc not in (0,):
            err = out.strip().splitlines()[-1][:120] if out.strip() else "нет ответа"
        app.upd_available, app.upd_latest = avail, latest
        try:
            os.makedirs(STATE, exist_ok=True)
            with open(upd_cache_path(), "w", encoding="utf-8") as f:
                json.dump({"available": avail, "latest": latest,
                           "checked": int(time.time()), "error": err}, f,
                          ensure_ascii=False)
        except OSError:
            pass

    threading.Thread(target=run, daemon=True).start()

def load_quar_rows():
    """Карантин: строки манифеста id|оригинал|имя|время[|sha256].
    Оригинал может содержать "|", поэтому поля справа режем от конца
    (тот же канонический разбор, что в lib/quarantine.sh qu_parse)."""
    rows = []
    try:
        with open(QMAN, encoding="utf-8", errors="replace") as f:
            for ln in f:
                s = ln.rstrip("\n")
                if not s: continue
                qid, qrest = s.split("|", 1)
                if not qid or "|" not in qrest: continue
                # опциональный sha256 — последнее поле, если похоже на hex
                tail = qrest.rsplit("|", 1)[-1]
                if len(tail) == 64:
                    qrest = qrest.rsplit("|", 1)[0]
                qwhen = qrest.rsplit("|", 1)[-1]
                qrest2 = qrest.rsplit("|", 1)[0]
                qsig = qrest2.rsplit("|", 1)[-1]
                qorig = qrest2.rsplit("|", 1)[0] if "|" in qrest2 else qrest2
                rows.append({"id": qid, "orig": qorig,
                             "name": qsig, "ts": qwhen})
    except OSError: pass
    return rows

def load_log_rows():
    """Журнал сканов scan.jsonl — JSON Lines, битые строки пропускаем."""
    rows = []
    try:
        with open(LOGF, encoding="utf-8", errors="replace") as f:
            for ln in f:
                try: rows.append(json.loads(ln))
                except ValueError: continue
    except OSError: pass
    return rows

def conf_int(key, default):
    try: return int(float(conf_get(key, default)))
    except (ValueError, TypeError): return int(default)

# ------------------------------------------------------------------ темы ----
# Тема = роль → (цвет fg, жирный). Фон всегда терминальный (-1).
C = curses
ROLES = ("accent", "ok", "warn", "err", "dim", "head", "sel", "bar", "info")
THEMES = {
    "term":    None,  # без цвета: только атрибуты (reverse/bold) — как vim -u NONE
    "mono":    {r: (C.COLOR_WHITE, False) for r in ROLES},
    "midnight":{"accent": (C.COLOR_CYAN, True),  "ok": (C.COLOR_GREEN, False),
                "warn": (C.COLOR_YELLOW, True),  "err": (C.COLOR_RED, True),
                "dim": (C.COLOR_BLUE, False),    "head": (C.COLOR_CYAN, True),
                "sel": (C.COLOR_BLACK, False),   "bar": (C.COLOR_MAGENTA, False),
                "info": (C.COLOR_BLUE, True)},
    "ocean":   {"accent": (C.COLOR_BLUE, True),  "ok": (C.COLOR_CYAN, False),
                "warn": (C.COLOR_YELLOW, False), "err": (C.COLOR_RED, False),
                "dim": (C.COLOR_CYAN, False),    "head": (C.COLOR_BLUE, True),
                "sel": (C.COLOR_BLACK, False),   "bar": (C.COLOR_BLUE, False),
                "info": (C.COLOR_BLUE, True)},
    "forest":  {"accent": (C.COLOR_GREEN, True), "ok": (C.COLOR_GREEN, False),
                "warn": (C.COLOR_YELLOW, False), "err": (C.COLOR_RED, False),
                "dim": (C.COLOR_GREEN, False),   "head": (C.COLOR_GREEN, True),
                "sel": (C.COLOR_BLACK, False),   "bar": (C.COLOR_GREEN, False),
                "info": (C.COLOR_CYAN, True)},
    "amber":   {"accent": (C.COLOR_YELLOW, True),"ok": (C.COLOR_YELLOW, False),
                "warn": (C.COLOR_MAGENTA, False),"err": (C.COLOR_RED, True),
                "dim": (C.COLOR_YELLOW, False),  "head": (C.COLOR_YELLOW, True),
                "sel": (C.COLOR_BLACK, False),   "bar": (C.COLOR_YELLOW, False),
                "info": (C.COLOR_BLUE, True)},
    "neon":    {"accent": (C.COLOR_MAGENTA, True),"ok": (C.COLOR_CYAN, True),
                "warn": (C.COLOR_YELLOW, True),  "err": (C.COLOR_RED, True),
                "dim": (C.COLOR_MAGENTA, False), "head": (C.COLOR_MAGENTA, True),
                "sel": (C.COLOR_BLACK, False),   "bar": (C.COLOR_CYAN, False),
                "info": (C.COLOR_BLUE, True)},
    "light":   {"accent": (C.COLOR_BLUE, True),  "ok": (C.COLOR_GREEN, True),
                "warn": (C.COLOR_MAGENTA, True), "err": (C.COLOR_RED, True),
                "dim": (C.COLOR_BLACK, False),   "head": (C.COLOR_BLACK, True),
                "sel": (C.COLOR_WHITE, False),   "bar": (C.COLOR_BLUE, False),
                "info": (C.COLOR_BLUE, True)},
}
THEME_ORDER = ["midnight", "ocean", "forest", "amber", "neon", "light", "mono", "term"]

# ----------------------------------------------------------------- глифы ----
def _is_utf():
    enc = (locale.getpreferredencoding() or "") + os.environ.get("LANG", "")
    return "utf" in enc.lower()

GL_U = dict(tl="╭", tr="╮", bl="╰", br="╯", h="─", v="│", L="├", R="┤",
            full="━", up="↑", dn="↓", lf="←", rt="→", b1="█", b2="▓", b3="▒",
            dot="•", ok="✓", no="✗", star="★", diamond="◈", warn="⚠", gear="⚙")
GL_A = dict(tl="+", tr="+", bl="+", br="+", h="-", v="|", L="+", R="+",
            full="=", up="^", dn="v", lf="<", rt=">", b1="#", b2="=", b3=".",
            dot="*", ok="+", no="x", star="*", diamond="#", warn="!", gear="#")

ROLE_OF_SEV = {"critical": "err", "high": "err", "medium": "warn", "low": "dim"}

# Бренд: пиксельная морда волка (24×24 → 12×12 полублоками) для боковой панели.
# В узком режиме — только этот знак; в широком — знак и названия экранов.
RAIL_LOGO = (
    "    ▓    ",
    " ▓▓ ░ ▓▓ ",
    "  ▓███▓░ ",
    " █▓███▓█ ",
    " ███████ ",
    "▓██▓█▓██▓",
    "▓ ▓░█░▓░▓",
    "█░  ░  ░█",
    "▓▓  █  ▓▓",
    " █  ▓  █ ",
    "  ▓   ▓  ",
    "     ░   ",
)
RAIL_MARK = ("▄█▄", "▀█▀")

RAIL_ICONS = {
    "dashboard": ("▦", "#"), "scan": ("⌕", "s"), "threats": ("▲", "!"),
    "quar": ("▣", "q"), "db": ("▤", "d"), "update": ("↻", "u"),
    "net": ("≡", "n"), "sched": ("◷", "t"), "config": ("⚙", "c"),
    "logs": ("☰", "l"), "doctor": ("✚", "+"), "forge": ("⚒", "f"),
    "plugins": ("⧉", "p"), "themes": ("◐", "m"), "keys": ("⌘", "k"),
    "engine": ("◍", "e"), "notify": ("◔", "b"), "help": ("?", "?"),
    "about": ("ⓘ", "i"),
}


# === ЧАСТЬ 2: App, отрисовка, модалки, таблицы ==============================
# Здесь живёт вся curses-механика. Экраны и действия — в частях 3–4.
KEY_ESC = 27; KEY_ENT = 10; KEY_BS = (127, 8, curses.KEY_BACKSPACE); KEY_TAB = 9
G_QUIT = 17; G_REFRESH = 18; G_THEME = 25; G_PALETTE = 11; G_MOUSE = 22; G_ASCII = 1; G_BELL = 2

class Table:
    """Универсальная таблица: колонки, фильтры, сортировка, поиск, экспорт.
    rows — список dict; cols — [(ключ, заголовок, ширина)]."""
    def __init__(self, name, cols):
        self.name, self.cols = name, cols
        self.rows = []
        self.cur = 0; self.off = 0
        self.f_sev = None; self.f_typ = None; self.f_mode = None
        self.search = ""; self.sort_key = None; self.sort_rev = False

    # ---- данные
    def matched(self):
        rows = self.rows
        if self.f_sev: rows = [r for r in rows if r.get("sev") == self.f_sev]
        if self.f_typ: rows = [r for r in rows if r.get("typ") == self.f_typ]
        if self.f_mode == "threats": rows = [r for r in rows if int(r.get("threats") or 0) > 0]
        if self.f_mode == "clean": rows = [r for r in rows if int(r.get("threats") or 0) == 0]
        if self.f_mode == "today":
            t = time.strftime("%Y-%m-%d"); rows = [r for r in rows if str(r.get("ts", "")).startswith(t)]
        if self.f_mode == "week":
            cut = time.time() - 7 * 86400
            rows = [r for r in rows if self._ts(r) >= cut]
        if self.search:
            q = self.search.lower()
            rows = [r for r in rows if q in " ".join(str(v) for v in r.values()).lower()]
        if self.sort_key:
            rows = sorted(rows, key=lambda r: self._sk(r), reverse=self.sort_rev)
        return rows

    def _ts(self, r):
        v = str(r.get("ts") or r.get("time") or "")
        try: return time.mktime(time.strptime(v[:19], "%Y-%m-%d %H:%M:%S"))
        except ValueError: return 0

    def _sk(self, r):
        v = r.get(self.sort_key)
        if self.sort_key in ("threats", "scanned", "seconds"):
            try: return float(v or 0)
            except (TypeError, ValueError): return 0.0
        return str(v or "")

    def selrow(self):
        m = self.matched()
        return m[self.cur] if 0 <= self.cur < len(m) else None

    def visible(self, h):
        m = self.matched()
        if self.cur < self.off: self.off = self.cur
        if self.cur >= self.off + h: self.off = self.cur - h + 1
        return m[self.off:self.off + h], len(m)

    # ---- клавиши (True = обработано)
    def handle(self, k):
        n = len(self.matched())
        if k == curses.KEY_UP: self.cur = max(0, self.cur - 1)
        elif k == curses.KEY_DOWN: self.cur = min(max(0, n - 1), self.cur + 1)
        elif k == curses.KEY_PPAGE: self.cur = max(0, self.cur - 12)
        elif k == curses.KEY_NPAGE: self.cur = min(max(0, n - 1), self.cur + 12)
        elif k == curses.KEY_HOME: self.cur = 0
        elif k == curses.KEY_END: self.cur = max(0, n - 1)
        else: return False
        return True

    def toggle_sort(self, key):
        if self.sort_key == key: self.sort_rev = not self.sort_rev
        else: self.sort_key, self.sort_rev = key, False

    def clear_filters(self):
        self.f_sev = self.f_typ = self.f_mode = None; self.search = ""

    def export(self, fmt):
        """Пишет снимок таблицы в STATE/exports; возвращает путь файла."""
        os.makedirs(EXPORTS, exist_ok=True)
        ts = time.strftime("%Y%m%d-%H%M%S")
        path = os.path.join(EXPORTS, "%s-%s.%s" % (self.name, ts, fmt))
        m = self.matched()
        if fmt == "json":
            with open(path, "w", encoding="utf-8") as f: json.dump(m, f, ensure_ascii=False, indent=1)
        elif fmt == "csv":
            with open(path, "w", encoding="utf-8") as f:
                f.write(",".join(c[1] for c in self.cols) + "\n")
                for r in m:
                    f.write(",".join('"%s"' % str(r.get(c[0], "")).replace('"', '""') for c in self.cols) + "\n")
        elif fmt == "md":
            with open(path, "w", encoding="utf-8") as f:
                f.write("| " + " | ".join(c[1] for c in self.cols) + " |\n")
                f.write("|" + "|".join("---" for _ in self.cols) + "|\n")
                for r in m:
                    f.write("| " + " | ".join(str(r.get(c[0], ""))[:40] for c in self.cols) + " |\n")
        else:
            with open(path, "w", encoding="utf-8") as f:
                for r in m:
                    f.write(" | ".join("%s: %s" % (c[1], r.get(c[0], "")) for c in self.cols) + "\n")
        return path

# ------------------------------------------------------------------- App ----
class App:
    def __init__(self, stdscr, theme=None):
        self.scr = stdscr
        self.h, self.w = stdscr.getmaxyx()
        self.headless = False          # --smoke: модалки не ждут ввода
        self.smoke_log = []
        self.quit = False
        self.use_color = (os.environ.get("TERM") != "dumb" and curses.has_colors()
                          and conf_get("color", "auto") != "no")
        self.ascii = not _is_utf()
        self.bell = True
        self.screen_id = "dashboard"
        self.theme = None
        self.rail_mode = (conf_get("tui_rail", "") or "").strip()
        if self.rail_mode not in ("full", "compact"):
            # по умолчанию: широкий терминал — с названиями, узкий — только иконки
            self.rail_mode = "full" if self.w >= 100 else "compact"
        self._view_win = None
        self._view_dims = (0, 0, 0)
        self.toast_msg = ""; self.toast_role = "ok"; self.toast_until = 0.0
        self.overlay = None            # активная модалка: dict(fn=...) рисуется поверх
        self.tables = {}
        self.findings = []             # находки живого скана
        self.upd_available, self.upd_latest = upd_cached()
        self._upd_started = False
        self.scan = None               # dict: proc, path, t0, flags, seen, threats, done, rc
        self.scan_history = self._load_hist()
        self.forge = {"lang": "py", "name": "my-core",
                      "sel": ["hash_scan", "regex_content", "filename_regex", "progress", "selftest"]}
        self.last_notify = ""
        try: curses.curs_set(0)
        except curses.error: pass
        stdscr.nodelay(True)
        if self.use_color: curses.start_color(); curses.use_default_colors()
        self.set_theme(theme or conf_get("tui_theme", "midnight"))
        try: curses.mousemask(curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION)
        except curses.error: pass
        try: curses.set_escdelay(25)
        except AttributeError: pass

    # ---- цвета
    def set_theme(self, name):
        if name not in THEMES: name = "midnight"
        self.theme = name
        if self.use_color and THEMES[name]:
            for i, role in enumerate(ROLES, 1):
                fg, bold = THEMES[name][role]
                curses.init_pair(i, fg, -1)
                setattr(self, "_b_" + role, bold)
        self.scr.bkgd(" " if self.ascii else " ")

    def c(self, role, rev=False):
        """Атрибут роли: цвет пары + жирный (+reverse для выделения)."""
        if not self.use_color or THEMES[self.theme] is None:
            a = curses.A_REVERSE if rev else (curses.A_BOLD if role in ("accent", "head", "err", "warn", "sel") else 0)
            return a
        i = ROLES.index(role) + 1
        a = curses.color_pair(i)
        if getattr(self, "_b_" + role, False): a |= curses.A_BOLD
        if rev: a |= curses.A_REVERSE
        return a

    def gl(self):  return GL_A if self.ascii else GL_U
    def size(self): self.h, self.w = self.scr.getmaxyx(); return self.h, self.w

    # ---- сообщения
    def toast(self, msg, role="ok"):
        self.toast_msg, self.toast_role, self.toast_until = msg, role, time.time() + 4
        if self.headless: self.smoke_log.append("[toast:%s] %s" % (role, msg))
        if self.bell and role == "err": self.scr.beep()

    def _load_hist(self):
        p = os.path.join(STATE, "tui_history.json")
        try:
            with open(p, encoding="utf-8") as f: return json.load(f)
        except (OSError, ValueError): return []

    def push_hist(self, path):
        h = [x for x in self.scan_history if x != path][:7]
        h.insert(0, path)
        self.scan_history = h
        try:
            os.makedirs(STATE, exist_ok=True)
            with open(os.path.join(STATE, "tui_history.json"), "w", encoding="utf-8") as f:
                json.dump(h, f, ensure_ascii=False)
        except OSError: pass

    # ------------------------------------------------------------ каркас ----
    def header(self):
        g = self.gl(); h, w = self.size()
        eng = conf_get("engine_default", "py")
        line = " %s shav %s · ядро: %s · тема: %s" % (g["diamond"], VERSION, eng, self.theme)
        clock = fnow()
        add = self.scr.addstr
        add(0, 0, " " * w); add(0, 1, line[:w - len(clock) - 3], self.c("accent"))
        add(0, max(1, w - len(clock) - 2), clock, self.c("dim"))
        add(1, 0, " " * w)
        scr = SCREENS.get(self.screen_id, {})
        add(1, 1, ("%s %s" % (g["v"], scr.get("title", self.screen_id)))[:w - 2], self.c("head"))
        self.scr.addstr(1, 0, g["L"], self.c("dim"))

    def footer(self):
        g = self.gl(); h, w = self.size()
        hints = [(k, v) for k, v in SCREENS.get(self.screen_id, {}).get("hints", [])]
        hints = hints + [("^K", "палитра"), ("?", "справка"), ("F2", "панель"), ("^Q", "выход")]
        txt = "  ".join("%s:%s" % (k, v) for k, v in hints)
        add = self.scr.addstr
        for y in (h - 2, h - 1):
            try: add(y, 0, " " * w)
            except curses.error: pass
        if self.toast_msg and time.time() < self.toast_until:
            tag = {"err": g["no"], "warn": g["warn"], "ok": g["ok"]}.get(self.toast_role, g["dot"])
            try: add(h - 2, 0, (" %s %s" % (tag, self.toast_msg))[:w - 1], self.c(self.toast_role))
            except curses.error: pass
        else:
            try: add(h - 2, 0, txt[:w - 1], self.c("dim"))
            except curses.error: pass
        self.statusline()

    def statusline(self):
        """Статус-бар 4.2.0: зелёный — чисто, жёлтый — незначительные угрозы,
        красный — критические; синий сегмент — доступно обновление базы."""
        g = self.gl(); h, w = self.size()
        counts = sev_counts(self.findings)
        total = sum(counts.values())
        role = overall_role(counts)
        label = {"ok": "чисто", "warn": "незначительные угрозы",
                 "err": "критические угрозы"}[role]
        meta = db_meta()
        t = getattr(self, "_db_n_t", 0)
        if time.time() - t > 20 or not hasattr(self, "_db_n"):
            self._db_n = db_count()
            self._db_n_t = time.time()
        upd_avail, upd_ver = upd_cached()
        if getattr(self, "upd_available", None) is not None:
            upd_avail = self.upd_available or upd_avail
            upd_ver = getattr(self, "upd_latest", "") or upd_ver
        segs = [(" %s %s " % (g["dot"], label), role, True),
                (" угроз: %d " % total, role if total else "dim", False)]
        if upd_avail:
            segs.append((" обновление %s " % (upd_ver or "базы"), "info", True))
        segs.append((" база: %s · %s сигн. " % (meta["fmt"], num(self._db_n)),
                     "info" if meta["sqlite"] else "dim", False))
        segs.append((" ядро: %s " % conf_get("engine_default", "py"), "dim", False))
        add = self.scr.addstr
        x = 0
        for text, rl, rev in segs:
            if x >= w:
                break
            text = text[:w - x]
            try:
                add(h - 1, x, text, self.c(rl, rev=rev))
            except curses.error:
                pass
            x += len(text)
        if x < w:
            try:
                add(h - 1, x, " " * (w - x), self.c("dim", rev=True))
            except curses.error:
                pass

    # ------------------------------------------------------- боковая панель --
    def rail_width(self):
        """4 — только иконки, 24 — иконки и названия, 0 — выключена."""
        if self.headless:
            return 0
        return 4 if self.rail_mode == "compact" else 24

    def _rail_view(self, dw):
        """Подокно для экранов со сдвигом вправо на ширину панели."""
        h, w = self.scr.getmaxyx()
        key = (h, w, dw)
        if self._view_win is None or self._view_dims != key:
            try:
                if self._view_win is not None:
                    del self._view_win
            except Exception:
                pass
            self._view_win = curses.newwin(h, max(1, w - dw), 0, dw)
            self._view_win.keypad(True)
            self._view_dims = key
        return self._view_win

    def _draw_rail(self, dw):
        g = self.gl(); add = self.scr.addstr
        h, w = self.scr.getmaxyx()
        compact = self.rail_mode == "compact"
        for y in range(h):
            try:
                add(y, 0, " " * max(0, dw - 1))
                if y:
                    add(y - 1, dw - 1, g["v"], self.c("dim"))
            except curses.error:
                pass
        y = 0
        if compact:
            for line in RAIL_MARK:
                if y >= h: break
                try: add(y, 0, line[:dw - 1].center(dw - 1), self.c("accent"))
                except curses.error: pass
                y += 1
        elif h >= 32:
            left = max(0, (dw - 1 - len(RAIL_LOGO[0])) // 2)
            for line in RAIL_LOGO:
                if y >= h: break
                try: add(y, left, line, self.c("accent"))
                except curses.error: pass
                y += 1
        else:
            # низкий терминал: знак вместо полного логотипа, чтобы влезли экраны
            for line in RAIL_MARK:
                if y >= h: break
                try: add(y, 0, line[:dw - 1].center(dw - 1), self.c("accent"))
                except curses.error: pass
                y += 1
        y += 1
        ids = [sid for sid in SCREENS]
        cur = ids.index(self.screen_id) if self.screen_id in ids else 0
        avail = max(1, h - y - 2)
        first = 0
        if len(ids) > avail:
            first = max(0, min(cur - avail + 1, len(ids) - avail))
        if first > 0:
            try: add(y - 1, 0, " ⋯".ljust(dw - 1), self.c("dim"))
            except curses.error: pass
        for i, sid in enumerate(ids[first:first + avail]):
            row = y + i
            icon = RAIL_ICONS.get(sid, ("•", "*"))[0 if not self.ascii else 1]
            sel = (sid == self.screen_id)
            role = "accent" if sel else "dim"
            if compact:
                text = icon
                try: add(row, 0, text.center(dw - 1), self.c(role, rev=sel))
                except curses.error: pass
            else:
                title = SCREENS[sid]["title"][:dw - 5]
                text = " %s %s" % (icon, title)
                try: add(row, 0, text.ljust(dw - 2), self.c(role, rev=sel))
                except curses.error: pass
        if first + avail < len(ids):
            try: add(min(h - 1, y + avail), 0, " ⋯".ljust(dw - 1), self.c("dim"))
            except curses.error: pass

    def frame(self):
        """Полный кадр: боковая панель, экран, каркас, оверлей."""
        spawn_update_check(self)
        dw = self.rail_width()
        if not dw:
            self._view_win = None
            self.scr.erase()
            self.header()
            try: SCREENS.get(self.screen_id, {}).get("draw", lambda a: None)(self)
            except Exception as e:  # экран не должен ронять программу
                h, w = self.size()
                self.scr.addstr(h // 2, 2, "ошибка экрана: %s" % e, self.c("err"))
            self.footer()
            if self.overlay: self.overlay["fn"]()
            self.scr.noutrefresh(); curses.doupdate()
            return
        # панель рисуется в главном экране; она сама очищает свою зону
        # (0..dw-1). Экран — в отдельном подокне view (dw..w-1): erase() только
        # подокна, чтобы главный экран не затирал его содержимое при doupdate.
        self._draw_rail(dw)
        view = self._rail_view(dw)
        # на всякий случай переставим подокно на нужное место (некоторые
        # curses-реализации сбрасывают позицию после resize)
        try:
            view.mvwin(0, dw)
            view.resize(*self.scr.getmaxyx()[:1], max(1, self.scr.getmaxyx()[1] - dw))
        except curses.error:
            pass
        view.erase()
        real = self.scr
        self.scr = view
        try:
            self.header()
            try: SCREENS.get(self.screen_id, {}).get("draw", lambda a: None)(self)
            except Exception as e:
                h, w = self.size()
                self.scr.addstr(h // 2, 2, "ошибка экрана: %s" % e, self.c("err"))
            self.footer()
            if self.overlay: self.overlay["fn"]()
        finally:
            self.scr = real
        # подокно и главный экран обновляем в одном doupdate; порядок важен:
        # noutrefresh(view) → noutrefresh(scr) → doupdate. Не очищаем главный
        # экран целиком перед этим — иначе его правые пробелы закроют view.
        view.noutrefresh()
        self.scr.noutrefresh()
        curses.doupdate()

    # ---------------------------------------------------------- модалки -----
    def _box(self, y, x, hh, ww, title="", role="dim"):
        g = self.gl(); add = self.scr.addstr
        ww = max(10, min(ww, self.w - 2)); hh = max(3, min(hh, self.h - 2))
        y = max(0, min(y, self.h - hh - 1)); x = max(0, min(x, self.w - ww - 1))
        try:
            add(y, x, g["tl"] + g["h"] * (ww - 2) + g["tr"], self.c(role))
            for i in range(1, hh - 1):
                add(y + i, x, g["v"] + " " * (ww - 2) + g["v"], self.c(role))
            add(y + hh - 1, x, g["bl"] + g["h"] * (ww - 2) + g["br"], self.c(role))
            if title:
                t = " %s " % title
                add(y, x + 2, t[:ww - 4], self.c(role, rev=True) | curses.A_BOLD)
        except curses.error: pass
        return y + 1, x + 1, ww - 2

    def m_input(self, title, default=""):
        """Строка ввода. Esc — отмена (None). В headless возвращает default."""
        if self.headless: return default
        res = [None]; state = {"buf": list(default), "cur": 0}
        hh, ww = 5, min(64, self.w - 6)
        y0 = (self.h - hh) // 2; x0 = (self.w - ww) // 2
        def draw():
            iy, ix, iw = self._box(y0, x0, hh, ww, title, "accent")
            val = "".join(state["buf"])
            self.scr.addstr(iy + 1, ix, val[:iw - 1].ljust(iw - 1))
            self.scr.chgat(iy + 1, ix + min(state["cur"], iw - 2), 1, self.c("sel", rev=True))
            self.scr.addstr(iy + 2, ix, "Enter — ок, Esc — отмена", self.c("dim"))
        self.overlay = {"fn": draw}; self.frame()
        while True:
            k = self.scr.getch()
            if k in (KEY_ESC,): break
            if k == KEY_ENT: res[0] = "".join(state["buf"]); break
            if k in KEY_BS:
                if state["cur"] > 0: state["cur"] -= 1; del state["buf"][state["cur"]]
            elif k == curses.KEY_LEFT: state["cur"] = max(0, state["cur"] - 1)
            elif k == curses.KEY_RIGHT: state["cur"] = min(len(state["buf"]), state["cur"] + 1)
            elif 32 <= k < 256 and len(state["buf"]) < 200:
                state["buf"].insert(state["cur"], chr(k)); state["cur"] += 1
            self.overlay = {"fn": draw}; self.frame()
        self.overlay = None; return res[0]

    def m_confirm(self, title, msg):
        if self.headless: return True
        hh, ww = 6, min(60, self.w - 6)
        y0 = (self.h - hh) // 2; x0 = (self.w - ww) // 2
        def draw():
            iy, ix, iw = self._box(y0, x0, hh, ww, title, "warn")
            self.scr.addstr(iy + 1, ix, msg[:iw - 1])
            self.scr.addstr(iy + 3, ix, "y — да, n/Esc — нет", self.c("dim"))
        self.overlay = {"fn": draw}; self.frame()
        while True:
            k = self.scr.getch()
            if k in (ord("y"), ord("Y"), KEY_ENT): r = True; break
            if k in (ord("n"), ord("N"), KEY_ESC): r = False; break
        self.overlay = None; return r

    def m_info(self, title, lines, role="ok"):
        if self.headless:
            self.smoke_log.append("[%s] %s: %s" % (role, title, " / ".join(str(x) for x in lines)[:200]))
            return
        self.toast(" | ".join(str(x) for x in lines)[:120], role)

    def m_pager(self, title, text):
        """Прокручиваемый просмотр текста. q/Esc — закрыть."""
        lines = str(text).splitlines() or ["(пусто)"]
        if self.headless:
            self.smoke_log.append("[pager] %s: %d строк" % (title, len(lines))); return
        st = {"off": 0}
        def draw():
            hh, ww = self.h - 4, self.w - 6
            iy, ix, iw = self._box(2, 3, hh, ww, title, "accent")
            vis = lines[st["off"]:st["off"] + hh - 3]
            for i, ln in enumerate(vis):
                try: self.scr.addstr(iy + i, ix, ln[:iw - 1])
                except curses.error: pass
            self.scr.addstr(iy + hh - 3, ix, " %s/%d  q — закрыть " % (min(st["off"] + 1, len(lines)), len(lines)), self.c("dim"))
        self.overlay = {"fn": draw}
        while True:
            self.frame()
            k = self.scr.getch()
            if k in (ord("q"), KEY_ESC): break
            if k == curses.KEY_DOWN: st["off"] = min(len(lines) - 1, st["off"] + 1)
            elif k == curses.KEY_UP: st["off"] = max(0, st["off"] - 1)
            elif k == curses.KEY_NPAGE: st["off"] = min(len(lines) - 1, st["off"] + 20)
            elif k == curses.KEY_PPAGE: st["off"] = max(0, st["off"] - 20)
            elif k == curses.KEY_HOME: st["off"] = 0
            elif k == curses.KEY_END: st["off"] = max(0, len(lines) - 1)
        self.overlay = None

    def m_pick(self, title, items):
        """Выбор из списка; возвращает индекс или None."""
        if self.headless: return 0
        st = {"cur": 0, "q": ""}
        hh = min(self.h - 6, max(6, len(items) + 4)); ww = min(70, self.w - 6)
        y0 = (self.h - hh) // 2; x0 = (self.w - ww) // 2
        def match():
            if not st["q"]: return list(items)
            return [it for it in items if fuzzy(st["q"], str(it))]
        def draw():
            m = match()
            iy, ix, iw = self._box(y0, x0, hh, ww, title, "accent")
            for i, it in enumerate(m[:hh - 4]):
                mark = g_mark = self.gl()["rt"] if i == st["cur"] else " "
                try: self.scr.addstr(iy + i, ix, "%s %s" % (mark, str(it)[:iw - 3]),
                                     self.c("sel", rev=(i == st["cur"])))
                except curses.error: pass
            self.scr.addstr(iy + hh - 3, ix, ("фильтр: %s" % st["q"])[:iw - 1], self.c("dim"))
        self.overlay = {"fn": draw}
        while True:
            self.frame()
            k = self.scr.getch(); m = match()
            if k in (KEY_ESC,): r = None; break
            if k == KEY_ENT: r = min(st["cur"], max(0, len(m) - 1)) if m else None; break
            if k in KEY_BS:
                if st["q"]: st["q"] = st["q"][:-1]
            elif k == curses.KEY_UP: st["cur"] = max(0, st["cur"] - 1)
            elif k == curses.KEY_DOWN: st["cur"] = min(max(0, len(m) - 1), st["cur"] + 1)
            elif 32 <= k < 256: st["q"] += chr(k)
            st["cur"] = min(st["cur"], max(0, len(m) - 1))
        self.overlay = None; return r

    def m_browse(self, title, start="", want="any"):
        """Проводник: Enter — войти в каталог / выбрать файл, s — взять каталог,
        h — домой, Esc — отмена. Возвращает путь или None."""
        if self.headless: return start or str(HOME)
        cur = os.path.abspath(os.path.expanduser(start or str(HOME)))
        if not os.path.isdir(cur): cur = os.path.dirname(cur) or str(HOME)
        st = {"cur": 0}
        def entries():
            try: names = sorted(os.listdir(cur))
            except OSError: names = []
            dirs = [n for n in names if os.path.isdir(os.path.join(cur, n))]
            files = [n for n in names if not os.path.isdir(os.path.join(cur, n))]
            out = []
            if os.path.dirname(cur) != cur: out.append("..")
            out += [n + "/" for n in dirs] + files
            return out
        hh = min(self.h - 6, max(8, self.h - 10)); ww = min(84, self.w - 6)
        y0 = (self.h - hh) // 2; x0 = (self.w - ww) // 2
        def draw():
            items = entries()
            iy, ix, iw = self._box(y0, x0, hh, ww, title, "accent")
            try: self.scr.addstr(iy, ix, cur[:iw - 1], self.c("dim"))
            except curses.error: pass
            vis = items[:hh - 5]
            for i, it in enumerate(vis):
                mark = self.gl()["rt"] if i == st["cur"] else " "
                try: self.scr.addstr(iy + 1 + i, ix, "%s %s" % (mark, it[:iw - 3]),
                                     self.c("sel", rev=(i == st["cur"])))
                except curses.error: pass
            self.scr.addstr(iy + hh - 3, ix,
                            "Enter — войти/выбрать · s — этот каталог · h — домой · Esc — отмена",
                            self.c("dim"))
        self.overlay = {"fn": draw}
        while True:
            self.frame()
            k = self.scr.getch(); items = entries()
            st["cur"] = min(st["cur"], max(0, len(items) - 1))
            if k in (KEY_ESC,): r = None; break
            if k in (ord("h"), ord("H")): cur = str(HOME); st["cur"] = 0; continue
            if k in (ord("s"), ord("S")): r = cur; break
            if k == KEY_ENT:
                if not items: continue
                name = items[st["cur"]]
                if name == "..": cur = os.path.dirname(cur); st["cur"] = 0
                elif name.endswith("/"): cur = os.path.join(cur, name[:-1]); st["cur"] = 0
                else: r = os.path.join(cur, name); break
            elif k == curses.KEY_UP: st["cur"] = max(0, st["cur"] - 1)
            elif k == curses.KEY_DOWN: st["cur"] = min(max(0, len(items) - 1), st["cur"] + 1)
            elif k == curses.KEY_NPAGE: st["cur"] = min(max(0, len(items) - 1), st["cur"] + 10)
            elif k == curses.KEY_PPAGE: st["cur"] = max(0, st["cur"] - 10)
        self.overlay = None; return r

    # ------------------------------------------------------ скан (поток) ----
    def pump_scan(self):
        """Забирает вывод идущего скана без блокировки; вызывается из draw."""
        sc = self.scan
        if not sc or sc.get("done"): return
        p = sc["proc"]
        try:
            while True:
                r, _, _ = select.select([p.stdout], [], [], 0)
                if not r: break
                ln = p.stdout.readline()
                if not ln: break
                s = ln.decode("utf-8", "replace").rstrip()
                if s.startswith("THREAT\t"):
                    f = s.split("\t")
                    if len(f) >= 5:
                        self.findings.append({"path": f[1], "name": f[2], "sev": f[3], "typ": f[4], "detail": f[5] if len(f) > 5 else ""})
                        sc["threats"] += 1
                elif s.startswith("PROG\t"): sc["seen"] += 1
                elif s.startswith("DONE\t"):
                    sc["tail"] = s
                    for kv in s.split("\t")[1:]:
                        if "=" in kv:
                            k2, v2 = kv.split("=", 1)
                            try: sc[k2] = int(v2)
                            except ValueError: sc[k2] = v2
                elif sc.get("jsonx") and s and s.startswith("{"):
                    sc["json_tail"] = s
                    try:
                        j = json.loads(s)
                        if isinstance(j, dict):
                            sc["scanned"] = int(j.get("scanned", 0))
                            sc["skipped"] = int(j.get("skipped", 0))
                            sc["threats"] = int(j.get("threats", 0))
                            sc["rc"] = 1 if j.get("threats", 0) or not j.get("ok", True) else 0
                            for f in j.get("findings") or []:
                                self.findings.append({"path": f.get("path", ""), "name": f.get("name", ""),
                                                     "sev": f.get("severity", ""), "typ": f.get("type", ""),
                                                     "detail": f.get("detail", "")})
                    except (ValueError, TypeError):
                        pass
        except (OSError, ValueError): pass
        if p.poll() is not None:
            sc["done"] = True
            if not sc.get("jsonx"):
                sc["rc"] = p.returncode
            sc["dt"] = time.time() - sc["t0"]

# заглушка до части 3/4: SCREENS заполняется в registry (часть 4)
SCREENS = {}

# === ЧАСТЬ 3: обработчики действий и экраны =================================
# h_*(app, **params) — атомарные действия. Реестр ACTIONS (часть 4) ссылается
# сюда по имени. Всё, что открывает модалки, безопасно в --smoke: в headless
# модалки не ждут ввода. Навигация таблиц (стрелки) — вне реестра, она не
# считается «функцией».
import string as _string

def _sel(tbl):
    r = tbl.selrow()
    return r

def _need(tbl):
    """Возвращает выбранную строку или кидает _Empty (ловится в do())."""
    r = _sel(tbl)
    if r is None: raise _Empty("таблица пуста или ничего не выбрано")
    return r

class _Empty(Exception): pass

def _pager_cli(app, args, title, env=None):
    old = {}
    if env:
        for k, v in env.items(): old[k] = os.environ.get(k); os.environ[k] = v
    try: rc, out = cli(args)
    finally:
        if env:
            for k, v in old.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v
    app.m_pager(title, out + "\n[код выхода: %d]" % rc)
    return rc, out

def _fmt_export_ok(path): return "сохранено: %s" % path

# ------------------------------------------------------------ глобальные ----
def h_quit(app): app.quit = True
def h_refresh(app): app.tables.clear(); app.toast("данные перечитаны")

def h_rail_toggle(app):
    """Боковая панель: иконки и названия ↔ только иконки (F2)."""
    app.rail_mode = "compact" if app.rail_mode != "compact" else "full"
    if not app.headless:
        conf_set("tui_rail", app.rail_mode)
    app._view_win = None
    app.toast("панель: %s" % ("только иконки" if app.rail_mode == "compact"
                              else "иконки и названия"))

def h_go(app, screen):
    if screen in SCREENS: app.screen_id = screen
    else: app.toast("нет экрана: %s" % screen, "warn")

def h_help(app):
    out = ["shav TUI %s — все функции (реестр: %d)" % (VERSION, len(ACTIONS)), ""]
    cur = None
    for a in ACTIONS:
        if a["screen"] != cur:
            cur = a["screen"]; out.append(""); out.append("── %s ──" % cur)
        k = a.get("key") or "·"
        out.append("  %-4s %-38s %s" % (k, a["label"][:38], a["id"]))
    out += ["", "Навигация (вне реестра): стрелки/PgUp/PgDn/Home/End, Tab — сайты не используют.",
            "Глобально: ^Q выход · ^R обновить · ^T тема · ^K палитра · ^V мышь · ^A ASCII · ^B звук · ? справка · 1-8 экраны"]
    app.m_pager("Справка — все действия", "\n".join(out))

def h_palette(app):
    items = [(a["id"], "%s · %s" % (a["screen"], a["label"])) for a in ACTIONS]
    app.m_palette(items)

def h_about(app):
    app.m_pager("О программе", "shav %s — сигнатурный антивирус: ядра Rust/C++/Python,\n"
                 "связка на sh, TUI на curses.\n\nЭкранов: %d · действий в реестре: %d · тем: %d\n"
                 "Конфиг: %s\nБаза: %s\nСостояние: %s\n" % (VERSION, len(SCREENS), len(ACTIONS), len(THEMES), CONF, DBF, STATE))

def h_license(app):
    p = os.path.join(APP_DIR, "LICENSE")
    try: app.m_pager("Лицензия (MIT)", open(p, encoding="utf-8").read())
    except OSError: app.m_info("Лицензия", ["файл LICENSE не найден"], "warn")

def h_theme_set(app, name):
    app.set_theme(name); conf_set("tui_theme", name); app.toast("тема: %s" % name)

def h_theme_next(app, d=1):
    i = THEME_ORDER.index(app.theme); h_theme_set(app, THEME_ORDER[(i + d) % len(THEME_ORDER)])

def h_theme_random(app): h_theme_set(app, __import__("random").choice(THEME_ORDER))

def h_mouse_toggle(app):
    try:
        if app.mouse_on: curses.mousemask(0); app.mouse_on = False
        else: curses.mousemask(curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION); app.mouse_on = True
        app.toast("мышь: %s" % ("вкл" if app.mouse_on else "выкл"))
    except curses.error: app.toast("мышь недоступна", "warn")

def h_ascii_toggle(app): app.ascii = not app.ascii; app.toast("рамки: %s" % ("ASCII" if app.ascii else "Unicode"))
def h_bell_toggle(app): app.bell = not app.bell; app.toast("звук: %s" % ("вкл" if app.bell else "выкл"))

def h_version_info(app):
    _, out = cli(["version"]); _, dbv = cli(["db", "info"])
    app.m_pager("Версии", "пускач: shav %s\nядро (пускач): %s\n\n%s" % (VERSION, out.strip(), dbv.strip()))

def h_doc(app, name):
    p = os.path.join(DOCS if name != "README" else APP_DIR, name + (".md" if name != "README" else ".md"))
    if not os.path.exists(p): app.m_info("Документация", ["нет файла: %s" % p], "warn"); return
    app.m_pager(name, open(p, encoding="utf-8", errors="replace").read())

def h_selftest(app): _pager_cli(app, ["selftest"], "Selftest")
def h_doctor(app): _pager_cli(app, ["doctor"], "Doctor")
def h_engine_status(app):
    rows = []
    for eng in ("py", "rs", "cpp"):
        rc, out = cli(["version"], env=None)
        rows.append("%s: %s" % (eng, out.strip().splitlines()[:1]))
    app.m_pager("Ядра", "\n".join("%s\n  default: %s" % (r[0], r[1]) for r in [ (r[0], r[1]) for r in rows]) or "(пусто)")

def h_update_check(app): _pager_cli(app, ["update-check"], "Проверка обновлений")

def h_notify_test(app):
    cmd = conf_get("notify_cmd", "")
    if not cmd: app.m_info("Уведомления", ["notify_cmd не задан — некому отправлять"], "warn"); return
    env = dict(os.environ); env["SHAV_NOTIFY_MSG"] = "shav TUI: тестовое уведомление"
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, env=env, timeout=20, stdin=subprocess.DEVNULL)
    app.m_info("Уведомления", ["команда выполнена, код %d" % p.returncode],
               "ok" if p.returncode == 0 else "err")

def h_conf_backup(app):
    try: shutil.copy2(CONF, CONF + ".user-bak"); app.toast("копия: " + CONF + ".user-bak")
    except OSError as e: app.toast(str(e), "err")

def h_conf_restore(app):
    b = CONF + ".user-bak"
    if not os.path.exists(b): app.m_info("Восстановление", ["копии нет: " + b], "warn"); return
    if app.m_confirm("Восстановить конфиг", "Текущий конфиг будет заменён копией?"):
        shutil.copy2(b, CONF); app.toast("конфиг восстановлен из копии")

def h_conf_validate(app):
    known = {k for k, _ in read_conf()}
    valid = set(CONF_KEYS) | {"tui_theme", "db_update_sha256"}
    alien = sorted(known - valid)
    if alien: app.m_info("Проверка конфига", ["незнакомые ключи: " + ", ".join(alien)], "warn")
    else: app.m_info("Проверка конфига", ["все %d ключей знакомы" % len(known)], "ok")

def h_conf_editor(app):
    ed = os.environ.get("EDITOR", "vi")
    if app.headless: app.smoke_log.append("[editor] " + ed); return
    curses.endwin(); os.system(ed + " '" + CONF + "'"); curses.doupdate(); app.toast("конфиг отредактирован")

def h_path_show(app, label, path): app.m_info(label, [path])

def h_cache_clear(app):
    n = 0
    for p in glob.glob(os.path.join(STATE, "**", "*cache*"), recursive=True):
        try: os.remove(p); n += 1
        except OSError: pass
    app.m_info("Кэш вердиктов", ["удалено файлов: %d" % n])

def h_exports_show(app): app.m_info("Экспорт", ["каталог: " + EXPORTS])
def h_exports_purge(app):
    if app.m_confirm("Очистить экспорт", "Удалить все выгрузки в " + EXPORTS + "?"):
        n = 0
        for p in glob.glob(os.path.join(EXPORTS, "*")):
            try: os.remove(p); n += 1
            except OSError: pass
        app.toast("удалено файлов: %d" % n)

def h_sysinfo(app, kind):
    if kind == "loadavg":
        try: l = open("/proc/loadavg").read().split()[:3]
        except OSError: l = ["?", "?", "?"]
        app.m_info("Нагрузка", ["loadavg: " + ", ".join(l)])
    elif kind == "mem":
        try:
            d = {ln.split(":")[0]: int(ln.split()[1]) for ln in open("/proc/meminfo") if ":" in ln}
            app.m_info("Память", ["всего: %s" % human(d.get("MemTotal", 0) * 1024),
                                  "доступно: %s" % human(d.get("MemAvailable", 0) * 1024)])
        except OSError: app.m_info("Память", ["/proc/meminfo недоступен"], "warn")
    elif kind == "disk":
        u = shutil.disk_usage(HOME)
        app.m_info("Диск (HOME)", ["занято %s из %s, свободно %s" % (human(u.used), human(u.total), human(u.free))])
    elif kind == "term":
        app.m_info("Терминал", ["TERM=%s" % os.environ.get("TERM", "?"), "размер: %dx%d" % (app.w, app.h),
                                "unicode: %s" % (not app.ascii), "цвет: %s" % app.use_color])
    elif kind == "uptime":
        try:
            up = int(float(open("/proc/uptime").read().split()[0]))
            app.m_info("Uptime", ["%d ч %d мин" % (up // 3600, up % 3600 // 60)])
        except OSError: app.m_info("Uptime", ["недоступно"], "warn")

# ------------------------------------------------------------------ скан ----
def h_scan_start(app, quar=False, jsonx=False):
    if app.scan and not app.scan.get("done"): app.toast("скан уже идёт", "warn"); return
    path = app.scan_path or HOME
    args = [SHAV_BIN, "scan", path]
    if quar: args.append("--quarantine")
    if jsonx: args.append("--json")
    if app.scan_gate: args += ["--fail-on", app.scan_gate]
    app.findings = []
    if app.headless:
        app.smoke_log.append("[scan] %s %s" % (path, " ".join(args[3:]))); return
    try:
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL)
    except OSError as e:
        app.toast("не удалось запустить: %s" % e, "err"); return
    app.scan = {"proc": p, "path": path, "t0": time.time(), "threats": 0, "seen": 0,
                "done": False, "rc": None, "quar": quar, "jsonx": jsonx, "tail": ""}
    app.push_hist(path); app.toast("скан запущен: " + path)
    cli(["logs", "line", "scan", "TUI: скан %s%s" % (path, " (в карантин)" if quar else "")],
        timeout=20)

def h_scan_cancel(app):
    sc = app.scan
    if sc and not sc.get("done"):
        try: sc["proc"].terminate()
        except OSError: pass
        app.toast("скан остановлен", "warn")
    else: app.toast("скан не запущен", "warn")

def h_scan_path_input(app):
    v = app.m_input("Путь для скана", app.scan_path or HOME)
    if v: app.scan_path = v.strip(); app.toast("путь: " + app.scan_path)

def h_scan_browse(app):
    v = app.m_browse("Обзор: выбери файл или каталог", app.scan_path or str(HOME))
    if v: app.scan_path = v; app.toast("путь: " + v)

def h_scan_preset(app, path): app.scan_path = path; app.toast("путь: " + path)

def h_scan_hist(app, i=0):
    if not app.scan_history: app.m_info("История", ["пуста"], "warn"); return
    if i and i <= len(app.scan_history): h_scan_preset(app, app.scan_history[i - 1]); return
    v = app.m_pick("История путей", app.scan_history)
    if v is not None: h_scan_preset(app, app.scan_history[v])

def h_scan_gate_cycle(app):
    order = [None] + list(SEVS)
    cur = app.scan_gate
    app.scan_gate = order[(order.index(cur) + 1) % len(order)]
    app.toast("порог --fail-on: %s" % (app.scan_gate or "выкл"))

def h_scan_exclude_edit(app):
    v = app.m_input("scan_exclude (через запятую)", conf_get("scan_exclude", ""))
    if v is not None: conf_set("scan_exclude", v); app.toast("scan_exclude сохранён")

def h_scan_exclude_add_current(app):
    cur = app.scan_path or ""
    if not cur: app.toast("путь не задан", "warn"); return
    ex = [x for x in conf_get("scan_exclude", "").split(",") if x]
    if cur not in ex: ex.append(cur)
    conf_set("scan_exclude", ",".join(ex)); app.toast("добавлено в исключения: " + cur)

def h_scan_maxmb_edit(app):
    v = app.m_input("scan_max_file_mb", conf_get("scan_max_file_mb", "200"))
    if v is not None:
        if not v.isdigit(): app.toast("нужно число", "err"); return
        conf_set("scan_max_file_mb", v); app.toast("scan_max_file_mb=" + v)

def h_scan_show_last(app):
    rows = load_log_rows()
    if not rows: app.m_info("Последний скан", ["журнал пуст"], "warn"); return
    app.m_pager("Последний скан", json.dumps(rows[-1], ensure_ascii=False, indent=1))

# --------------------------------------------------------------- угрозы -----
def h_t_sev(app, sev=None): app.t("threats").f_sev = sev; app.toast("фильтр sev: %s" % (sev or "выкл"))
def h_t_typ(app, typ=None): app.t("threats").f_typ = typ; app.toast("фильтр тип: %s" % (typ or "выкл"))
def h_t_clear(app): app.t("threats").clear_filters(); app.toast("фильтры сброшены")
def h_t_sort(app, key): t = app.t("threats"); t.toggle_sort(key); app.toast("сорт: %s %s" % (key, "↓" if t.sort_rev else "↑"))
def h_t_search(app):
    v = app.m_input("Поиск по угрозам", app.t("threats").search)
    if v is not None: app.t("threats").search = v
def h_t_onlyheur(app):
    t = app.t("threats"); t.f_typ = None if t.f_typ == "heur" else "heur"
    app.toast("только эвристика: %s" % (t.f_typ == "heur"))

def h_t_quar_one(app):
    try:
        r = _need(app.t("threats"))
    except _Empty as e: app.toast(str(e), "warn"); return
    rc, out = cli(["scan", r["path"], "--quarantine", "--max-mb", "1"])
    app.m_info("Карантин", [out.strip().splitlines()[-1] if out.strip() else "код %d" % rc],
               "ok" if rc == 0 else "err")
    app.tables.get("quar") and app.tables.__delitem__("quar")

def h_t_quar_all(app):
    t = app.t("threats"); m = t.matched()
    if not m: app.toast("нечего отправлять", "warn"); return
    if not app.m_confirm("Карантин", "Отправить все %d найденных файлов?" % len(m)): return
    ok = 0
    for r in m:
        rc, _ = cli(["scan", r["path"], "--quarantine", "--max-mb", "1"])
        ok += rc == 0
    app.m_info("Карантин", ["отправлено: %d из %d" % (ok, len(m))], "ok" if ok == len(m) else "warn")

def h_t_detail(app):
    try: r = _need(app.t("threats"))
    except _Empty as e: app.toast(str(e), "warn"); return
    app.m_pager("Угроза: %s" % r["name"], json.dumps(r, ensure_ascii=False, indent=1))

def h_t_raw(app):
    if not app.findings: app.m_info("Угрозы", ["скан ещё не запускался в этой сессии"], "warn"); return
    app.m_pager("Сырые находки", "\n".join(json.dumps(r, ensure_ascii=False) for r in app.findings))

def h_t_copy(app, field):
    try: r = _need(app.t("threats"))
    except _Empty as e: app.toast(str(e), "warn"); return
    p = os.path.join(EXPORTS, "value.txt")
    open(p, "w", encoding="utf-8").write(str(r.get(field, "")))
    app.m_info("Скопировано", [str(r.get(field, ""))[:80], "→ " + p])

def h_t_export(app, fmt):
    p = app.t("threats").export(fmt); app.m_info("Экспорт угроз", [_fmt_export_ok(p)])

# --- карантин ----------------------------------------------------------
def h_q_restore(app):
    try: r = _need(app.t("quar"))
    except _Empty as e: app.toast(str(e), "warn"); return
    rc, out = cli(["quarantine", "restore", r["id"]])
    app.m_info("Карантин", [out.strip() or "код %d" % rc], "ok" if rc == 0 else "err")
    app.tables.pop("quar", None)

def h_q_restore_all(app):
    m = app.t("quar").matched()
    if not m: app.toast("карантин пуст", "warn"); return
    if not app.m_confirm("Карантин", "Вернуть все %d файлов?" % len(m)): return
    ok = sum(cli(["quarantine", "restore", r["id"]])[0] == 0 for r in m)
    app.m_info("Карантин", ["возвращено: %d из %d" % (ok, len(m))])
    app.tables.pop("quar", None)

def h_q_purge_one(app):
    try: r = _need(app.t("quar"))
    except _Empty as e: app.toast(str(e), "warn"); return
    if not app.m_confirm("Удалить из карантина", str(r.get("orig", ""))[:60]): return
    try: os.remove(os.path.join(QDIR, r["id"]))
    except OSError as e: app.toast(str(e), "err"); return
    try:
        rows = [ln for ln in open(QMAN, encoding="utf-8", errors="replace") if not ln.startswith(r["id"] + "|")]
        open(QMAN, "w", encoding="utf-8").writelines(rows)
    except OSError: pass
    app.toast("удалено: " + r["id"]); app.tables.pop("quar", None)

def h_q_purge_all(app):
    if not app.m_confirm("Карантин", "Удалить ВСЁ содержимое карантина без возврата?"): return
    rc, out = cli(["quarantine", "purge"])
    app.m_info("Карантин", [out.strip() or "код %d" % rc]); app.tables.pop("quar", None)

def h_q_info(app):
    try: r = _need(app.t("quar"))
    except _Empty as e: app.toast(str(e), "warn"); return
    f = os.path.join(QDIR, r["id"])
    info = {"в карантине": os.path.exists(f), "исходный путь": r["orig"], "время": r["ts"], "id": r["id"]}
    if os.path.exists(f):
        st = os.stat(f); info["размер"] = human(st.st_size); info["права"] = oct(st.st_mode & 0o777)
    app.m_pager("Файл в карантине", json.dumps(info, ensure_ascii=False, indent=1))

def h_q_dir(app): h_path_show(app, "Каталог карантина", QDIR)
def h_q_sort(app, key): t = app.t("quar"); t.toggle_sort(key); app.toast("сорт: %s" % key)
def h_q_search(app):
    v = app.m_input("Поиск по карантину", app.t("quar").search)
    if v is not None: app.t("quar").search = v
def h_q_export(app, fmt):
    p = app.t("quar").export(fmt); app.m_info("Экспорт карантина", [_fmt_export_ok(p)])
def h_q_verify(app):
    m = app.t("quar").matched()
    miss = [r["id"] for r in m if not os.path.exists(os.path.join(QDIR, r["id"]))]
    app.m_info("Проверка карантина", ["записей: %d, файлов нет: %d" % (len(m), len(miss))] +
               (["нет файлов: " + ", ".join(miss[:5])] if miss else []), "ok" if not miss else "warn")

# --- база ----------------------------------------------------------------
def h_db_search(app):
    v = app.m_input("Поиск по базе", app.t("db").search)
    if v is not None: app.t("db").search = v
def h_db_ftype(app, typ=None): app.t("db").f_typ = typ; app.toast("тип: %s" % (typ or "все"))
def h_db_fsev(app, sev=None): app.t("db").f_sev = sev; app.toast("sev: %s" % (sev or "все"))
def h_db_clear(app): app.t("db").clear_filters(); app.toast("фильтры сброшены")
def h_db_sort(app, key): t = app.t("db"); t.toggle_sort(key); app.toast("сорт: %s" % key)
def h_db_reload(app): app.tables.pop("db", None); app.toast("база перечитана")

def h_db_add(app, kind):
    title = {"hash": "sha256 хэш", "sig": "regex по содержимому", "name": "regex по имени файла"}[kind]
    v = app.m_input("Значение (%s)" % title, "")
    if not v: return
    n = app.m_input("Имя сигнатуры", "")
    if not n: return
    rc, out = cli(["db", "add-" + kind, v, n])
    app.m_info("База", [out.strip().splitlines()[-1] if out.strip() else "код %d" % rc],
               "ok" if rc == 0 else "err")
    app.tables.pop("db", None)

def h_db_add_file(app):
    v = app.m_input("Путь файла (хэш возьмём сами)", "")
    if not v or not os.path.exists(v): app.toast("файл не найден", "err"); return
    import hashlib
    hv = hashlib.sha256(open(v, "rb").read()).hexdigest()
    n = app.m_input("Имя сигнатуры", os.path.basename(v))
    if not n: return
    rc, out = cli(["db", "add-hash", hv, n])
    app.m_info("База", [hv[:16] + "…", out.strip() or "код %d" % rc], "ok" if rc == 0 else "err")
    app.tables.pop("db", None)

def h_db_delete(app):
    try: r = _need(app.t("db"))
    except _Empty as e: app.toast(str(e), "warn"); return
    if not app.m_confirm("Удалить сигнатуру", "%s | %s" % (r["typ"], r["name"][:40])): return
    try:
        lines = open(DBF, encoding="utf-8").readlines()
    except OSError as e: app.toast(str(e), "err"); return
    keep, hit = [], False
    for ln in lines:
        p = ln.rstrip("\n").split("|")
        if (not hit and len(p) >= 3 and p[0] == r["typ"] and p[-1] == r["name"]
                and (r["sev"] == "?" or (len(p) >= 4 and p[-2] == r["sev"]))):
            hit = True; continue
        keep.append(ln)
    if not hit: app.toast("строка не найдена", "warn"); return
    shutil.copy2(DBF, DBF + ".bak"); open(DBF, "w", encoding="utf-8").writelines(keep)
    app.toast("сигнатура удалена"); app.tables.pop("db", None)

def h_db_verify(app): _pager_cli(app, ["db", "verify"], "Проверка базы")
def h_db_stats(app):
    rows = load_db_rows()
    by_t = {t: sum(r["typ"] == t for r in rows) for t in "HRF"}
    by_s = {s: sum(r["sev"] == s for r in rows) for s in SEVS}
    txt = ("всего: %d\nхэшей: %d\nregex: %d\nимён: %d\n\n" %
           (len(rows), by_t["H"], by_t["R"], by_t["F"]))
    app.m_pager("Статистика базы", txt + "\n".join("%s: %d" % kv for kv in by_s.items()))

def h_db_export(app, fmt):
    p = app.t("db").export(fmt); app.m_info("Экспорт базы", [_fmt_export_ok(p)])

def h_db_sign(app): _pager_cli(app, ["db", "sign", DBF], "Подпись базы")
def h_db_keygen(app): _pager_cli(app, ["db", "keygen"], "Новая пара ключей")
def h_db_pubkey_show(app): h_path_show(app, "Публичный ключ в конфиге", conf_get("db_update_pubkey", "(не задан)"))
def h_db_raw(app):
    try: app.m_pager("База (первые 100 строк)", "".join(open(DBF, encoding="utf-8", errors="replace").readlines()[:100]))
    except OSError as e: app.toast(str(e), "err")

def h_db_clamav_import(app):
    v = app.m_input("Файлы баз ClamAV (*.hdb,*.ndb… через пробел)", "")
    if not v: return
    rc, out = cli(["import-clamav"] + v.split() + ["--merge"])
    app.m_pager("Импорт ClamAV", out + "\n[код %d]" % rc); app.tables.pop("db", None)

# --- обновление базы -------------------------------------------------------
def h_u_now(app): _pager_cli(app, ["db", "update"], "Обновление базы"); app.tables.pop("db", None)
def h_u_delta(app): _pager_cli(app, ["db", "update", "--delta"], "Дельта-обновление"); app.tables.pop("db", None)
def h_u_check(app): h_update_check(app)

_UKEYS = ("db_update_url", "db_update_mirrors", "db_update_pubkey", "manifest_url", "db_update_sha256")
def h_u_edit(app, key):
    if key not in _UKEYS: app.toast("неизвестный ключ", "err"); return
    v = app.m_input(key, conf_get(key, ""))
    if v is not None: conf_set(key, v.strip()); app.toast(key + " сохранён")
def h_u_reset(app, key):
    if key in _UKEYS: conf_set(key, ""); app.toast(key + " очищен")
def h_u_toggle_serverhash(app):
    cur = conf_get("db_update_sha256", "")
    if cur:
        conf_set("db_update_sha256", ""); app.toast("pin снят: хэш берётся с сервера (.sha256)")
    else:
        import hashlib
        try: hv = hashlib.sha256(open(DBF, "rb").read()).hexdigest()
        except OSError: app.toast("база не читается", "err"); return
        conf_set("db_update_sha256", hv); app.toast("pin: " + hv[:16] + "…")
def h_u_view_manifest(app):
    rc, out = cli(["update-check", "--json"])
    app.m_pager("manifest.json (с сервера)", out + "\n[код %d]" % rc)
def h_u_ping(app):
    rc, out = cli(["update-check"])
    ok = "актуальна" in out or "доступна" in out
    app.m_info("Сервер обновлений", [out.strip().splitlines()[-1] if out.strip() else "код %d" % rc],
               "ok" if ok else "warn")
def h_u_show_url(app): h_path_show(app, "db_update_url", conf_get("db_update_url", "(не задан)"))

# --- расписание --------------------------------------------------------------
def h_s_status(app, unit):
    if shutil.which("systemctl"):
        _pager_cli(app, [], "%s.timer" % unit) if False else None
        p = subprocess.run(["systemctl", "--user", "status", "shav-" + unit + ".timer"],
                           capture_output=True, text=True, timeout=20)
        app.m_pager("shav-%s.timer" % unit, (p.stdout + p.stderr) + "\n[код %d]" % p.returncode)
    else:
        app.m_info("Таймеры", ["systemd недоступен (Termux?) — см. подсказку cron (клавиша c)"], "warn")

def _sysctl(args):
    return subprocess.run(["systemctl", "--user"] + args, capture_output=True, text=True, timeout=30)

def h_s_enable(app, unit):
    if not shutil.which("systemctl"): app.toast("systemd недоступен — используй cron (клавиша c)", "warn"); return
    p = _sysctl(["enable", "--now", "shav-" + unit + ".timer"])
    app.m_info("Таймер", ["%s: %s" % (unit, (p.stdout + p.stderr).strip() or "включён")], "ok" if p.returncode == 0 else "err")
def h_s_disable(app, unit):
    if not shutil.which("systemctl"): app.toast("systemd недоступен", "warn"); return
    p = _sysctl(["disable", "--now", "shav-" + unit + ".timer"])
    app.m_info("Таймер", ["%s: %s" % (unit, (p.stdout + p.stderr).strip() or "выключен")], "ok" if p.returncode == 0 else "warn")

def h_s_show_unit(app, unit):
    p = os.path.join(HOME, ".config", "systemd", "user", "shav-%s.timer" % unit)
    if not os.path.exists(p): app.m_info("Юнит", ["не найден: " + p], "warn"); return
    app.m_pager(p, open(p, encoding="utf-8").read())
def h_s_cron_hint(app):
    app.m_pager("Cron (Termux/без systemd)",
                "# crontab -e (pkg install cronie termux-services; sv-enable crond)\n"
                "30 4 * * * $HOME/.local/bin/shav db update\n"
                "0 3 * * 5 $HOME/.local/bin/shav scan $HOME --quarantine\n")
def h_s_units_paths(app): h_path_show(app, "Юниты таймеров", os.path.join(HOME, ".config", "systemd", "user"))

# --- конфиг -------------------------------------------------------------------
CONF_KEYS = ("scan_max_file_mb", "regex_max_kb", "on_detect_action", "scan_exclude",
             "scan_heuristics", "scan_cache", "engine_default", "color", "db_update_url",
             "manifest_url", "db_update_mirrors", "db_update_pubkey", "notify_cmd", "notify_on")
CONF_DOC = {
    "scan_max_file_mb": "Макс. размер файла для проверки, МБ",
    "regex_max_kb": "Сколько КБ содержимого проверять regex-сигнатурами",
    "on_detect_action": "report — только отчёт; quarantine — сразу в карантин",
    "scan_exclude": "Паттерны имён через запятую, которые не сканировать",
    "scan_heuristics": "Эвристики через запятую: entropy,elf,zip,tar,dbl",
    "scan_cache": "Кэш вердиктов: 1 вкл, 0 выкл",
    "engine_default": "Ядро скана по умолчанию: py | rs | custom:/путь",
    "color": "Цвет TUI/CLI: yes | no | auto",
    "db_update_url": "URL базы сигнатур для db update",
    "manifest_url": "URL manifest.json для update-check",
    "db_update_mirrors": "Зеркала через запятую (используются при сбое основного)",
    "db_update_pubkey": "Hex публичного ключа Ed25519 — база без верной подписи откатится",
    "db_update_sha256": "Pin sha256 базы; пусто — брать .sha256 с сервера",
    "notify_cmd": "Команда уведомлений, текст приходит в $SHAV_NOTIFY_MSG",
    "notify_on": "threats | always | never",
}
CONF_DEFAULTS = {"scan_max_file_mb": "200", "regex_max_kb": "512", "on_detect_action": "report",
                 "scan_exclude": "", "scan_heuristics": "entropy,elf,zip,tar,dbl", "scan_cache": "1",
                 "engine_default": "py", "color": "auto", "db_update_url": "", "manifest_url": "",
                 "db_update_mirrors": "", "db_update_pubkey": "", "notify_cmd": "", "notify_on": "threats"}

def h_c_edit_key(app, key):
    v = app.m_input(key + " — " + CONF_DOC.get(key, ""), conf_get(key, ""))
    if v is None: return
    if key in ("scan_max_file_mb", "regex_max_kb") and not v.isdigit():
        app.toast("нужно число", "err"); return
    conf_set(key, v.strip()); app.toast(key + "=" + (v.strip() or "(пусто)")); app.tables.pop("conf", None)

def h_c_edit_sel(app):
    try: r = _need(app.t("conf"))
    except _Empty as e: app.toast(str(e), "warn"); return
    h_c_edit_key(app, r["k"])

def h_c_toggle(app, key):
    cur = conf_get(key, "")
    new = "0" if cur not in ("0", "no") else "1"
    conf_set(key, new); app.toast("%s=%s" % (key, new)); app.tables.pop("conf", None)

def h_c_cycle(app, key):
    cycles = {"on_detect_action": ["report", "quarantine"],
              "notify_on": ["threats", "always", "never"],
              "engine_default": ["py", "rs", "custom:"],
              "color": ["auto", "yes", "no"]}
    cyc = cycles.get(key)
    if not cyc: app.toast("ключ не циклический", "warn"); return
    cur = conf_get(key, cyc[0])
    nxt = cyc[(cyc.index(cur) + 1) % len(cyc)] if cur in cyc else cyc[0]
    if key == "engine_default" and nxt == "custom:":
        p = app.m_input("Путь к своему ядру", "")
        if not p: return
        nxt = "custom:" + p
    conf_set(key, nxt); app.toast("%s=%s" % (key, nxt)); app.tables.pop("conf", None)

def h_c_preset(app, preset):
    sets = {"strict": {"on_detect_action": "quarantine", "scan_heuristics": "entropy,elf,zip,tar,dbl",
                       "scan_max_file_mb": "500", "scan_cache": "1"},
            "balanced": {"on_detect_action": "report", "scan_heuristics": "entropy,zip,dbl",
                         "scan_max_file_mb": "200", "scan_cache": "1"},
            "permissive": {"on_detect_action": "report", "scan_heuristics": "", "scan_cache": "0"}}
    for k, v in sets[preset].items(): conf_set(k, v)
    app.m_info("Профиль конфига", ["применён: " + preset, "изменено ключей: %d" % len(sets[preset])])
    app.tables.pop("conf", None)

def h_c_reset_key(app, key): conf_set(key, CONF_DEFAULTS.get(key, "")); app.toast(key + " сброшен")
def h_c_reset_sel(app):
    try: r = _need(app.t("conf"))
    except _Empty as e: app.toast(str(e), "warn"); return
    h_c_reset_key(app, r["k"])
def h_c_reset_all(app):
    if not app.m_confirm("Конфиг", "Сбросить ВСЕ ключи к значениям по умолчанию?"): return
    for k, v in CONF_DEFAULTS.items(): conf_set(k, v)
    app.toast("конфиг сброшен"); app.tables.pop("conf", None)
def h_c_help_sel(app):
    try: r = _need(app.t("conf"))
    except _Empty as e: app.toast(str(e), "warn"); return
    app.m_info("Ключ: " + r["k"], [CONF_DOC.get(r["k"], "нет описания"),
                                    "по умолчанию: '%s'" % CONF_DEFAULTS.get(r["k"], "?")])
def h_c_export(app):
    p = os.path.join(EXPORTS, "shav.conf.copy")
    shutil.copy2(CONF, p); app.m_info("Экспорт конфига", [_fmt_export_ok(p)])
def h_c_diff(app):
    lines = ["Ключ                       значение        (по умолчанию)"]
    for k, d in CONF_DEFAULTS.items():
        v = conf_get(k, d)
        if v != d: lines.append("%-26s %-14s (%s)" % (k, v or "(пусто)", d or "(пусто)"))
    app.m_pager("Отличия от профиля balanced/умолчаний", "\n".join(lines) or "всё по умолчанию")
def h_conf_show(app): h_path_show(app, "Конфиг", CONF)

# --- журнал --------------------------------------------------------------------
def h_l_filter(app, mode): t = app.t("logs"); t.f_mode = None if mode == "all" else mode; app.toast("фильтр: " + mode)
def h_l_range(app, mode):
    t = app.t("logs"); t.f_mode = {"all": None, "today": "today", "week": "week"}[mode]; app.toast("период: " + mode)
def h_l_sort(app, key): t = app.t("logs"); t.toggle_sort(key); app.toast("сорт: %s" % key)
def h_l_search(app):
    v = app.m_input("Поиск по журналу", app.t("logs").search)
    if v is not None: app.t("logs").search = v
def h_l_detail(app):
    try: r = _need(app.t("logs"))
    except _Empty as e: app.toast(str(e), "warn"); return
    app.m_pager("Скан %s" % r.get("ts", "?"), json.dumps(r, ensure_ascii=False, indent=1))
def h_l_raw(app):
    if not os.path.exists(LOGF): app.toast("журнала ещё нет", "warn"); return
    app.m_pager("scan.jsonl (хвост 200)", "".join(open(LOGF, encoding="utf-8", errors="replace").readlines()[-200:]))
def h_l_export(app, fmt):
    p = app.t("logs").export(fmt); app.m_info("Экспорт журнала", [_fmt_export_ok(p)])
def h_l_clear(app):
    if not app.m_confirm("Журнал", "Стереть scan.jsonl целиком?"): return
    open(LOGF, "w").close(); app.tables.pop("logs", None); app.toast("журнал очищен")
def h_l_tail(app): h_l_raw(app)
def h_l_dir(app): h_path_show(app, "Каталог журналов", os.path.dirname(LOGF))

# --- doctor ---------------------------------------------------------------------
def h_d_probe(app, eng):
    rc, out = cli(["version"])  # пускач сам покажет выбранное ядро
    rc2, out2 = cli(["selftest"])
    app.m_info("Ядро %s" % eng, [out.strip().splitlines()[0] if out.strip() else "?",
                                  out2.strip().splitlines()[-1] if out2.strip() else "selftest: ?"],
               "ok" if rc2 == 0 else "warn")
def h_d_path(app, which):
    m = {"conf": CONF, "db": DBF, "state": STATE, "quar": QDIR, "logs": LOGF, "exports": EXPORTS}
    h_path_show(app, "Путь: " + which, m.get(which, "?"))

# --- конструктор ядер (forge) ------------------------------------------------
FORGE_MODS = [
    ("hash_scan", "sha256-хэши", True), ("regex_content", "regex по содержимому", True),
    ("filename_regex", "regex по имени", True), ("progress", "PROG для TUI", True),
    ("selftest", "самопроверка", True), ("entropy", "энтропия (упаковщики)", False),
    ("elf_heuristic", "ELF W+X сегменты", False), ("dbl_ext", "двойное расширение", False),
    ("zip_scan", "скан внутри ZIP", False), ("tar_scan", "скан внутри tar", False),
    ("verdict_cache", "кэш вердиктов (sqlite)", False), ("net_update", "сеть: обновление базы", False),
    ("quarantine", "автономный карантин", False),
]
def _forge_sel(app): return app.forge["sel"]

def h_f_lang(app, lang): app.forge["lang"] = lang; app.toast("язык ядра: " + lang)
def h_f_toggle(app, mod):
    sel = _forge_sel(app)
    if mod in sel: sel.remove(mod); app.toast("модуль выключен: " + mod)
    else: sel.append(mod); app.toast("модуль включён: " + mod)
def h_f_name(app):
    v = app.m_input("Имя ядра", app.forge["name"])
    if v: app.forge["name"] = v.strip()
def h_f_generate(app, build=False, test=False, setdef=False):
    args = [sys.executable, os.path.join(APP_DIR, "tools", "coreforge.py"),
            "--lang", app.forge["lang"], "--modules", ",".join(_forge_sel(app)),
            "--name", app.forge["name"], "--out", os.path.join(EXPORTS, app.forge["name"])]
    if build: args.append("--build")
    if test: args.append("--test")
    if setdef: args.append("--set-default")
    if app.headless: app.smoke_log.append("[forge] %s" % " ".join(args[4:])); return
    p = subprocess.run(args, capture_output=True, text=True, timeout=280, stdin=subprocess.DEVNULL)
    app.m_pager("Конструктор: %s (%d модулей)" % (app.forge["lang"], len(_forge_sel(app))),
                (p.stdout + p.stderr) + "\n[код %d]" % p.returncode)
def h_f_dir(app): h_path_show(app, "Каталог шаблонов", os.path.join(APP_DIR, "forge", "templates"))
def h_f_tpl(app, lang): h_path_show(app, "Шаблон %s" % lang, os.path.join(APP_DIR, "forge", "templates"))

# --- ядро-движок / уведомления / ключи / плагины -----------------------------
def h_e_set(app, eng):
    if eng == "custom":
        p = app.m_input("Путь к своему ядру", conf_get("engine_default", "custom:")[8:] or "")
        if not p: return
        conf_set("engine_default", "custom:" + p); app.toast("ядро: custom:" + p); return
    conf_set("engine_default", eng); app.toast("ядро по умолчанию: " + eng)

def h_e_probe(app, eng):
    old = os.environ.get("SHAV_ENGINE"); os.environ["SHAV_ENGINE"] = eng
    try: rc, out = cli(["version"])
    finally:
        if old is None: os.environ.pop("SHAV_ENGINE", None)
        else: os.environ["SHAV_ENGINE"] = old
    app.m_info("Ядро %s" % eng, [out.strip() or "код %d" % rc], "ok" if rc == 0 else "warn")

def h_e_test_scan(app): _pager_cli(app, ["selftest"], "Selftest выбранного ядра")
def h_e_show_default(app): h_path_show(app, "engine_default", conf_get("engine_default", "py"))
def h_e_edit_custom(app): h_e_set(app, "custom")

def h_n_set(app, mode): conf_set("notify_on", mode); app.toast("notify_on=" + mode)
def h_n_edit_cmd(app):
    v = app.m_input("notify_cmd (текст придёт в $SHAV_NOTIFY_MSG)", conf_get("notify_cmd", ""))
    if v is not None: conf_set("notify_cmd", v.strip()); app.toast("notify_cmd сохранён")
def h_n_last(app): h_path_show(app, "Последнее уведомление", app.last_notify or "(в этой сессии не было)")
def h_n_cycle(app):
    cyc = ["threats", "always", "never"]; cur = conf_get("notify_on", "threats")
    h_n_set(app, cyc[(cyc.index(cur) + 1) % len(cyc)] if cur in cyc else "threats")

def h_k_export(app):
    p = os.path.join(EXPORTS, "actions.txt")
    with open(p, "w", encoding="utf-8") as f:
        for a in ACTIONS: f.write("%-6s %-10s %-42s %s\n" % (a.get("key") or "-", a["screen"], a["label"], a["id"]))
    app.m_info("Реестр действий", ["%d действий → %s" % (len(ACTIONS), p)])

def _plugin_dirs():
    user = os.environ.get("SHAV_PLUGINS") or os.path.join(
        os.path.expanduser("~"), ".local", "share", "shav", "plugins")
    return [("система", os.path.join(APP_DIR, "plugins")), ("пользователь", user)]

def _plugins_disabled():
    p = os.path.join(STATE, "plugins", "disabled")
    try:
        with open(p, encoding="utf-8") as f:
            return {ln.strip() for ln in f if ln.strip()}
    except OSError:
        return set()

def _plugins_rows():
    dis = _plugins_disabled()
    out, seen = [], set()
    for src, d in _plugin_dirs():
        for p in sorted(glob.glob(os.path.join(d, "*.sh"))):
            pid = os.path.basename(p)[:-3]
            if pid in seen:
                continue
            seen.add(pid)
            out.append({
                "file": pid,
                "state": "выкл" if pid in dis else "вкл",
                "src": src,
                "size": human(os.path.getsize(p)),
                "path": p,
            })
    return out

def h_p_reload(app): app.tables.pop("plugins", None); app.toast("плагины перечитаны")
def h_p_view(app):
    try: r = _need(app.t("plugins"))
    except _Empty as e: app.toast(str(e), "warn"); return
    try: app.m_pager(r["file"], open(r["path"], encoding="utf-8", errors="replace").read())
    except OSError as e: app.toast(str(e), "err")
def h_p_toggle(app):
    try: r = _need(app.t("plugins"))
    except _Empty as e: app.toast(str(e), "warn"); return
    pid = r["file"]
    cmd = "on" if r.get("state") == "выкл" else "off"
    rc, out = cli(["plugin", cmd, pid], timeout=30)
    app.tables.pop("plugins", None)
    if rc == 0:
        app.toast(("включён: " if cmd == "on" else "выключен: ") + pid)
    else:
        app.toast((out or "ошибка").strip()[:80], "err")
def h_p_dir(app):
    app.m_info("Каталоги плагинов", ["система: %s" % _plugin_dirs()[0][1],
                                   "пользователь: %s" % _plugin_dirs()[1][1]])

def h_f_mods_off(app): app.forge["sel"] = []; app.toast("все модули выключены")
def h_f_mods_default(app):
    app.forge["sel"] = [m for m, _t, base in FORGE_MODS if base]; app.toast("базовый набор модулей")
def h_theme_apply_sel(app):
    try: r = _need(app.t("themes"))
    except _Empty as e: app.toast(str(e), "warn"); return
    h_theme_set(app, r["name"])
def h_scan_gate_set(app, sev): app.scan_gate = None if sev == "off" else sev; app.toast("порог: %s" % (app.scan_gate or "выкл"))
def h_t_showcmd(app):
    try: r = _need(app.t("threats"))
    except _Empty as e: app.toast(str(e), "warn"); return
    h_path_show(app, "Команда карантина", "shav scan '%s' --quarantine" % r["path"])
def h_q_copy_id(app):
    try: r = _need(app.t("quar"))
    except _Empty as e: app.toast(str(e), "warn"); return
    p = os.path.join(EXPORTS, "value.txt"); open(p, "w").write(r["id"]); app.m_info("ID", [r["id"], "→ " + p])
def h_l_copy_last(app):
    rows = load_log_rows()
    if not rows: app.toast("журнал пуст", "warn"); return
    p = os.path.join(EXPORTS, "last-scan.json")
    open(p, "w", encoding="utf-8").write(json.dumps(rows[-1], ensure_ascii=False, indent=1))
    app.m_info("Последний скан", [_fmt_export_ok(p)])
def h_c_toggle_heur(app):
    cur = conf_get("scan_heuristics", "")
    conf_set("scan_heuristics", "" if cur else "entropy,elf,zip,tar,dbl")
    app.toast("scan_heuristics=%s" % (conf_get("scan_heuristics") or "(выкл)"))
def h_sc_showcmd(app):
    path = app.scan_path or HOME
    cmd = "shav scan %s" % path
    if app.scan_gate: cmd += " --fail-on " + app.scan_gate
    h_path_show(app, "Команда скана", cmd)
def h_s_enable_all(app): h_s_enable(app, "scan"); h_s_enable(app, "dbupdate")
def h_s_disable_all(app): h_s_disable(app, "scan"); h_s_disable(app, "dbupdate")

def h_engine_status(app):  # переопределение: версия без env-параметра
    rc, out = cli(["version"])
    app.m_pager("Ядро (текущее)", "engine_default=%s\n%s\n[код %d]" % (conf_get("engine_default", "py"), out.strip(), rc))

# классовые атрибуты, которых не хватает App из части 2
App.scan_path = None; App.scan_gate = None; App.mouse_on = True
def _app_t(self, name):
    """Ленивые таблицы: строим при первом обращении, данные — каждый кадр."""
    t = self.tables.get(name)
    if t is None: t = BUILDERS[name](); self.tables[name] = t
    if name == "threats": t.rows = self.findings
    elif name == "quar": t.rows = load_quar_rows()
    elif name == "logs": t.rows = load_log_rows()
    elif name == "conf": t.rows = [{"k": k, "v": v} for k, v in read_conf()]
    elif name == "db": t.rows = load_db_rows()
    elif name == "plugins": t.rows = _plugins_rows()
    elif name == "themes": t.rows = [{"name": n, "mark": "*" if n == self.theme else ""} for n in THEME_ORDER]
    elif name == "keys": t.rows = [{"screen": a["screen"], "key": a.get("key") or "-", "label": a["label"]} for a in ACTIONS]
    elif name == "forge": t.rows = [{"mod": m, "on": "+" if m in self.forge["sel"] else "-", "desc": d} for m, d, _b in FORGE_MODS]
    return t
App.t = _app_t

BUILDERS = {
    "threats": lambda: Table("threats", [("path", "Путь", 38), ("name", "Угроза", 24), ("sev", "Sev", 8), ("typ", "Тип", 6), ("detail", "Детали", 26)]),
    "quar":    lambda: Table("quar", [("id", "ID", 14), ("orig", "Путь", 42), ("name", "Угроза", 20), ("ts", "Время", 19)]),
    "db":      lambda: Table("db", [("typ", "Тип", 4), ("val", "Значение", 42), ("sev", "Sev", 8), ("name", "Имя", 24)]),
    "logs":    lambda: Table("logs", [("ts", "Время", 19), ("scanned", "Провер.", 8), ("threats", "Угрозы", 6), ("seconds", "Сек", 6), ("core", "Ядро", 4), ("paths", "Пути", 30)]),
    "conf":    lambda: Table("conf", [("k", "Ключ", 22), ("v", "Значение", 46)]),
    "plugins": lambda: Table("plugins", [("file", "Плагин", 26), ("state", "Статус", 6),
                                         ("src", "Где", 13), ("size", "Размер", 8)]),
    "themes":  lambda: Table("themes", [("mark", "", 2), ("name", "Тема", 12)]),
    "keys":    lambda: Table("keys", [("screen", "Экран", 10), ("key", "Клавиша", 6), ("label", "Действие", 52)]),
    "forge":   lambda: Table("forge", [("on", "", 2), ("mod", "Модуль", 16), ("desc", "Описание", 44)]),
    "engines": lambda: Table("engines", [("eng", "Ядро", 8), ("desc", "Роль", 52)]),
}

# ------------------------------------------------------------- отрисовка ----
def _add(app, y, x, txt, role=None):
    try: app.scr.addstr(y, x, str(txt)[:max(0, app.w - x - 1)], app.c(role) if role else 0)
    except curses.error: pass

def _tbl(app, name, y0, hh, title):
    t = app.t(name); g = app.gl()
    _add(app, y0, 2, title, "head")
    header = " ".join(c[1].ljust(c[2]) for c in t.cols)
    _add(app, y0 + 1, 2, header[:app.w - 4], "dim"); _add(app, y0 + 1, 2, "", None)
    rows, total = t.visible(hh)
    for i, r in enumerate(rows):
        yy = y0 + 2 + i
        sel = (t.off + i) == t.cur
        line = " ".join(str(r.get(c[0], ""))[:c[2]].ljust(c[2]) for c in t.cols)
        role = ROLE_OF_SEV.get(r.get("sev")) if r.get("sev") in ROLE_OF_SEV else None
        _add(app, yy, 2, ("> " if sel else "  ") + line, role if not sel else None)
        if sel: app.scr.chgat(yy, 2, min(app.w - 3, len(line) + 2), app.c("sel", rev=True))
    ft = " %s/%d " % (min(t.cur + 1, total), total) + ("  фильтр: " + "/".join(x for x in
         [t.f_sev or "", t.f_typ or "", t.f_mode or "", t.search] if x) if (t.f_sev or t.f_typ or t.f_mode or t.search) else "")
    _add(app, y0 + 2 + hh, 2, g["dot"] + ft, "dim")

def _card(app, y, x, w, title, lines, role="accent"):
    g = app.gl()
    _add(app, y, x, g["tl"] + g["h"] * (w - 2) + g["tr"], "dim")
    _add(app, y + 1, x, g["v"] + title[:w - 4].center(w - 2) + g["v"], "dim")
    for i, (txt, rl) in enumerate(lines):
        _add(app, y + 2 + i, x, g["v"] + (" " + str(txt)).ljust(w - 3) + g["v"], rl or role)
    _add(app, y + 2 + len(lines), x, g["bl"] + g["h"] * (w - 2) + g["br"], "dim")

def s_dashboard(app):
    """Сводка 4.2.0: шесть карточек — состояние, база, карантин, скан, сеть, ядро."""
    qr = load_quar_rows(); lg = load_log_rows()
    last = lg[-1] if lg else {}
    meta = db_meta()
    nrows = db_count()
    try:
        rows = load_db_rows()
    except Exception:
        rows = []
    kinds = {k: sum(r["typ"] == k for r in rows) for k in ("H", "M", "B", "R", "F")}
    counts = sev_counts(app.findings)
    role = overall_role(counts)
    label = {"ok": "чисто", "warn": "незначительные", "err": "критические"}
    state_txt = "%s — %s" % (app.gl()["dot"], label[role])
    w = max(30, min(46, (app.w - 8) // 2))
    x1, x2 = 2, 4 + w
    y = 3
    _card(app, y, x1, w, "Состояние", [
        (state_txt, role),
        ("угроз: %d  crit %d / high %d" % (sum(counts.values()),
                                           counts["critical"], counts["high"]), None),
        ("карантин: %d файлов" % len(qr), "err" if qr else "ok"),
        ("находки сессии: %d" % len(app.findings), None)])
    _card(app, y, x2, w, "База сигнатур", [
        ("формат: %s · %s сигн." % (meta["fmt"], human(nrows)),
         "info" if meta["sqlite"] else "accent"),
        ("H %d · M %d · B %d" % (kinds["H"], kinds["M"], kinds["B"]), None),
        ("R %d · F %d" % (kinds["R"], kinds["F"]), None),
        ("файл: %s" % human(meta["size"]), "dim")])
    y += 6
    _card(app, y, x1, w, "Последний скан", [
        (str(last.get("ts", "нет данных")), None),
        ("проверено: %s  угроз: %s" % (last.get("scanned", "?"), last.get("threats", "?")),
         "warn" if int(last.get("threats") or 0) else "ok"),
        ("ядро: %s  время: %s с" % (last.get("core", "?"),
                                    last.get("seconds", last.get("secs", "?"))), "dim"),
        ("путь: %s" % ((last.get("paths") or "-")[:w - 8]), "dim")])
    upd_avail = getattr(app, "upd_available", False)
    _card(app, y, x2, w, "Сеть и обновления", [
        ("URL: %s" % ((conf_get("db_update_url") or "выключено")[:w - 7]), "dim"),
        ("зеркал: %d" % len([m for m in (conf_get("db_update_mirrors") or "").split(",")
                            if m.strip()]), None),
        ("проверка: %s" % ("доступно " + (getattr(app, "upd_latest", "") or "обновление")
                           if upd_avail else "актуально / не проверено"),
         "info" if upd_avail else "dim"),
        ("источников: %d" % len(load_sources()), None)])
    y += 6
    if y + 6 < app.h:
        _card(app, y, x1, w, "Компоненты", [
            ("shav %s · ядро %s" % (VERSION, conf_get("engine_default", "py")), "accent"),
            ("python3: %s" % ("есть" if shutil.which("python3") or shutil.which("python") else "нет"), None),
            ("тема: %s · экранов: %d" % (app.theme, len(SCREENS)), None),
            ("реестр действий: %d" % len(ACTIONS), "dim")])
        _card(app, y, x2, w, "Подсказки", [
            ("1..8 — экраны, r — обновить", "dim"),
            ("s — скан, ? — справка, ^K — палитра", "dim"),
            ("u — обновить базу, D — диагностика", "dim"),
            ("статус-бар: зелёный/жёлтый/красный", role)])

def s_scan(app):
    app.pump_scan()
    sc = app.scan
    _add(app, 3, 2, "Путь: %s" % (app.scan_path or HOME), "accent")
    _add(app, 4, 2, "Порог --fail-on: %s   исключения: %s" % (app.scan_gate or "выкл", conf_get("scan_exclude") or "нет"), None)
    hist = app.scan_history[:5]
    _add(app, 5, 2, "История: " + "  ".join("%d.%s" % (i + 1, h[-28:]) for i, h in enumerate(hist)), "dim")
    if sc and not sc.get("done"):
        dt = time.time() - sc["t0"]; rate = sc["seen"] / dt if dt > 0 else 0
        blocks = int(min(1, (dt % 2) / 2 * 20))
        g = app.gl()
        bar = g["b1"] * blocks + g["b3"] * (20 - blocks)
        _add(app, 7, 2, "ИДЁТ СКАН  %s  %5.1f файла/с  проверено≈%d  угроз: %d" % (bar, rate, sc["seen"], sc["threats"]), "warn")
        _add(app, 8, 2, "x — остановить", "dim")
    elif sc and sc.get("done"):
        _add(app, 7, 2, "Готово за %.1f с: проверено %s, угроз %s, код %d %s" % (
            sc.get("dt", 0), sc.get("scanned", sc.get("seen", "?")), sc.get("threats", 0),
            sc.get("rc", "?"), "(карантин)" if sc.get("quar") else ""), "err" if sc.get("threats") else "ok")
        if sc.get("tail"): _add(app, 8, 2, sc["tail"][5:90], "dim")
    else:
        _add(app, 7, 2, "скан не запускался — s: начать, Q: с карантином, j: с JSON-отчётом", "dim")
    if app.findings:
        _add(app, 10, 2, "Находки этой сессии: %d (см. экран 3)" % len(app.findings), "err")

def s_threats(app): _tbl(app, "threats", 3, app.h - 9, "Угрозы (текущая сессия)")
def s_quar(app): _tbl(app, "quar", 3, app.h - 9, "Карантин")
def s_db(app):
    _tbl(app, "db", 3, app.h - 10, "База сигнатур")
    n = len(load_db_rows()); _add(app, app.h - 6, 2, "всего: %d" % n, "dim")
def s_update(app):
    y = 3
    for lbl, key in (("URL", "db_update_url"), ("Зеркала", "db_update_mirrors"),
                     ("manifest", "manifest_url"), ("pubkey", "db_update_pubkey"),
                     ("sha256 pin", "db_update_sha256")):
        v = conf_get(key, "")
        _add(app, y, 2, "%-9s %s" % (lbl, (v[:58] + "…") if len(v) > 58 else (v or "(не задано)")), "accent" if v else "dim")
        y += 1
    _add(app, y + 1, 2, "u — обновить  d — дельта  c — проверка версии  h — pin/открепить sha256", "dim")


# --- 4.2.0: экран «Сеть и источники» ----------------------------------------
SOURCES_CACHE = {"t": 0.0, "rows": []}


def load_sources(force=False):
    """Открытые источники: lib/dbsources.py list --json (кэш 2 минуты)."""
    if not force and SOURCES_CACHE["rows"] and time.time() - SOURCES_CACHE["t"] < 120:
        return SOURCES_CACHE["rows"]
    rc, out = cli(["net", "sources", "--json"], timeout=30)
    rows = []
    if rc == 0 and "[" in out:
        try:
            rows = json.loads(out[out.find("["):out.rfind("]") + 1])
        except ValueError:
            rows = []
    if rows:
        SOURCES_CACHE.update(t=time.time(), rows=rows)
    return rows


def s_net(app):
    rows = load_sources()
    y = 3
    _add(app, y, 2, "Открытые источники сигнатур: %d" % len(rows), "accent")
    _add(app, y + 1, 2, "D — диагностика адресов · s — перечитать список · "
                        "f — скачать сырьё · b — собрать базу · u — обновить", "dim")
    y += 3
    if not rows:
        _add(app, y, 2, "нет данных: lib/dbsources.py недоступен или нет python3", "warn")
        _add(app, y + 1, 2, "проверь: shav net sources", "dim")
        return
    width = max(20, app.w - 34)
    for r in rows[:max(0, app.h - 10)]:
        _add(app, y, 2, "%-16s %-8s %s" % (str(r.get("id", "?")),
                                           str(r.get("severity", "")),
                                           str(r.get("url", ""))[:width]), "dim")
        y += 1
    upd = getattr(app, "upd_available", False)
    _add(app, min(app.h - 4, y + 1), 2,
         "обновление: %s" % ("доступно " + (getattr(app, "upd_latest", "") or "")
                             if upd else "актуально / не проверено"),
         "info" if upd else "dim")


def h_net_doctor(app):
    _pager_cli(app, ["net", "doctor"], "Сеть: проверка адресов и зеркал")


def h_net_sources(app):
    SOURCES_CACHE.update(t=0.0, rows=[])
    rows = load_sources(force=True)
    if not rows:
        app.toast("источники недоступны", "warn")
        return
    txt = "\n".join("%-16s %-8s %s" % (r.get("id", "?"), r.get("severity", ""),
                                       r.get("url", "")) for r in rows)
    app.m_pager("Открытые источники (%d)" % len(rows), txt)


def h_net_fetch(app):
    src = os.path.join(STATE, "dbsrc")
    _pager_cli(app, ["net", "fetch", "--src", src], "Сеть: скачивание сырья")


def h_net_build(app):
    src = os.path.join(STATE, "dbsrc")
    _pager_cli(app, ["net", "build", "--src", src], "Сеть: сборка базы")
    app.tables.pop("db", None)


def h_net_update(app):
    _pager_cli(app, ["db", "update"], "Обновление базы")
    app.tables.pop("db", None)

def s_sched(app):
    y = 3
    for unit, desc in (("scan", "еженедельный скан"), ("dbupdate", "ежедневное обновление базы")):
        en = "?"
        if shutil.which("systemctl"):
            p = subprocess.run(["systemctl", "--user", "is-enabled", "shav-%s.timer" % unit],
                               capture_output=True, text=True, timeout=10)
            en = p.stdout.strip() or "?"
        _add(app, y, 2, "shav-%s.timer  %-24s  [%s]" % (unit, desc, en), "accent" if en == "enabled" else None)
        y += 1
    _add(app, y + 1, 2, "systemd недоступен? клавиша c — подсказка cron (Termux)", "dim")

def s_config(app): _tbl(app, "conf", 3, app.h - 9, "Конфиг (Enter — править, d — описание ключа)")
def s_logs(app): _tbl(app, "logs", 3, app.h - 9, "Журнал сканов (scan.jsonl)")
def s_doctor(app):
    y = 3
    for eng, d in (("py", "Python — скан, эвристики, сеть"), ("rs", "Rust — быстрый скан"),
                   ("cpp", "C++ — база: verify/дельты"), ("custom:", "Своё ядро из Конструктора")):
        _add(app, y, 2, "%-8s %s" % (eng, d), None); y += 1
    _add(app, y + 1, 2, "e — проверить ядро, t — selftest, v — версии", "dim")
def s_forge(app):
    _add(app, 3, 2, "Язык: %s   Имя: %s   Модулей: %d" % (app.forge["lang"], app.forge["name"], len(app.forge["sel"])), "accent")
    _tbl(app, "forge", 5, app.h - 12, "Модули (Space — вкл/выкл)")
    _add(app, app.h - 6, 2, "g — сгенерировать  b — +сборка  t — +тест  d — сделать ядром по умолчанию", "dim")
def s_plugins(app): _tbl(app, "plugins", 3, app.h - 9, "Плагины (hooks shav_on — работают в sh-связке)")
def s_themes(app): _tbl(app, "themes", 3, app.h - 9, "Темы (Enter — применить)")
def s_keys(app): _tbl(app, "keys", 3, app.h - 9, "Все действия — реестр (%d), / — поиск" % len(ACTIONS))
def s_engine(app):
    t = app.t("engines")
    if not t.rows:
        t.rows = [
            {"eng": "py", "desc": "Python stdlib — скан, эвристики, архивы, сеть (рекомендуется)"},
            {"eng": "rs", "desc": "Rust — самый быстрый скан (нужен rustc при сборке)"},
            {"eng": "cpp", "desc": "C++ — ядро базы: verify, дельты, дедуп"},
            {"eng": "custom", "desc": "custom:/путь — ядро, собранное Конструктором"}]
    _tbl(app, "engines", 3, app.h - 9, "Ядра скана (Enter — сделать основным)")
def s_notify(app):
    y = 3
    _add(app, y, 2, "notify_on:  %s" % conf_get("notify_on", "threats"), "accent"); y += 1
    _add(app, y, 2, "notify_cmd: %s" % (conf_get("notify_cmd", "") or "(не задано)"), None); y += 1
    _add(app, y + 1, 2, "текст сообщения приходит в переменной $SHAV_NOTIFY_MSG", "dim")
def s_help(app):
    y = 3
    for ln in ("Глобально: ^Q выход  ^R обновить  ^T тема  ^K палитра команд  ^V мышь  ^A ASCII  ^B звук",
               "Экраны: 1 сводка  2 скан  3 угрозы  4 карантин  5 база  6 обновление  7 журнал  8 конфиг",
               "Остальные экраны (конструктор, темы, движок…) — через палитру ^K.",
               "Таблицы: стрелки/PgUp/PgDn/Home/End, / — поиск, Enter — действие строки.",
               "? — полный реестр всех %d действий." % len(ACTIONS)):
        _add(app, y, 2, ln, "dim"); y += 1
def s_about(app):
    y = 3
    for ln in ("shav %s — сигнатурный антивирус для Linux" % VERSION,
               "Ядра: Python (флагман) · Rust (быстрый скан) · C++ (база)",
               "Связка: POSIX sh · TUI: curses (stdlib) · Конструктор: tools/coreforge.py",
               "Граф проекта: obsidian/shav-vault · Лицензия: MIT"):
        _add(app, y, 2, ln, "accent" if y == 3 else None); y += 1

# === ЧАСТЬ 4: РЕЕСТР ДЕЙСТВИЙ, экраны, диспетчер, main ======================
# Одна запись A(...) = одно реальное действие. Клавиша (key) привязывает его
# к экрану; input=True — действие открывает ввод (в --smoke пропускается);
# safe=False — разрушительное/сетевое (в --smoke не выполняется).
def h_t_sev_cycle(app):
    cyc = [None] + list(SEVS); t = app.t("threats")
    t.f_sev = cyc[(cyc.index(t.f_sev) + 1) % len(cyc)]; app.toast("sev: %s" % (t.f_sev or "все"))
def h_t_typ_cycle(app):
    cyc = [None, "hash", "content", "name", "heur"]; t = app.t("threats")
    t.f_typ = cyc[(cyc.index(t.f_typ) + 1) % len(cyc)]; app.toast("тип: %s" % (t.f_typ or "все"))
def h_t_sort_cycle(app):
    cyc = ["path", "sev", "name", "typ"]; t = app.t("threats")
    nxt = cyc[(cyc.index(t.sort_key) + 1) % len(cyc)] if t.sort_key in cyc else cyc[0]
    t.toggle_sort(nxt); app.toast("сорт: %s" % nxt)
def _export_pick(app, name):
    v = app.m_pick("Формат выгрузки", ["csv", "json", "txt", "md"])
    if v is not None: app.m_info("Экспорт", [_fmt_export_ok(app.t(name).export(["csv", "json", "txt", "md"][v]))])
def h_t_export_pick(app): _export_pick(app, "threats")
def h_q_sort_cycle(app):
    cyc = ["id", "orig", "ts"]; t = app.t("quar")
    nxt = cyc[(cyc.index(t.sort_key) + 1) % len(cyc)] if t.sort_key in cyc else cyc[0]
    t.toggle_sort(nxt); app.toast("сорт: %s" % nxt)
def h_q_export_pick(app): _export_pick(app, "quar")
def h_db_add_pick(app):
    v = app.m_pick("Что добавить", ["hash", "sig", "name"])
    if v is not None: h_db_add(app, kind=["hash", "sig", "name"][v])
def h_db_sort_cycle(app):
    cyc = ["val", "sev", "name", "typ"]; t = app.t("db")
    nxt = cyc[(cyc.index(t.sort_key) + 1) % len(cyc)] if t.sort_key in cyc else cyc[0]
    t.toggle_sort(nxt); app.toast("сорт: %s" % nxt)
def h_db_export_pick(app): _export_pick(app, "db")
def h_u_reset_pick(app):
    v = app.m_pick("Какой ключ очистить", list(_UKEYS))
    if v is not None: h_u_reset(app, key=_UKEYS[v])
def h_c_cycle_sel(app):
    try: r = _need(app.t("conf"))
    except _Empty as e: app.toast(str(e), "warn"); return
    h_c_cycle(app, key=r["k"])
def h_l_filter_cycle(app):
    cyc = ["all", "threats", "clean"]; t = app.t("logs")
    cur = t.f_mode or "all"
    h_l_filter(app, cyc[(cyc.index(cur) + 1) % len(cyc)])
def h_l_sort_cycle(app):
    cyc = ["ts", "threats", "seconds"]; t = app.t("logs")
    nxt = cyc[(cyc.index(t.sort_key) + 1) % len(cyc)] if t.sort_key in cyc else cyc[0]
    t.toggle_sort(nxt); app.toast("сорт: %s" % nxt)
def h_l_export_pick(app): _export_pick(app, "logs")
def h_d_probe_pick(app):
    v = app.m_pick("Ядро", ["py", "rs", "cpp", "custom"])
    if v is not None: h_d_probe(app, eng=["py", "rs", "cpp", "custom"][v])
def h_d_path_pick(app):
    v = app.m_pick("Какой путь", ["conf", "db", "state", "quar", "logs", "exports"])
    if v is not None: h_d_path(app, which=["conf", "db", "state", "quar", "logs", "exports"][v])
def h_f_lang_cycle(app):
    cyc = ["py", "rs", "cpp"]; app.forge["lang"] = cyc[(cyc.index(app.forge["lang"]) + 1) % len(cyc)]
    app.toast("язык: " + app.forge["lang"])
def h_f_tpl_pick(app):
    v = app.m_pick("Шаблон языка", ["py", "rs", "cpp"])
    if v is not None: h_f_tpl(app, lang=["py", "rs", "cpp"][v])
def h_e_set_sel(app):
    try: r = _need(app.t("engines"))
    except _Empty as e: app.toast(str(e), "warn"); return
    h_e_set(app, r["eng"])
def h_e_probe_sel(app):
    try: r = _need(app.t("engines"))
    except _Empty as e: app.toast(str(e), "warn"); return
    h_e_probe(app, r["eng"])

def h_palette(app):
    if app.headless: app.smoke_log.append("[palette] %d действий" % len(ACTIONS)); return
    items = ["%s · %s" % (a["screen"], a["label"]) for a in ACTIONS]
    v = app.m_pick("Палитра команд (печатай для фильтра)", items)
    if v is not None: do(app, ACTIONS[v]["id"])

ACTIONS = []
def A(id, screen, label, h, p=None, key=None, input=False, safe=True):
    ACTIONS.append({"id": id, "screen": screen, "label": label, "h": h,
                    "p": p or {}, "key": key, "input": input, "safe": safe})

GO = [("dashboard", "Сводка"), ("scan", "Скан"), ("threats", "Угрозы"), ("quar", "Карантин"),
      ("db", "База"), ("update", "Обновление"), ("sched", "Расписание"), ("config", "Конфиг"),
      ("logs", "Журнал"), ("doctor", "Doctor"), ("forge", "Конструктор ядер"), ("plugins", "Плагины"),
      ("themes", "Темы"), ("keys", "Все действия"), ("engine", "Ядра"), ("notify", "Уведомления"),
      ("net", "Сеть"), ("help", "Справка"), ("about", "О программе")]
for _i, (_sid, _t2) in enumerate(GO):
    A("go-" + _sid, "глобально", "Перейти: " + _t2, "h_go", {"screen": _sid},
      key=str(_i + 1) if _i < 8 else None)
A("v-rail", "глобально", "Боковая панель: иконки и названия / только иконки",
  "h_rail_toggle")

# --- сеть и открытые источники (4.2.0) --------------------------------------
# Внимание: fetch/build/update меняют базу или ходят в сеть — safe=False,
# иначе smoke-тест TUI перезапишет базу пользователя реальными лентами.
A("n-doctor", "net", "Сеть: диагностика адресов", "h_net_doctor", {}, key="D", safe=False)
A("n-sources", "net", "Источники: перечитать список", "h_net_sources", {}, key="s")
A("n-fetch", "net", "Источники: скачать сырьё", "h_net_fetch", {}, key="f", safe=False)
A("n-build", "net", "Источники: собрать базу", "h_net_build", {}, key="b", safe=False)
A("n-update", "net", "Сеть: обновить базу", "h_net_update", {}, key="u", safe=False)

# --- глобальные ----------------------------------------------------------
for _n in THEMES:
    A("th-" + _n, "themes", "Тема: " + _n, "h_theme_set", {"name": _n})
A("th-next", "themes", "Следующая тема", "h_theme_next", {"d": 1}, key="n")
A("th-prev", "themes", "Предыдущая тема", "h_theme_next", {"d": -1}, key="p")
A("th-random", "themes", "Случайная тема", "h_theme_random", {}, key="m")
A("th-apply", "themes", "Применить выбранную", "h_theme_apply_sel", {}, key=None)
A("g-quit", "глобально", "Выход", "h_quit", {})
A("g-refresh", "глобально", "Перечитать данные", "h_refresh", {}, key="r")
A("g-help", "глобально", "Справка: весь реестр", "h_help", {})
A("g-palette", "глобально", "Палитра команд", "h_palette", {}, safe=False)
A("g-about", "глобально", "О программе", "h_about", {})
A("g-license", "глобально", "Лицензия MIT", "h_license", {})
A("g-version", "глобально", "Версии компонентов", "h_version_info", {})
A("g-doc-structure", "глобально", "Документ: структура проекта", "h_doc", {"name": "STRUCTURE"})
A("g-doc-readme", "глобально", "Документ: README", "h_doc", {"name": "README"})
A("g-mouse", "глобально", "Мышь вкл/выкл", "h_mouse_toggle", {})
A("g-ascii", "глобально", "Рамки Unicode/ASCII", "h_ascii_toggle", {})
A("g-bell", "глобально", "Звук вкл/выкл", "h_bell_toggle", {})
A("g-selftest", "глобально", "Selftest ядра", "h_selftest", {}, key="t")
A("g-doctor", "глобально", "Doctor (диагностика)", "h_doctor", {})
A("g-engstatus", "глобально", "Статус ядра", "h_engine_status", {})
A("g-notify-test", "глобально", "Тест уведомления", "h_notify_test", {}, safe=False)
A("g-update-check", "глобально", "Проверка версии на сервере", "h_update_check", {}, safe=False)
A("g-conf-backup", "глобально", "Конфиг: резервная копия", "h_conf_backup", {})
A("g-conf-restore", "глобально", "Конфиг: восстановить копию", "h_conf_restore", {}, safe=False)
A("g-conf-validate", "глобально", "Конфиг: проверка ключей", "h_conf_validate", {})
A("g-conf-editor", "глобально", "Конфиг: открыть в $EDITOR", "h_conf_editor", {}, safe=False)
A("g-conf-path", "глобально", "Путь: конфиг", "h_path_show", {"label": "Конфиг", "path": CONF})
A("g-db-path", "глобально", "Путь: база", "h_path_show", {"label": "База", "path": DBF})
A("g-state-path", "глобально", "Путь: состояние", "h_path_show", {"label": "Состояние", "path": STATE})
A("g-exports", "глобально", "Путь: выгрузки", "h_path_show", {"label": "Выгрузки", "path": EXPORTS})
A("g-exports-purge", "глобально", "Очистить выгрузки", "h_exports_purge", {}, safe=False)
A("g-cache-clear", "глобально", "Очистить кэш вердиктов", "h_cache_clear", {}, safe=False)
A("g-sys-load", "глобально", "Система: loadavg", "h_sysinfo", {"kind": "loadavg"})
A("g-sys-mem", "глобально", "Система: память", "h_sysinfo", {"kind": "mem"})
A("g-sys-disk", "глобально", "Система: диск", "h_sysinfo", {"kind": "disk"})
A("g-sys-term", "глобально", "Система: терминал", "h_sysinfo", {"kind": "term"})
A("g-sys-uptime", "глобально", "Система: uptime", "h_sysinfo", {"kind": "uptime"})

# --- сводка ----------------------------------------------------------------
for _sid, _lbl in (("scan", "скан"), ("threats", "угрозы"), ("quar", "карантин"), ("db", "база"),
                   ("update", "обновление"), ("logs", "журнал"), ("config", "конфиг"), ("forge", "конструктор")):
    A("d-" + _sid, "dashboard", "Открыть: " + _lbl, "h_go", {"screen": _sid})
A("d-refresh", "dashboard", "Обновить сводку", "h_refresh", {})
A("d-last", "dashboard", "Последний скан", "h_scan_show_last", {})
A("d-qverify", "dashboard", "Проверить файлы карантина", "h_q_verify", {})

# --- скан ---------------------------------------------------------------------
A("sc-start", "scan", "Начать скан", "h_scan_start", {}, key="s", safe=False)
A("sc-start-quar", "scan", "Скан с карантином", "h_scan_start", {"quar": True}, key="Q", safe=False)
A("sc-start-json", "scan", "Скан с JSON-отчётом", "h_scan_start", {"jsonx": True}, key="j", safe=False)
A("sc-cancel", "scan", "Остановить скан", "h_scan_cancel", {}, key="x", safe=False)
A("sc-path", "scan", "Задать путь", "h_scan_path_input", {}, key="p", input=True)
A("sc-browse", "scan", "Обзор: выбрать файл или каталог", "h_scan_browse", {}, key="O", input=True)
A("sc-p-home", "scan", "Путь: домашняя папка", "h_scan_preset", {"path": HOME})
A("sc-p-downloads", "scan", "Путь: Downloads", "h_scan_preset", {"path": os.path.join(HOME, "Downloads")})
A("sc-p-docs", "scan", "Путь: Documents", "h_scan_preset", {"path": os.path.join(HOME, "Documents")})
A("sc-p-tmp", "scan", "Путь: /tmp", "h_scan_preset", {"path": "/tmp"})
A("sc-p-storage", "scan", "Путь: общая память (Termux)", "h_scan_preset", {"path": os.path.join(HOME, "storage", "shared")})
A("sc-p-root", "scan", "Путь: / (весь диск)", "h_scan_preset", {"path": "/"})
for _i in range(1, 6):
    A("sc-hist-%d" % _i, "scan", "История пути №%d" % _i, "h_scan_hist", {"i": _i})
A("sc-hist-pick", "scan", "История: выбор из списка", "h_scan_hist", {"i": 0}, key="z", input=True)
A("sc-gate-cycle", "scan", "Порог --fail-on: цикл", "h_scan_gate_cycle", {}, key="g")
A("sc-gate-off", "scan", "Порог: выкл", "h_scan_gate_set", {"sev": "off"})
A("sc-gate-low", "scan", "Порог: low", "h_scan_gate_set", {"sev": "low"})
A("sc-gate-med", "scan", "Порог: medium", "h_scan_gate_set", {"sev": "medium"})
A("sc-gate-high", "scan", "Порог: high", "h_scan_gate_set", {"sev": "high"})
A("sc-gate-crit", "scan", "Порог: critical", "h_scan_gate_set", {"sev": "critical"})
A("sc-exclude", "scan", "Править исключения", "h_scan_exclude_edit", {}, key="e", input=True)
A("sc-excl-cur", "scan", "Исключение из текущего пути", "h_scan_exclude_add_current", {})
A("sc-maxmb", "scan", "Лимит размера файла", "h_scan_maxmb_edit", {}, key="m", input=True)
A("sc-last", "scan", "Последний скан из журнала", "h_scan_show_last", {}, key="v")
A("sc-cmd", "scan", "Показать команду скана", "h_sc_showcmd", {}, key="w")

# --- угрозы -------------------------------------------------------------------
for _s2 in SEVS:
    A("t-sev-" + _s2, "threats", "Фильтр sev: " + _s2, "h_t_sev", {"sev": _s2})
A("t-sev-off", "threats", "Фильтр sev: выкл", "h_t_sev", {"sev": None})
A("t-sev-cycle", "threats", "Фильтр sev: цикл", "h_t_sev_cycle", {}, key="v")
A("t-typ-hash", "threats", "Тип: хэши", "h_t_typ", {"typ": "hash"})
A("t-typ-content", "threats", "Тип: содержимое", "h_t_typ", {"typ": "content"})
A("t-typ-name", "threats", "Тип: имя файла", "h_t_typ", {"typ": "name"})
A("t-typ-heur", "threats", "Тип: эвристика", "h_t_typ", {"typ": "heur"})
A("t-typ-off", "threats", "Тип: все", "h_t_typ", {"typ": None})
A("t-typ-cycle", "threats", "Тип: цикл", "h_t_typ_cycle", {}, key="y")
A("t-clear", "threats", "Сбросить фильтры", "h_t_clear", {}, key="X")
for _k2 in ("path", "sev", "name", "typ"):
    A("t-sort-" + _k2, "threats", "Сортировка: " + _k2, "h_t_sort", {"key": _k2})
A("t-sort-cycle", "threats", "Сортировка: цикл", "h_t_sort_cycle", {}, key="s")
A("t-search", "threats", "Поиск", "h_t_search", {}, key="/", input=True)
A("t-detail", "threats", "Детали находки", "h_t_detail", {}, key=None)
A("t-raw", "threats", "Сырой список находок", "h_t_raw", {}, key="R")
A("t-quar-one", "threats", "В карантин выбранное", "h_t_quar_one", {}, key="q", safe=False)
A("t-quar-all", "threats", "В карантин все показанные", "h_t_quar_all", {}, key="W", safe=False)
A("t-copy-path", "threats", "Копировать путь в файл", "h_t_copy", {"field": "path"}, key="c")
A("t-copy-hash", "threats", "Копировать сигнатуру", "h_t_copy", {"field": "name"}, key="C")
A("t-showcmd", "threats", "Показать команду карантина", "h_t_showcmd", {}, key="w")
A("t-export-csv", "threats", "Выгрузка CSV", "h_t_export", {"fmt": "csv"})
A("t-export-json", "threats", "Выгрузка JSON", "h_t_export", {"fmt": "json"})
A("t-export-txt", "threats", "Выгрузка TXT", "h_t_export", {"fmt": "txt"})
A("t-export-md", "threats", "Выгрузка Markdown", "h_t_export", {"fmt": "md"})
A("t-export-pick", "threats", "Выгрузка: выбор формата", "h_t_export_pick", {}, key="e", input=True)
A("t-onlyheur", "threats", "Только эвристика", "h_t_onlyheur", {}, key="o")

# --- карантин ---------------------------------------------------------------
A("q-restore", "quar", "Вернуть файл", "h_q_restore", {}, safe=False)
A("q-restore-all", "quar", "Вернуть все", "h_q_restore_all", {}, key="A", safe=False)
A("q-purge-one", "quar", "Удалить выбранный", "h_q_purge_one", {}, key="x", safe=False)
A("q-purge-all", "quar", "Очистить карантин", "h_q_purge_all", {}, key="X", safe=False)
A("q-info", "quar", "Информация о файле", "h_q_info", {}, key="i")
A("q-dir", "quar", "Каталог карантина", "h_q_dir", {}, key="d")
A("q-sort-id", "quar", "Сорт: id", "h_q_sort", {"key": "id"})
A("q-sort-orig", "quar", "Сорт: путь", "h_q_sort", {"key": "orig"})
A("q-sort-ts", "quar", "Сорт: время", "h_q_sort", {"key": "ts"})
A("q-sort-cycle", "quar", "Сорт: цикл", "h_q_sort_cycle", {}, key="s")
A("q-search", "quar", "Поиск", "h_q_search", {}, key="/", input=True)
A("q-copy-id", "quar", "Копировать id", "h_q_copy_id", {}, key="c")
A("q-verify", "quar", "Проверить наличие файлов", "h_q_verify", {}, key="v")
A("q-export-csv", "quar", "Выгрузка CSV", "h_q_export", {"fmt": "csv"})
A("q-export-json", "quar", "Выгрузка JSON", "h_q_export", {"fmt": "json"})
A("q-export-txt", "quar", "Выгрузка TXT", "h_q_export", {"fmt": "txt"})
A("q-export-md", "quar", "Выгрузка Markdown", "h_q_export", {"fmt": "md"})
A("q-export-pick", "quar", "Выгрузка: выбор формата", "h_q_export_pick", {}, key="e", input=True)

# --- база -------------------------------------------------------------------
A("db-search", "db", "Поиск", "h_db_search", {}, key="/", input=True)
A("db-f-H", "db", "Тип: хэши", "h_db_ftype", {"typ": "H"})
A("db-f-R", "db", "Тип: regex", "h_db_ftype", {"typ": "R"})
A("db-f-F", "db", "Тип: имена", "h_db_ftype", {"typ": "F"})
A("db-f-off", "db", "Тип: все", "h_db_ftype", {"typ": None})
for _s2 in SEVS:
    A("db-s-" + _s2, "db", "sev: " + _s2, "h_db_fsev", {"sev": _s2})
A("db-s-off", "db", "sev: все", "h_db_fsev", {"sev": None})
A("db-clear", "db", "Сбросить фильтры", "h_db_clear", {}, key="x")
for _k2 in ("val", "sev", "name", "typ"):
    A("db-sort-" + _k2, "db", "Сорт: " + _k2, "h_db_sort", {"key": _k2})
A("db-sort-cycle", "db", "Сорт: цикл", "h_db_sort_cycle", {}, key="s")
A("db-add-hash", "db", "Добавить хэш", "h_db_add", {"kind": "hash"}, input=True)
A("db-add-sig", "db", "Добавить regex-сигнатуру", "h_db_add", {"kind": "sig"}, input=True)
A("db-add-name", "db", "Добавить regex имени", "h_db_add", {"kind": "name"}, input=True)
A("db-add-pick", "db", "Добавить: выбор типа", "h_db_add_pick", {}, key="a", input=True)
A("db-add-file", "db", "Добавить хэш файла", "h_db_add_file", {}, key="f", input=True)
A("db-clamav", "db", "Импорт баз ClamAV", "h_db_clamav_import", {}, key="C", input=True, safe=False)
A("db-delete", "db", "Удалить сигнатуру", "h_db_delete", {}, key="D", safe=False)
A("db-verify", "db", "Проверка формата базы", "h_db_verify", {}, key="v")
A("db-stats", "db", "Статистика базы", "h_db_stats", {}, key="t")
A("db-raw", "db", "База: сырые строки", "h_db_raw", {}, key=None)
A("db-reload", "db", "Перечитать базу", "h_db_reload", {}, key="r")
A("db-sign", "db", "Подписать базу (Ed25519)", "h_db_sign", {}, key="g", safe=False)
A("db-keygen", "db", "Новая пара ключей", "h_db_keygen", {}, key="k", safe=False)
A("db-pubkey", "db", "Показать pubkey из конфига", "h_db_pubkey_show", {}, key="K")
A("db-export-csv", "db", "Выгрузка CSV", "h_db_export", {"fmt": "csv"})
A("db-export-json", "db", "Выгрузка JSON", "h_db_export", {"fmt": "json"})
A("db-export-txt", "db", "Выгрузка TXT", "h_db_export", {"fmt": "txt"})
A("db-export-md", "db", "Выгрузка Markdown", "h_db_export", {"fmt": "md"})
A("db-export-pick", "db", "Выгрузка: выбор формата", "h_db_export_pick", {}, key="e", input=True)

# --- обновление базы ----------------------------------------------------------
A("u-now", "update", "Обновить базу", "h_u_now", {}, key="u", safe=False)
A("u-delta", "update", "Дельта-обновление", "h_u_delta", {}, key="d", safe=False)
A("u-check", "update", "Проверка версии", "h_u_check", {}, key="c", safe=False)
A("u-edit-url", "update", "Править db_update_url", "h_u_edit", {"key": "db_update_url"}, key="U", input=True)
A("u-edit-mirrors", "update", "Править зеркала", "h_u_edit", {"key": "db_update_mirrors"}, key="m", input=True)
A("u-edit-pubkey", "update", "Править pubkey", "h_u_edit", {"key": "db_update_pubkey"}, key="p", input=True)
A("u-edit-manifest", "update", "Править manifest_url", "h_u_edit", {"key": "manifest_url"}, key="M", input=True)
A("u-edit-sha", "update", "Править sha256-pin", "h_u_edit", {"key": "db_update_sha256"}, key="H", input=True)
for _k2 in _UKEYS:
    A("u-reset-" + _k2, "update", "Очистить: " + _k2, "h_u_reset", {"key": _k2})
A("u-reset-pick", "update", "Очистить: выбор ключа", "h_u_reset_pick", {}, key="r", input=True)
A("u-pin-toggle", "update", "Pin sha256 вкл/выкл", "h_u_toggle_serverhash", {}, key="h", safe=False)
A("u-manifest", "update", "Показать manifest сервера", "h_u_view_manifest", {}, key="V", safe=False)
A("u-ping", "update", "Пинг сервера обновлений", "h_u_ping", {}, key="P", safe=False)
A("u-show-url", "update", "Показать URL", "h_u_show_url", {}, key="s")

# --- расписание ----------------------------------------------------------------
A("s-status-scan", "sched", "Статус таймера скана", "h_s_status", {"unit": "scan"}, key="s")
A("s-status-dbupd", "sched", "Статус таймера обновлений", "h_s_status", {"unit": "dbupdate"}, key="d")
A("s-en-scan", "sched", "Включить таймер скана", "h_s_enable", {"unit": "scan"}, key="S", safe=False)
A("s-dis-scan", "sched", "Выключить таймер скана", "h_s_disable", {"unit": "scan"}, key="X", safe=False)
A("s-en-dbupd", "sched", "Включить таймер обновлений", "h_s_enable", {"unit": "dbupdate"}, key="D", safe=False)
A("s-dis-dbupd", "sched", "Выключить таймер обновлений", "h_s_disable", {"unit": "dbupdate"}, key="Y", safe=False)
A("s-en-all", "sched", "Включить оба таймера", "h_s_enable_all", {}, key="a", safe=False)
A("s-dis-all", "sched", "Выключить оба таймера", "h_s_disable_all", {}, key="z", safe=False)
A("s-unit-scan", "sched", "Юнит: таймер скана", "h_s_show_unit", {"unit": "scan"}, key="u")
A("s-unit-dbupd", "sched", "Юнит: таймер обновлений", "h_s_show_unit", {"unit": "dbupdate"}, key="j")
A("s-cron", "sched", "Подсказка cron (Termux)", "h_s_cron_hint", {}, key="c")
A("s-paths", "sched", "Каталог юнитов", "h_s_units_paths", {}, key="p")

# --- конфиг ------------------------------------------------------------------
for _k2 in CONF_KEYS:
    A("c-edit-" + _k2, "config", "Править: " + _k2, "h_c_edit_key", {"key": _k2}, input=True)
A("c-edit-sel", "config", "Править выбранное", "h_c_edit_sel", {}, key=None, input=True)
A("c-toggle-cache", "config", "scan_cache вкл/выкл", "h_c_toggle", {"key": "scan_cache"}, key="t", safe=False)
A("c-toggle-color", "config", "color вкл/выкл", "h_c_toggle", {"key": "color"}, key="g", safe=False)
A("c-toggle-heur", "config", "Эвристики вкл/выкл", "h_c_toggle_heur", {}, key="o", safe=False)
A("c-cycle-detect", "config", "Цикл on_detect_action", "h_c_cycle", {"key": "on_detect_action"}, key="y", safe=False)
A("c-cycle-notify", "config", "Цикл notify_on", "h_c_cycle", {"key": "notify_on"}, safe=False)
A("c-cycle-engine", "config", "Цикл engine_default", "h_c_cycle", {"key": "engine_default"}, safe=False)
A("c-cycle-sel", "config", "Цикл выбранного", "h_c_cycle_sel", {}, key="Y", input=True)
A("c-preset-strict", "config", "Профиль: строгий", "h_c_preset", {"preset": "strict"}, key="S", safe=False)
A("c-preset-balanced", "config", "Профиль: сбалансированный", "h_c_preset", {"preset": "balanced"}, key="B", safe=False)
A("c-preset-permissive", "config", "Профиль: мягкий", "h_c_preset", {"preset": "permissive"}, key="P", safe=False)
A("c-backup", "config", "Резервная копия конфига", "h_conf_backup", {}, key="b")
A("c-restore", "config", "Восстановить конфиг", "h_conf_restore", {}, key="R", safe=False)
A("c-validate", "config", "Проверка ключей", "h_conf_validate", {}, key="V")
A("c-editor", "config", "$EDITOR", "h_conf_editor", {}, key="E", safe=False)
A("c-export", "config", "Копия конфига в выгрузки", "h_c_export", {}, key="x")
A("c-diff", "config", "Отличия от умолчаний", "h_c_diff", {}, key="f")
A("c-reset-sel", "config", "Сбросить выбранное", "h_c_reset_sel", {}, key="r", safe=False)
A("c-reset-all", "config", "Сбросить весь конфиг", "h_c_reset_all", {}, key="Z", safe=False)
A("c-help-sel", "config", "Описание выбранного ключа", "h_c_help_sel", {}, key="d")
for _k2, _d2 in CONF_DOC.items():
    A("c-doc-" + _k2, "config", "Справка: " + _k2, "h_path_show",
      {"label": _k2, "path": _d2 + " | по умолчанию: '" + CONF_DEFAULTS.get(_k2, "?") + "'"})

# --- журнал -------------------------------------------------------------------
A("l-filter-all", "logs", "Показать все сканы", "h_l_filter", {"mode": "all"}, key="a")
A("l-filter-threats", "logs", "Только с угрозами", "h_l_filter", {"mode": "threats"}, key="t")
A("l-filter-clean", "logs", "Только чистые", "h_l_filter", {"mode": "clean"}, key="n")
A("l-filter-cycle", "logs", "Фильтр: цикл", "h_l_filter_cycle", {}, key="y")
A("l-range-today", "logs", "Период: сегодня", "h_l_range", {"mode": "today"}, key="o")
A("l-range-week", "logs", "Период: неделя", "h_l_range", {"mode": "week"}, key="w")
A("l-range-all", "logs", "Период: всё время", "h_l_range", {"mode": "all"})
for _k2 in ("ts", "threats", "seconds"):
    A("l-sort-" + _k2, "logs", "Сорт: " + _k2, "h_l_sort", {"key": _k2})
A("l-sort-cycle", "logs", "Сорт: цикл", "h_l_sort_cycle", {}, key="s")
A("l-search", "logs", "Поиск", "h_l_search", {}, key="/", input=True)
A("l-detail", "logs", "Детали скана", "h_l_detail", {}, key=None)
A("l-raw", "logs", "Сырой журнал (хвост)", "h_l_raw", {}, key="r")
A("l-export-jsonl", "logs", "Выгрузка JSONL", "h_l_export", {"fmt": "json"})
A("l-export-csv", "logs", "Выгрузка CSV", "h_l_export", {"fmt": "csv"})
A("l-export-txt", "logs", "Выгрузка TXT", "h_l_export", {"fmt": "txt"})
A("l-export-md", "logs", "Выгрузка Markdown", "h_l_export", {"fmt": "md"})
A("l-export-pick", "logs", "Выгрузка: выбор формата", "h_l_export_pick", {}, key="e", input=True)
A("l-clear", "logs", "Стереть журнал", "h_l_clear", {}, key="X", safe=False)
A("l-tail", "logs", "Хвост журнала", "h_l_tail", {}, key="f")
A("l-dir", "logs", "Каталог журналов", "h_l_dir", {}, key="d")
A("l-copy-last", "logs", "Последний скан в файл", "h_l_copy_last", {}, key="c")

# --- doctor --------------------------------------------------------------------
A("dd-probe-py", "doctor", "Проверить ядро py", "h_d_probe", {"eng": "py"}, key=None)
A("dd-probe-rs", "doctor", "Проверить ядро rs", "h_d_probe", {"eng": "rs"})
A("dd-probe-cpp", "doctor", "Проверить ядро cpp", "h_d_probe", {"eng": "cpp"})
A("dd-probe-custom", "doctor", "Проверить своё ядро", "h_d_probe", {"eng": "custom"})
A("dd-probe-pick", "doctor", "Проверить ядро: выбор", "h_d_probe_pick", {}, key="e", input=True)
A("dd-path-pick", "doctor", "Показать путь: выбор", "h_d_path_pick", {}, key="p", input=True)
for _w2 in ("conf", "db", "state", "quar", "logs", "exports"):
    A("dd-path-" + _w2, "doctor", "Путь: " + _w2, "h_d_path", {"which": _w2})

# --- конструктор ----------------------------------------------------------------
A("f-lang-py", "forge", "Язык: Python", "h_f_lang", {"lang": "py"})
A("f-lang-rs", "forge", "Язык: Rust", "h_f_lang", {"lang": "rs"})
A("f-lang-cpp", "forge", "Язык: C++", "h_f_lang", {"lang": "cpp"})
A("f-lang-cycle", "forge", "Язык: цикл", "h_f_lang_cycle", {}, key="l")
for _m2, _d2, _b2 in FORGE_MODS:
    A("f-mod-" + _m2, "forge", "Модуль: %s (%s)" % (_m2, _d2), "h_f_toggle", {"mod": _m2}, key=None)
A("f-name", "forge", "Имя ядра", "h_f_name", {}, key="n", input=True)
A("f-gen", "forge", "Сгенерировать ядро", "h_f_generate", {}, key="g", safe=False)
A("f-build", "forge", "Сгенерировать + сборка", "h_f_generate", {"build": True}, key="b", safe=False)
A("f-build-test", "forge", "Сборка + тест", "h_f_generate", {"build": True, "test": True}, key="t", safe=False)
A("f-setdef", "forge", "Сделать ядром по умолчанию", "h_f_generate", {"build": True, "test": True, "setdef": True}, key="d", safe=False)
A("f-mods-off", "forge", "Выключить все модули", "h_f_mods_off", {}, safe=False)
A("f-mods-def", "forge", "Базовый набор модулей", "h_f_mods_default", {}, safe=False)
A("f-dir", "forge", "Каталог шаблонов", "h_f_dir", {}, key="o")
A("f-tpl-py", "forge", "Шаблон py", "h_f_tpl", {"lang": "py"})
A("f-tpl-rs", "forge", "Шаблон rs", "h_f_tpl", {"lang": "rs"})
A("f-tpl-cpp", "forge", "Шаблон cpp", "h_f_tpl", {"lang": "cpp"})
A("f-tpl-pick", "forge", "Шаблон: выбор", "h_f_tpl_pick", {}, key="y", input=True)

# --- плагины / темы / ключи / движок / уведомления -------------------------------
A("p-reload", "plugins", "Перечитать плагины", "h_p_reload", {}, key="r")
A("p-toggle", "plugins", "Включить или выключить плагин", "h_p_toggle", {}, key="t")
A("p-view", "plugins", "Просмотр плагина", "h_p_view", {}, key=None)
A("p-dir", "plugins", "Каталоги плагинов", "h_p_dir", {}, key="o")
A("k-export", "keys", "Реестр в файл", "h_k_export", {}, key="e")
A("k-search", "keys", "Поиск по реестру", "h_t_search", {}, key="/", input=True)  # переиспользуем: поиск по таблице keys через /
A("e-set-py", "engine", "Ядро: py", "h_e_set", {"eng": "py"})
A("e-set-rs", "engine", "Ядро: rs", "h_e_set", {"eng": "rs"})
A("e-set-custom", "engine", "Ядро: custom", "h_e_set", {"eng": "custom"}, input=True)
A("e-set-sel", "engine", "Сделать выбранным", "h_e_set_sel", {}, key=None, input=True)
A("e-probe-py", "engine", "Проверить py", "h_e_probe", {"eng": "py"})
A("e-probe-rs", "engine", "Проверить rs", "h_e_probe", {"eng": "rs"})
A("e-probe-cpp", "engine", "Проверить cpp", "h_e_probe", {"eng": "cpp"})
A("e-probe-custom", "engine", "Проверить custom", "h_e_probe", {"eng": "custom"})
A("e-probe-sel", "engine", "Проверить выбранное", "h_e_probe_sel", {}, key="p")
A("e-edit-custom", "engine", "Путь своего ядра", "h_e_edit_custom", {}, key="c", input=True)
A("e-test", "engine", "Selftest текущего ядра", "h_e_test_scan", {}, key="t")
A("e-show", "engine", "Показать default", "h_e_show_default", {}, key="s")
A("n-set-threats", "notify", "notify_on: threats", "h_n_set", {"mode": "threats"}, key="t")
A("n-set-always", "notify", "notify_on: always", "h_n_set", {"mode": "always"}, key="a")
A("n-set-never", "notify", "notify_on: never", "h_n_set", {"mode": "never"}, key="n")
A("n-cycle", "notify", "notify_on: цикл", "h_n_cycle", {}, key="y")
A("n-edit-cmd", "notify", "Править notify_cmd", "h_n_edit_cmd", {}, key="c", input=True)
A("n-last", "notify", "Последнее уведомление", "h_n_last", {}, key="l")
A("n-test", "notify", "Отправить тест", "h_notify_test", {}, key="s", safe=False)

# --------------------------------------------------------------- экраны -----
SCREENS = {
    "dashboard": {"title": "Сводка", "draw": s_dashboard, "table": None,
                  "hints": [("2", "скан"), ("3", "угрозы"), ("4", "карантин"), ("5", "база"),
                            ("6", "обновл."), ("7", "журнал"), ("8", "конфиг")], "primary": None},
    "scan": {"title": "Скан", "draw": s_scan, "table": None,
             "hints": [("s", "начать"), ("Q", "+карантин"), ("p", "путь"), ("O", "обзор"),
                       ("g", "порог"), ("x", "стоп")],
             "primary": "sc-start"},
    "threats": {"title": "Угрозы", "draw": s_threats, "table": "threats",
                "hints": [("v", "sev"), ("y", "тип"), ("s", "сорт"), ("q", "в карантин"), ("e", "выгрузка")],
                "primary": "t-detail"},
    "quar": {"title": "Карантин", "draw": s_quar, "table": "quar",
             "hints": [("Enter", "вернуть"), ("A", "все"), ("i", "инфо"), ("x", "удалить"), ("e", "выгрузка")],
             "primary": "q-restore"},
    "db": {"title": "База", "draw": s_db, "table": "db",
           "hints": [("a", "добавить"), ("D", "удалить"), ("v", "проверка"), ("g", "подписать"), ("e", "выгрузка")],
           "primary": "db-raw"},
    "update": {"title": "Обновление базы", "draw": s_update, "table": None,
               "hints": [("u", "обновить"), ("d", "дельта"), ("c", "версия"), ("h", "pin")],
               "primary": "u-now"},
    "net": {"title": "Сеть и источники", "draw": s_net, "table": None,
            "hints": [("D", "диагностика"), ("s", "источники"), ("f", "скачать"),
                      ("b", "собрать"), ("u", "обновить")],
            "primary": None},
    "sched": {"title": "Расписание", "draw": s_sched, "table": None,
              "hints": [("S/D", "вкл скан/базу"), ("X/Y", "выкл"), ("c", "cron")], "primary": "s-status-scan"},
    "config": {"title": "Конфиг", "draw": s_config, "table": "conf",
               "hints": [("Enter", "править"), ("d", "описание"), ("B", "профиль"), ("f", "отличия")],
               "primary": "c-edit-sel"},
    "logs": {"title": "Журнал", "draw": s_logs, "table": "logs",
             "hints": [("t", "фильтр"), ("o/w", "период"), ("s", "сорт"), ("e", "выгрузка")],
             "primary": "l-detail"},
    "doctor": {"title": "Диагностика", "draw": s_doctor, "table": None,
               "hints": [("e", "ядро"), ("t", "selftest"), ("v", "версии")], "primary": "g-doctor"},
    "forge": {"title": "Конструктор ядер", "draw": s_forge, "table": "forge",
              "hints": [("Space", "модуль"), ("l", "язык"), ("g", "сгенерировать"), ("d", "по умолч.")],
              "primary": "f-gen"},
    "plugins": {"title": "Плагины", "draw": s_plugins, "table": "plugins",
                "hints": [("Enter", "просмотр"), ("t", "вкл/выкл"), ("o", "каталог")], "primary": "p-view"},
    "themes": {"title": "Темы", "draw": s_themes, "table": "themes",
               "hints": [("Enter", "применить"), ("n/p", "след/пред"), ("m", "случайная")],
               "primary": "th-apply"},
    "keys": {"title": "Все действия", "draw": s_keys, "table": "keys",
             "hints": [("/", "поиск"), ("e", "в файл")], "primary": None},
    "engine": {"title": "Ядра скана", "draw": s_engine, "table": "engines",
               "hints": [("Enter", "сделать основным"), ("p", "проверить"), ("c", "custom путь")],
               "primary": "e-set-sel"},
    "notify": {"title": "Уведомления", "draw": s_notify, "table": None,
               "hints": [("t/a/n", "режим"), ("c", "команда"), ("s", "тест")], "primary": "n-edit-cmd"},
    "help": {"title": "Справка", "draw": s_help, "table": None, "hints": [], "primary": None},
    "about": {"title": "О программе", "draw": s_about, "table": None, "hints": [], "primary": None},
}

# ------------------------------------------------------------- диспетчер ----
HANDLERS = {n: f for n, f in list(globals().items()) if n.startswith("h_") and callable(f)}
BY_ID = {}
BIND = {}
for _a in ACTIONS:
    if _a["id"] in BY_ID: raise SystemExit("реестр: дубликат id " + _a["id"])
    BY_ID[_a["id"]] = _a
    if _a["h"] not in HANDLERS: raise SystemExit("реестр: нет обработчика " + _a["h"])
    if _a["screen"] not in SCREENS and _a["screen"] != "глобально":
        raise SystemExit("реестр: нет экрана " + _a["screen"])
    if _a["key"]:
        _kk = _a["key"]
        _kv = 32 if _kk == "Space" else (ord(_kk) if len(_kk) == 1 else None)
        if _kv is None: raise SystemExit("реестр: плохая клавиша %r у %s" % (_kk, _a["id"]))
        if (_a["screen"], _kv) in BIND: raise SystemExit("реестр: клавиша занята %s %r" % (_a["screen"], _kk))
        BIND[(_a["screen"], _kv)] = _a["id"]

def do(app, aid):
    a = BY_ID.get(aid)
    if not a: app.toast("нет действия: " + aid, "err"); return
    try: HANDLERS[a["h"]](app, **a["p"])
    except _Empty as e: app.toast(str(e), "warn")
    except Exception as e:  # действие не роняет TUI
        app.toast("ошибка: %s" % e, "err")
        app.smoke_log.append("[FAIL] %s: %r" % (aid, e))

GOTO_KEYS = {ord(c): sid for c, sid in zip("12345678",
             ("dashboard", "scan", "threats", "quar", "db", "update", "logs", "config"))}

def run(app):
    """Главный цикл: глобальные клавиши → реестр экрана → таблица."""
    while not app.quit:
        app.pump_scan(); app.frame()
        k = app.scr.getch()
        if k == -1: time.sleep(0.03); continue
        if k == curses.KEY_MOUSE and app.mouse_on:
            try:
                _mid, mx, my, _z, bstate = curses.getmouse()
                if bstate & curses.BUTTON4_PRESSED: app.t(SCREENS[app.screen_id]["table"]).handle(curses.KEY_UP) if SCREENS[app.screen_id].get("table") else None
                elif bstate & curses.BUTTON5_PRESSED: app.t(SCREENS[app.screen_id]["table"]).handle(curses.KEY_DOWN) if SCREENS[app.screen_id].get("table") else None
            except curses.error: pass
            continue
        if k in (G_QUIT,): h_quit(app); continue
        if k == G_REFRESH: h_refresh(app); continue
        if k == G_THEME: h_theme_next(app, 1); continue
        if k == G_PALETTE: h_palette(app); continue
        if k == G_MOUSE: h_mouse_toggle(app); continue
        if k == curses.KEY_F2: h_rail_toggle(app); continue
        if k == G_ASCII: h_ascii_toggle(app); continue
        if k == G_BELL: h_bell_toggle(app); continue
        if k == ord("?"): h_help(app); continue
        if k == KEY_ESC: app.screen_id = "dashboard"; continue
        if k in GOTO_KEYS: app.screen_id = GOTO_KEYS[k]; continue
        aid = BIND.get((app.screen_id, k))
        if aid: do(app, aid); continue
        tname = SCREENS.get(app.screen_id, {}).get("table")
        if tname:
            if app.t(tname).handle(k): continue
            if k == KEY_ENT:
                prim = SCREENS[app.screen_id].get("primary")
                if prim: do(app, prim); continue

# -------------------------------------------------------------------- main ---
def _validate():
    assert len(ACTIONS) >= 300, "реестр меньше 300: %d" % len(ACTIONS)
    assert len(SCREENS) == 19, "экранов: %d" % len(SCREENS)

def _smoke(app):
    app.headless = True
    fails = 0
    for sid in SCREENS:
        app.screen_id = sid; app.frame(); app.frame()
    for a in ACTIONS:
        if a["input"] or not a["safe"]: continue
        app.screen_id = a["screen"] if a["screen"] in SCREENS else app.screen_id
        do(app, a["id"]); app.frame()
    for ln in app.smoke_log:
        if ln.startswith("[FAIL]"): fails += 1
    os.makedirs(STATE, exist_ok=True)
    with open(os.path.join(STATE, "tui-smoke.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(app.smoke_log) or "(пусто)")
    return "экранов: %d, действий в реестре: %d, выполнено в smoke: %d, провалов: %d" % (
        len(SCREENS), len(ACTIONS), len(app.smoke_log), fails)

def main(argv):
    theme = conf_get("tui_theme", "midnight")
    args = list(argv)
    if "--version" in args or "-V" in args:
        print("shav-tui", VERSION); return 0
    if "--list-themes" in args:
        print("\n".join(THEME_ORDER)); return 0
    if "--count-actions" in args:
        _validate(); bad = [a["id"] for a in ACTIONS if a["h"] not in HANDLERS]
        if bad: print("нет обработчиков: %s" % ", ".join(bad), file=sys.stderr); return 1
        print(len(ACTIONS)); return 0
    if "--list-actions" in args:
        for a in ACTIONS: print("%-18s %-10s %-6s %s" % (a["id"], a["screen"], a.get("key") or "-", a["label"]))
        return 0
    if "--theme" in args:
        i = args.index("--theme")
        if i + 1 >= len(args):
            print("--theme: нужно имя темы (см. --list-themes)", file=sys.stderr)
            return 2
        theme = args[i + 1]
        if theme not in THEME_ORDER:
            print("--theme: неизвестная тема: %s (см. --list-themes)" % theme, file=sys.stderr)
            return 2
        del args[i:i + 2]
    if "--smoke" in args:
        rep = []
        def _go(scr):
            app = App(scr, theme=theme); app.headless = True
            rep.append(_smoke(app))
        curses.wrapper(_go)
        print("SMOKE OK:", rep[0] if rep else "нет отчёта"); return 0
    cli(["logs", "line", "tui", "старт TUI"])
    curses.wrapper(lambda scr: run(App(scr, theme=theme)))
    cli(["logs", "line", "tui", "выход из TUI"])
    return 0

# --- патч: поиск по реестру (отдельный обработчик, а не переиспользование) ---
def h_k_search(app):
    v = app.m_input("Поиск по реестру действий", app.t("keys").search)
    if v is not None: app.t("keys").search = v
for _a in ACTIONS:
    if _a["id"] == "k-search": _a["h"] = "h_k_search"
HANDLERS["h_k_search"] = h_k_search

# точка входа — после всех патчей реестра, иначе они не успевают примениться
if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
