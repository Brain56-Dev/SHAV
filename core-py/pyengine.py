#!/usr/bin/env python3
"""pyengine.py — анализ одного файла для shav-core-py (контракт shav-result/1).

Зачем отдельный модуль: ядро совмещает обход каталогов, кэш, отчёты, прогресс и
сам разбор файла. Здесь разбор одного файла отделён от обвязки: на вход — путь,
неизменяемый снимок базы и лимиты, на выход — структурированный результат
(находки с rule_id, покрытие, причина пропуска, ошибка).

Включается явно: SHAV_PY_ENGINE=v2. По умолчанию ядро идёт старым путём, поэтому
формат вывода, коды возврата и поведение не меняются (см. #120, #121).

Модуль не импортирует ядро: матчер (сигнатуры, эвристики) передаётся объектом с
методами check_signatures(path, size, db, limits) и heuristics(path, size,
findings). Так правила остаются в одном экземпляре на оба пути, а сравнение
старого и нового путей возможно на одном корпусе (#126).

Только stdlib. Лицензия: MIT.
"""

import hashlib
import os
import time

CONTRACT = "shav-result/1"
ENGINE_NAME = "pyengine"
ENGINE_VERSION = "1.0.0"

# Технический статус задачи/файла отдельно от вердикта «чисто/находки».
STATUS_CLEAN = "clean"          # проверено, находок нет
STATUS_FINDINGS = "findings"    # проверено, есть находки
STATUS_PARTIAL = "partial"      # проверено частично: пропуск, ошибка покрытия
STATUS_ERROR = "error"          # файл не проверен вовсе

# Причины пропуска: стабильные машинные коды, а не текст.
SKIP_TOO_LARGE = "too_large"
SKIP_UNREADABLE = "unreadable"
SKIP_NOT_FILE = "not_a_file"
SKIP_UNCHANGED = "unchanged"
SKIP_EXCLUDED = "excluded"
SKIP_LIMIT = "limit"

RULE_PREFIX = {
    "hash": "H", "md5": "M", "byte": "B", "content": "R", "name": "F",
    "heuristic": "E", "zip": "A", "tar": "A",
}

GROUP_OF = {
    "hash": "H", "md5": "M", "byte": "B", "content": "R", "name": "F",
    "heuristic": "E", "zip": "archives:zip", "tar": "archives:tar",
}

HEUR_GROUPS = ("dbl", "elf", "pe", "script", "entropy", "zipbomb")


def rule_id(typ, name):
    """Стабильный идентификатор правила: префикс типа + 10 hex sha256.

    Зависит только от типа и имени правила, поэтому одинаков во всех движках
    (Python и Rust считают одинаково) и не меняется между запусками.
    """
    h = hashlib.sha256(("%s|%s" % (typ, name)).encode("utf-8", "replace")).hexdigest()
    return "%s-%s" % (RULE_PREFIX.get(typ, "X"), h[:10])


def finding(path, name, sev, typ, detail, group=None):
    """Находка контракта: стабильный rule_id, путь, тип, объяснение."""
    return {
        "rule_id": rule_id(typ, name),
        "path": path,
        "name": name,
        "severity": sev,
        "type": typ,
        "group": group or GROUP_OF.get(typ, "other"),
        "detail": detail,
    }


def _elapsed_ms(t0):
    return round((time.monotonic() - t0) * 1000.0, 1)


class Limits:
    """Ограничения одного анализа: то, что ядро разрешает движку."""
    __slots__ = ("max_bytes", "regex_bytes", "profile", "heur")

    def __init__(self, max_bytes, regex_bytes, profile="deep", heur=()):
        self.max_bytes = max_bytes
        self.regex_bytes = regex_bytes
        self.profile = "fast" if str(profile).lower() == "fast" else "deep"
        self.heur = tuple(sorted(h for h in heur if h))

    @classmethod
    def from_options(cls, o):
        return cls(o.max_bytes, o.regex_bytes, o.profile, o.heur)

    def as_dict(self):
        return {"max_bytes": self.max_bytes, "regex_bytes": self.regex_bytes,
                "profile": self.profile, "heur": list(self.heur)}


class Snapshot:
    """Неизменяемый снимок базы на время задачи (#123).

    Ревизия фиксируется при загрузке: обновление базы применяется к новым
    задачам, а не посреди текущего скана. db держится приватно — наружу
    отдаётся только описание, чтобы движок не менял базу на ходу.
    """
    __slots__ = ("path", "revision", "sigs", "bad", "unsupported", "groups",
                 "loaded_at", "db")

    def __init__(self, path, revision, sigs, bad, unsupported, groups,
                 loaded_at, db=None):
        self.path = path
        self.revision = revision
        self.sigs = sigs
        self.bad = bad
        self.unsupported = dict(unsupported or {})
        self.groups = dict(groups or {})
        self.loaded_at = loaded_at
        self.db = db

    @classmethod
    def from_db(cls, db, revision, path="", loaded_at=None):
        groups = {"H": len(db.hashes), "M": len(db.md5), "B": len(db.bytes),
                  "R": len(db.content), "F": len(db.names)}
        return cls(path or getattr(db, "file", ""), revision, len(db), db.bad,
                   getattr(db, "unsupported", {}), groups,
                   loaded_at if loaded_at is not None else time.time(), db)

    def as_dict(self):
        return {"path": self.path, "revision": self.revision, "sigs": self.sigs,
                "bad": self.bad, "unsupported": dict(self.unsupported),
                "groups": dict(self.groups)}


class PyEngine:
    """Разбор обычного файла: лимиты, сигнатуры, эвристики, статус.

    Обход каталогов, параллельность, отчёты, прогресс и кэш остаются в ядре
    (#121): движок отвечает только за один файл и ничего не печатает.
    """

    def __init__(self, matcher, snapshot, limits):
        self.matcher = matcher
        self.snapshot = snapshot
        self.limits = limits

    def analyse_file(self, path):
        t0 = time.monotonic()
        res = {"contract": CONTRACT, "path": path, "status": STATUS_CLEAN,
               "analysed": False, "skipped": None, "error": None, "size": 0,
               "sha256": None, "findings": [],
               "engine": {"name": ENGINE_NAME, "version": ENGINE_VERSION,
                          "profile": self.limits.profile},
               "elapsed_ms": 0.0}
        try:
            md = os.stat(path)
        except OSError as e:
            res["status"] = STATUS_ERROR
            res["error"] = "stat: %s" % (e.strerror or e)
            res["skipped"] = SKIP_UNREADABLE
            res["elapsed_ms"] = _elapsed_ms(t0)
            return res
        if not os.path.isfile(path):
            res["skipped"] = SKIP_NOT_FILE
            res["elapsed_ms"] = _elapsed_ms(t0)
            return res
        size = md.st_size
        res["size"] = size
        if size > self.limits.max_bytes:
            res["skipped"] = SKIP_TOO_LARGE
            res["status"] = STATUS_PARTIAL
            res["elapsed_ms"] = _elapsed_ms(t0)
            return res
        if not os.access(path, os.R_OK):
            res["skipped"] = SKIP_UNREADABLE
            res["status"] = STATUS_PARTIAL
            res["elapsed_ms"] = _elapsed_ms(t0)
            return res
        hexd, findings = self.matcher.check_signatures(
            path, size, self.snapshot.db, self.limits)
        if hexd is None:
            res["status"] = STATUS_ERROR
            res["skipped"] = SKIP_UNREADABLE
            res["error"] = "файл не читается"
            res["elapsed_ms"] = _elapsed_ms(t0)
            return res
        res["sha256"] = hexd
        if self.limits.profile != "fast":
            findings = self.matcher.heuristics(path, size, findings)
        res["findings"] = [finding(path, n, s, t, d) for n, s, t, d in findings]
        res["analysed"] = True
        res["status"] = STATUS_FINDINGS if res["findings"] else STATUS_CLEAN
        res["elapsed_ms"] = _elapsed_ms(t0)
        return res

    def coverage(self):
        """Какие группы правил применены, а какие нет и почему (#123).

        Меньшее покрытие не должно выглядеть чистым результатом, поэтому в
        отчёте всегда перечислены неприменённые группы с причиной.
        """
        db = self.snapshot.db
        applied = []
        skipped = []
        if db is not None:
            if db.hashes:
                applied.append("H")
            if db.md5:
                applied.append("M")
            if db.bytes:
                applied.append("B")
            if db.names:
                applied.append("F")
            if db.content:
                if self.limits.profile == "fast":
                    skipped.append({"group": "R", "reason": "profile=fast"})
                else:
                    applied.append("R")
        for h in HEUR_GROUPS:
            group = "heur:%s" % h
            if self.limits.profile == "fast":
                skipped.append({"group": group, "reason": "profile=fast"})
            elif h not in self.limits.heur:
                skipped.append({"group": group, "reason": "выключено --heur"})
            else:
                applied.append(group)
        for arch in ("zip", "tar"):
            group = "archives:%s" % arch
            if self.limits.profile == "fast":
                skipped.append({"group": group, "reason": "profile=fast"})
            elif arch not in self.limits.heur:
                skipped.append({"group": group, "reason": "выключено --heur"})
            else:
                applied.append(group)
        unsupported = self.snapshot.unsupported
        for kind in sorted(unsupported):
            skipped.append({"group": kind, "reason": "тип не поддерживается",
                            "count": unsupported[kind]})
        return {"profile": self.limits.profile,
                "groups_applied": applied, "groups_skipped": skipped,
                "rules_total": self.snapshot.sigs,
                "rules_applied": max(0, self.snapshot.sigs - sum(unsupported.values())),
                "rules_bad": self.snapshot.bad,
                "unsupported_kinds": sorted(unsupported)}
