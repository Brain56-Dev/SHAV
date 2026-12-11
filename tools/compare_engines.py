#!/usr/bin/env python3
# tools/compare_engines.py — сравнение движков shav на одном корпусе (#126).
#
# Один и тот же набор файлов прогоняется через доступные ядра и профили;
# находки сравниваются по (файл, правило), а не только по числу совпадений.
# Каждое расхождение либо объяснено известной разницей возможностей, либо
# попадает в «unexplained» и делает проверку неуспешной.
#
#   python3 tools/compare_engines.py [--corpus DIR] [--json FILE] [--small]
#
# Код возврата: 0 — необъяснённых расхождений нет, 1 — есть, 2 — ошибка.
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EICAR = (b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-"
         b"TEST-FILE!$H+H*")

# известные различия возможностей движков (объяснения для отчёта)
HEUR_KINDS = {"entropy", "elf", "zip", "tar", "dbl", "pe", "script", "zipbomb"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def make_corpus(d):
    """Детерминированный корпус: чистые файлы, EICAR, архив с EICAR,
    высокоэнтропийный файл, пустой файл и файл без прав чтения."""
    os.makedirs(d, exist_ok=True)
    files = {}
    p = os.path.join(d, "clean.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("обычный текстовый файл, ничего опасного\n" * 50)
    files["clean.txt"] = p
    p = os.path.join(d, "eicar.txt")
    with open(p, "wb") as f:
        f.write(EICAR)
    files["eicar.txt"] = p
    p = os.path.join(d, "high-entropy.bin")
    with open(p, "wb") as f:
        f.write(os.urandom(4096))
    files["high-entropy.bin"] = p
    p = os.path.join(d, "empty.bin")
    open(p, "wb").close()
    files["empty.bin"] = p
    p = os.path.join(d, "archive.zip")
    inner = os.path.join(d, "inside-eicar.txt")
    with open(inner, "wb") as f:
        f.write(EICAR)
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(inner, "inside-eicar.txt")
    os.unlink(inner)
    files["archive.zip"] = p
    p = os.path.join(d, "noaccess.bin")
    with open(p, "wb") as f:
        f.write(b"secret")
    os.chmod(p, 0)
    files["noaccess.bin"] = p
    return files


def run_core(core, db, corpus, profile):
    """Запуск ядра: (findings, seconds, rc, stderr)."""
    if core == "py":
        cmd = [sys.executable, os.path.join(ROOT, "core-py", "shav-core-py"),
               "scan", "--db", db, "--profile", profile, "--progress", corpus]
        env = dict(os.environ, SHAV_CONF="/dev/null")
    else:
        cmd = [os.path.join(ROOT, "bin", "shav-scan"), "scan", "--db", db,
               "--profile", profile, "--progress", corpus]
        env = dict(os.environ)
    t0 = time.monotonic()
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    sec = time.monotonic() - t0
    findings = []
    for line in (r.stdout or "").splitlines():
        parts = line.split("\t")
        if parts and parts[0] == "THREAT" and len(parts) >= 6:
            findings.append({"path": parts[1], "name": parts[2],
                             "severity": parts[3], "kind": parts[4],
                             "detail": parts[5]})
    return findings, sec, r.returncode, (r.stderr or "")[-400:]


def key_of(f):
    return (f["path"], f["name"])


def explain(key, present_in, absent_in, profiles):
    """Известная причина расхождения или None (необъяснённое)."""
    path, name = key
    inner = "!" in path
    if inner:
        return "скан внутри архивов (только py)"
    for f in present_in:
        if f["kind"] in HEUR_KINDS or f["kind"] == "heuristic":
            return "эвристика движка (%s), в fast отключена" % f["kind"]
    for eng in absent_in:
        if profiles[eng] == "fast" and \
                any(f["kind"] in ("content", "regex") for f in present_in):
            return "профиль fast не проверяет regex по содержимому"
    return None


def main(argv):
    ap = argparse.ArgumentParser(description="сравнение движков shav")
    ap.add_argument("--corpus", default="", help="каталог корпуса (создаётся при отсутствии)")
    ap.add_argument("--db", default=os.path.join(ROOT, "db", "signatures.db"))
    ap.add_argument("--json", default="", help="куда записать машиночитаемый отчёт")
    ap.add_argument("--small", action="store_true", help="без rs, только py fast/deep")
    o = ap.parse_args(argv)

    tmp = ""
    corpus = o.corpus
    if not corpus:
        tmp = tempfile.mkdtemp(prefix="shav-corpus.")
        corpus = tmp
    try:
        files = make_corpus(corpus)
        engines = [("py", "deep"), ("py", "fast")]
        if not o.small and os.path.exists(os.path.join(ROOT, "bin", "shav-scan")):
            engines += [("rs", "deep"), ("rs", "fast")]
        results = []
        for core, prof in engines:
            eng = f"{core}-{prof}"
            findings, sec, rc, err = run_core(core, o.db, corpus, prof)
            results.append({"id": eng, "core": core, "profile": prof,
                            "seconds": round(sec, 4), "rc": rc,
                            "threats": len(findings), "findings": findings,
                            "stderr_tail": err})
            print(f"[{eng}] находок {len(findings)}, {sec:.3f}с, rc={rc}",
                  file=sys.stderr)
        profiles = {r["id"]: r["profile"] for r in results}
        keys = sorted({key_of(f) for r in results for f in r["findings"]})
        diffs = []
        unexplained = 0
        for key in keys:
            present = [f for r in results for f in r["findings"]
                       if key_of(f) == key]
            engs = sorted({r["id"] for r in results
                           if any(key_of(f) == key for f in r["findings"])})
            absent = [r["id"] for r in results if r["id"] not in engs]
            if not absent:
                continue
            why = explain(key, present, absent, profiles)
            item = {"path": key[0].replace(corpus, "").lstrip("/"),
                    "name": key[1], "present_in": engs,
                    "absent_in": absent, "explained": why}
            if why is None:
                unexplained += 1
            diffs.append(item)
        report = {
            "tool": "shav", "kind": "engine-compare",
            "version": open(os.path.join(ROOT, "shav"), encoding="utf-8").read()
                          .split('VERSION="', 1)[1].split('"', 1)[0],
            "corpus": {"files": sorted(files), "dir": corpus},
            "db": {"path": o.db, "sha256": sha256_file(o.db)},
            "engines": [{k: r[k] for k in ("id", "core", "profile", "seconds",
                                           "rc", "threats")}
                        for r in results],
            "diffs": diffs,
            "unexplained": unexplained,
            "ok": unexplained == 0,
        }
        if o.json:
            with open(o.json, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=1)
            print("отчёт: %s" % o.json, file=sys.stderr)
        else:
            print(json.dumps(report, ensure_ascii=False, indent=1))
        for d in diffs:
            mark = "ok " if d["explained"] else "!! "
            print("%s%s: есть в %s, нет в %s — %s" %
                  (mark, d["name"], ",".join(d["present_in"]),
                   ",".join(d["absent_in"]), d["explained"] or "НЕ ОБЪЯСНЕНО"),
                  file=sys.stderr)
        return 0 if unexplained == 0 else 1
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
