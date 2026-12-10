#!/usr/bin/env python3
# tools/scan_diff.py — сравнение двух JSON-отчётов скана (#54).
#   python3 tools/scan_diff.py OLD.json NEW.json
# Печатает по файлам: новое, было и осталось, нет в новом отчёте.
# ВАЖНО: «нет в новом отчёте» — это не «исправлено»: если новый скан был
# частичным (другой путь/движок/база), отсутствие строки не значит очистку.
import json
import os
import sys


def load(path):
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    findings = d.get("findings") or []
    by_path = {}
    for fnd in findings:
        by_path.setdefault(fnd.get("path") or "?", []).append(fnd)
    return d, by_path


def meta(d):
    return {
        "core": d.get("core") or d.get("engine") or "?",
        "scanned": d.get("scanned") or 0,
        "threats": d.get("threats") or 0,
        "errors": d.get("errors") or 0,
        "paths": d.get("paths") or [],
    }


def main(argv):
    if len(argv) != 3:
        print("использование: scan_diff.py OLD.json NEW.json", file=sys.stderr)
        return 2
    try:
        d_old, old = load(argv[1])
        d_new, new = load(argv[2])
    except (OSError, ValueError) as e:
        print("не удалось прочитать отчёты: %s" % e, file=sys.stderr)
        return 2
    m_old, m_new = meta(d_old), meta(d_new)

    # предупреждение о разных условиях: «нет в новом» может быть из-за охвата
    cond = []
    if m_old["core"] != m_new["core"]:
        cond.append("движок %s → %s" % (m_old["core"], m_new["core"]))
    if sorted(m_old["paths"]) != sorted(m_new["paths"]):
        cond.append("корни скана отличаются")
    if m_old["scanned"] and m_new["scanned"] and m_old["scanned"] != m_new["scanned"]:
        cond.append("проверено файлов %s → %s" % (m_old["scanned"], m_new["scanned"]))

    old_paths = set(old)
    new_paths = set(new)
    kept = sorted(old_paths & new_paths)
    added = sorted(new_paths - old_paths)
    gone = sorted(old_paths - new_paths)

    print("OLD: core=%s checked=%s threats=%s errors=%s paths=%s" % (
        m_old["core"], m_old["scanned"], m_old["threats"], m_old["errors"],
        len(m_old["paths"])))
    print("NEW: core=%s checked=%s threats=%s errors=%s paths=%s" % (
        m_new["core"], m_new["scanned"], m_new["threats"], m_new["errors"],
        len(m_new["paths"])))
    if cond:
        print("ВНИМАНИЕ: %s — «нет в новом» НЕ значит «исправлено»." %
              "; ".join(cond))
    print()
    print("НОВОЕ (в новом отчёте, не было в старом): %d" % len(added))
    for p in added:
        print("  + %s" % p)
        for f in new[p]:
            print("      [%s] %s (%s)" % (f.get("severity"), f.get("name"),
                                          f.get("type")))
    print()
    print("БЫЛО И ОСТАЛОСЬ: %d" % len(kept))
    for p in kept:
        print("  = %s" % p)
    print()
    print("НЕТ В НОВОМ ОТЧЁТЕ: %d" % len(gone))
    for p in gone:
        print("  - %s" % p)
        for f in old[p]:
            print("      [%s] %s (%s)" % (f.get("severity"), f.get("name"),
                                          f.get("type")))
    print()
    print("итог: новых файлов с находками %d, осталось %d, нет в новом %d"
          % (len(added), len(kept), len(gone)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))