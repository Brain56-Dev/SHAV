#!/usr/bin/env python3
# lib/clamav2shav.py — конвертер баз ClamAV в формат shav.
#   .hsb/.hdb: HASH:SIZE:NAME — sha256 → H-записи; md5 пропускается (shav хранит только sha256)
#   .ndb/.nsb: NAME:OFFSET:HEX:FLAGS… — печатные HEX-сигнатуры → R-записи, прочие пропускаются
# Сжатые .cvd/.cld не поддерживаются (распаковка: sigtool --unpack-current-cvd).
# Ключи: --severity low|medium|high|critical (по умолчанию high); --merge — дописать
# результат в активную базу ($SHAV_DB/signatures.db) с резервной копией .bak.
import os
import re
import sys

SEVS = ("low", "medium", "high", "critical")
HEX_RE = re.compile(r"^[0-9A-Fa-f]+$")


def esc_ere(s):
    out = []
    for ch in s:
        if ch in "\\^$.[]|()*+?{}":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def convert(paths, sev):
    lines = []
    n_hash = n_sig = skip = 0
    for path in paths:
        ext = os.path.splitext(path)[1].lower()
        try:
            fh = open(path, encoding="utf-8", errors="replace")
        except OSError as e:
            print(f"clamav2shav: не прочитан {path}: {e}", file=sys.stderr)
            continue
        with fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if ext in (".hsb", ".hdb"):
                    parts = line.split(":")
                    if len(parts) < 3:
                        skip += 1
                        continue
                    h = parts[0].strip().lower()
                    name = parts[2].strip().replace("|", "_")
                    if len(h) == 64 and HEX_RE.match(h):
                        lines.append(f"H|{h}|{name}|{sev}")
                        n_hash += 1
                    else:
                        skip += 1  # md5 (.hdb) и мусор
                elif ext in (".ndb", ".nsb"):
                    parts = line.split(":")
                    if len(parts) < 4:
                        skip += 1
                        continue
                    name = parts[0].strip().replace("|", "_")
                    hexsig = parts[2].strip()
                    if not HEX_RE.match(hexsig):  # шаблоны с !/? не переносимы
                        skip += 1
                        continue
                    try:
                        bs = bytes.fromhex(hexsig)
                    except ValueError:
                        skip += 1
                        continue
                    if all(0x20 <= c <= 0x7E for c in bs):
                        lines.append(f"R|{esc_ere(bs.decode('ascii'))}|{name}|{sev}")
                        n_sig += 1
                    else:
                        skip += 1  # непечатные байты в ERE не переносимы
                else:
                    skip += 1
    out = []
    seen = set()
    for l in lines:
        if l not in seen:
            seen.add(l)
            out.append(l)
    return out, n_hash, n_sig, skip


def main(argv):
    sev = "high"
    merge = False
    dry = False
    paths = []
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--severity":
            sev = argv[i + 1]
            i += 2
        elif a == "--merge":
            merge = True
            i += 1
        elif a == "--dry-run":
            dry = True
            i += 1
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        elif a.startswith("--"):
            print(f"clamav2shav: неизвестный ключ {a}", file=sys.stderr)
            return 2
        else:
            paths.append(a)
            i += 1
    if not paths:
        print(__doc__)
        return 2
    if sev not in SEVS:
        print("clamav2shav: severity — low|medium|high|critical", file=sys.stderr)
        return 2
    out, n_hash, n_sig, skip = convert(paths, sev)
    if dry:
        # #45: предварительный отчёт без изменения активной базы
        print(f"dry-run: пригодно {len(out)} (хэшей {n_hash}, regex {n_sig}), "
              f"пропущено {skip}", file=sys.stderr)
        if out:
            print("примеры пригодных:", file=sys.stderr)
            for l in out[:3]:
                print(f"  {l}", file=sys.stderr)
        if skip:
            print("примеры пропущенных:", file=sys.stderr)
            n = 0
            for path in paths:
                ext = os.path.splitext(path)[1].lower()
                try:
                    fh = open(path, encoding="utf-8", errors="replace")
                except OSError:
                    continue
                with fh:
                    for raw in fh:
                        line = raw.strip()
                        if not line or line.startswith("#"):
                            continue
                        if ext in (".hsb", ".hdb") and (":" not in line or len(line.split(":")[0]) != 64):
                            print(f"  {line[:80]!r}", file=sys.stderr)
                            n += 1
                        elif ext in (".ndb", ".nsb") and ":" in line:
                            parts = line.split(":")
                            if len(parts) >= 3 and not HEX_RE.match(parts[2].strip()):
                                print(f"  {line[:80]!r}", file=sys.stderr)
                                n += 1
                        if n >= 3:
                            break
                if n >= 3:
                    break
        return 0
    if merge:
        dbdir = os.environ.get("SHAV_DB")
        if not dbdir:
            print("clamav2shav: --merge требует SHAV_DB", file=sys.stderr)
            return 2
        os.makedirs(dbdir, exist_ok=True)
        db = os.path.join(dbdir, "signatures.db")
        if os.path.exists(db):
            with open(db, "rb") as f:
                data = f.read()
            with open(db + ".bak", "wb") as f:
                f.write(data)
        with open(db, "a", encoding="utf-8") as f:
            f.write("\n".join(out) + ("\n" if out else ""))
    sys.stdout.write("\n".join(out) + ("\n" if out else ""))
    print(f"импортировано: {len(out)} (хэшей {n_hash}, regex {n_sig}), пропущено: {skip}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
