#!/bin/sh
# shav-mac/tests/test_m1_cli.sh — локальная проверка CLI-обвязки shav-mac (M1/M2).
#
# Запуск из корня репозитория: shav-mac/tests/test_m1_cli.sh
# Проверяет: установку из shav-mac/, macOS-пути с пробелами, приоритет
# прежних путей без перезаписи, db update из тестового источника, скан EICAR
# на контролируемом профиле, history через shavd, отказ SHAV_ENGINE=rs без
# Rust-ядра и compat-утилиты.
# Это проверка на доступной UNIX-среде (Linux/WSL); приёмка на macOS Monterey
# остаётся за #181/#182 и не подменяется этим прогоном.
set -u
# Тест должен видеть поведение macOS по умолчанию: без унаследованных
# Linux-переменных сеанса и путей.
unset XDG_RUNTIME_DIR SHAVD_SOCKET SHAV_CONF SHAV_DB SHAV_STATE \
      SHAV_ENGINE SHAV_HOME SHAV_MAC_DATA SHAV_PLUGINS 2>/dev/null || :

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$HERE/../.." && pwd)
T=$(mktemp -d "${TMPDIR:-/tmp}/shav-mac-tests.XXXXXX")
trap 'rm -rf "$T"' EXIT INT TERM
SRVPID=""
cleanup_srv() { [ -n "$SRVPID" ] && kill "$SRVPID" 2>/dev/null || :; }
trap 'cleanup_srv; rm -rf "$T"' EXIT INT TERM

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); echo "ok   $*"; }
bad() { FAIL=$((FAIL+1)); echo "FAIL $*" >&2; }
check() { if [ "$1" = 0 ]; then ok "$2"; else bad "$2"; fi; }

echo "== shav-mac M1: установка в чистый HOME с пробелом"
H1="$T/Users/Тест Пользователь"
mkdir -p "$H1"
if HOME="$H1" sh "$ROOT/shav-mac/install.sh" --prefix "$H1/.local" \
     > "$T/install.log" 2>&1; then
  ok "установка shav-mac"
else
  bad "установка shav-mac"
  cat "$T/install.log" >&2
  exit 1
fi
SH="$H1/.local/bin/shav"
APP="$H1/.local/lib/shav"
[ -x "$SH" ]; check $? "обвязка $SH исполняема"
for f in shav bin/shav-core-py bin/shav-db daemon/shavd.py lib/quarantine.sh \
         conf/shav.conf db/signatures.db compat/sha256sum compat/timeout; do
  [ -f "$APP/$f" ]; check $? "в каталоге приложения есть $f"
done
if [ -f "$ROOT/bin/pyengine.py" ] || [ -f "$ROOT/core-py/pyengine.py" ]; then
  [ -f "$APP/bin/pyengine.py" ]; check $? "pyengine.py установлен рядом с ядром"
fi

if HOME="$H1" "$SH" version > "$T/ver.out" 2> "$T/ver.err"; then
  grep -q 'shav 6.4.2' "$T/ver.out"; check $? "version печатает 6.4.2"
  grep -q 'ядро py' "$T/ver.out"; check $? "version показывает Python-ядро"
else
  bad "shav version завершился ошибкой"
  cat "$T/ver.err" >&2
fi
DATA="$H1/Library/Application Support/shav"
[ -f "$DATA/shav.conf" ]; check $? "канонический конфиг создан в Application Support"
[ -f "$DATA/db/signatures.db" ]; check $? "каноническая база создана в Application Support"
[ -d "$DATA/state/quarantine" ]; check $? "канонический каталог состояния создан"
[ -d "$DATA/state/logs" ]; check $? "канонический каталог журналов создан"
[ -d "$DATA/state/run" ]; check $? "каталог сокета демона создан в состоянии"
[ ! -e "$H1/.config/shav/shav.conf" ]; check $? "Linux-путь ~/.config/shav не создаётся"

echo "== shav-mac M1: приоритет прежних путей без перезаписи"
H2="$T/Users/Old User"
mkdir -p "$H2/.config/shav" "$H2/.local/share/shav/db"
printf 'engine_default=py\nlegacy_marker=from_old\n' > "$H2/.config/shav/shav.conf"
printf 'R|legacy-token-xyz|LegacyMarker|low\n' > "$H2/.local/share/shav/db/signatures.db"
HOME="$H2" "$SH" version >/dev/null 2> "$T/h2.err"
CAN2="$H2/Library/Application Support/shav"
grep -q '^legacy_marker=from_old$' "$CAN2/shav.conf"
check $? "прежний конфиг скопирован в канонический"
grep -q '^R|legacy-token-xyz|LegacyMarker|low$' "$CAN2/db/signatures.db"
check $? "прежняя база скопирована в каноническую"
grep -q '^legacy_marker=from_old$' "$H2/.config/shav/shav.conf"
check $? "оригинал прежнего конфига не изменён"
grep -q 'прежние данные скопированы' "$T/h2.err"
check $? "перенос прежних данных подписан"
printf '\ncanonical_marker=kept\n' >> "$CAN2/shav.conf"
printf 'engine_default=py\nlegacy_marker=changed\n' > "$H2/.config/shav/shav.conf"
HOME="$H2" "$SH" conf get legacy_marker > "$T/confget.out" 2>/dev/null || :
grep -q 'from_old' "$T/confget.out"
check $? "при наличии канонического используется канонический конфиг"
grep -q '^canonical_marker=kept$' "$CAN2/shav.conf"
check $? "канонический конфиг не перезаписан"
grep -q '^legacy_marker=changed$' "$H2/.config/shav/shav.conf"
check $? "прежний конфиг остаётся нетронутым"
# Явный SHAV_CONF имеет приоритет над каноническим.
printf 'engine_default=py\nexplicit_marker=explicit\n' > "$T/explicit.conf"
HOME="$H2" SHAV_CONF="$T/explicit.conf" "$SH" conf get explicit_marker \
  > "$T/explicit.out" 2>/dev/null || :
grep -q 'explicit' "$T/explicit.out"
check $? "явный SHAV_CONF сохраняет приоритет"

echo "== shav-mac M1: db update из локального тестового источника"
PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')
mkdir -p "$T/fixture"
printf 'R|mac-update-token-7f3a|MacUpdateRule|low\n' > "$T/fixture/signatures.db"
python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$T/fixture" \
  >/dev/null 2>&1 &
SRVPID=$!
python3 - "$PORT" <<'PY' || :
import socket, sys, time
p = int(sys.argv[1])
for _ in range(60):
    s = socket.socket(); s.settimeout(0.2)
    try:
        s.connect(("127.0.0.1", p)); s.close(); sys.exit(0)
    except OSError:
        time.sleep(0.1)
sys.exit(1)
PY
HOME="$H1" "$SH" conf set "db_update_url=http://127.0.0.1:$PORT/signatures.db" \
  > "$T/confset.out" 2>&1
check $? "db_update_url записан в конфиг"
rc=0
http_proxy= https_proxy= HTTP_PROXY= HTTPS_PROXY= no_proxy=127.0.0.1,localhost \
  HOME="$H1" "$SH" db update > "$T/upd.out" 2>&1 || rc=$?
[ "$rc" = 0 ]; check $? "shav db update завершился с кодом 0"
grep -q 'MacUpdateRule' "$DATA/db/signatures.db"
check $? "обновлённая база содержит сигнатуру тестового источника"
cleanup_srv; SRVPID=""

echo "== shav-mac M1: скан EICAR на контролируемом профиле (<5 с) и история"
H3="$T/Users/Scan User"
mkdir -p "$H3/Documents"
printf '%s' 'X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' \
  > "$H3/Documents/eicar.com"
printf 'hello\n' > "$H3/Documents/readme.txt"
EICAR="$H3/Documents/eicar.com"
HASH=$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$EICAR")
[ "$HASH" = "275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f" ]
check $? "контрольный SHA-256 EICAR совпадает"
python3 - "$SH" "$H3" "$H3/Documents" <<'PY' > "$T/scan.res" 2>&1
import json, os, subprocess, sys, time
sh, home, target = sys.argv[1:4]
files = []
for root, _dirs, names in os.walk(target):
    for n in names:
        p = os.path.join(root, n)
        files.append((p, os.path.getsize(p)))
size = sum(s for _p, s in files)
env = dict(os.environ); env["HOME"] = home
t0 = time.monotonic()
r = subprocess.run([sh, "scan", target, "--json", "--no-log"],
                   env=env, capture_output=True, text=True)
el = time.monotonic() - t0
assert r.returncode == 1, (r.returncode, r.stderr[:300], r.stdout[:200])
d = json.loads(r.stdout)
assert d.get("threats", 0) >= 1, d
names = [f.get("name", "") for f in d.get("findings", [])]
assert any("EICAR" in n for n in names), names
assert el < 5.0, "скан %.2f c >= 5 c" % el
print("   профиль: %d файлов, %d байт; скан %.2f c; core=%s; threats=%s; engine=%s"
      % (len(files), size, el, d.get("core"), d.get("threats"), d.get("core")))
PY
rc=$?
check $? "скан EICAR < 5 с (профиль из 2 файлов)"
if [ "$rc" = 0 ]; then cat "$T/scan.res"; fi

HOME="$H3" "$SH" daemon start > "$T/dstart.out" 2>&1
rc=$?
[ "$rc" = 0 ]; check $? "shavd запускается обвязкой"
# AF_UNIX-путь ≤ 104 байт: при длинном HOME сокет уходит в TMPDIR/shav-<uid>
_sockpath=$(HOME="$H3" "$SH" daemon status 2>/dev/null | sed -n 's/^сокет: //p')
if [ -n "$_sockpath" ] && [ -S "$_sockpath" ] && [ "${#_sockpath}" -le 104 ]; then
  ok "сокет демона существует (длина ${#_sockpath} ≤ 104)"
else
  bad "сокет демона не найден или путь > 104: ${_sockpath:-пусто}"
fi
i=0
while [ "$i" -lt 50 ]; do
  if HOME="$H3" "$SH" daemon rpc '{"cmd":"ping"}' >/dev/null 2>&1; then break; fi
  i=$((i+1)); sleep 0.2
done
if [ "$i" -lt 50 ]; then ok "shavd отвечает на ping"; else bad "shavd не ответил на ping"; fi
python3 - "$SH" "$H3" "$EICAR" <<'PY' > "$T/dscan.res" 2>&1
import json, os, subprocess, sys
sh, home, path = sys.argv[1:4]
env = dict(os.environ); env["HOME"] = home
def rpc(req):
    r = subprocess.run([sh, "daemon", "rpc", json.dumps(req)],
                       env=env, capture_output=True, text=True)
    lines = (r.stdout or "").strip().splitlines()
    return json.loads(lines[-1]) if lines else {}
r = rpc({"cmd": "scan", "path": path, "opts": {"engine": "py"}})
names = [f.get("name", "") for f in (r.get("report") or {}).get("findings", [])]
if not any("EICAR" in n for n in names):
    sys.exit("daemon scan: нет EICAR: %r (%r)" % (names, r))
print("   daemon scan EICAR ok")
PY
check $? "скан через shavd записывает вердикт"
HOME="$H3" "$SH" history "$HASH" > "$T/hist.out" 2> "$T/hist.err"
rc=$?
[ "$rc" = 0 ]; check $? "shav history возвращает код 0"
grep -q "sha256: $HASH" "$T/hist.out"
check $? "shav history содержит sha256"
grep -Eq 'вердиктов: [1-9]' "$T/hist.out"
check $? "shav history показывает записанный вердикт"
HOME="$H3" "$SH" daemon stop >/dev/null 2>&1 || :

echo "== shav-mac M2: явный Rust-движок и отсутствие тихой подмены"
RS_BIN="$APP/bin/shav-scan"
if [ -x "$RS_BIN" ]; then
  rc=0
  HOME="$H3" SHAV_ENGINE=rs "$SH" scan "$EICAR" --json --no-log \
    > "$T/rs_scan.json" 2> "$T/rs_scan.err" || rc=$?
  rs_ok=1
  if [ "$rc" = 1 ]; then
    python3 - "$T/rs_scan.json" <<'PY' >/dev/null 2>&1 || rs_ok=0
import json, sys
d = json.load(open(sys.argv[1]))
assert d.get("core") == "rs", d.get("core")
PY
  else
    rs_ok=0
  fi
  if [ "$rs_ok" = 1 ]; then
    ok "SHAV_ENGINE=rs использует ядро Rust"
  else
    bad "SHAV_ENGINE=rs не подтвердил Rust-ядро (rc=$rc)"
    head -5 "$T/rs_scan.err" >&2 || :
  fi
  mv "$RS_BIN" "$RS_BIN.off"
  rc=0
  HOME="$H3" SHAV_ENGINE=rs "$SH" scan "$EICAR" --json --no-log \
    > "$T/rs_missing.out" 2> "$T/rs_missing.err" || rc=$?
  [ "$rc" = 2 ] && grep -q 'отказ без подмены' "$T/rs_missing.err"
  check $? "SHAV_ENGINE=rs без ядра — явный отказ rc=2, не подмена на Python"
  mv "$RS_BIN.off" "$RS_BIN"
else
  rc=0
  HOME="$H3" SHAV_ENGINE=rs "$SH" scan "$EICAR" --json --no-log \
    > "$T/rs_missing.out" 2> "$T/rs_missing.err" || rc=$?
  [ "$rc" = 2 ] && grep -q 'отказ без подмены' "$T/rs_missing.err"
  check $? "SHAV_ENGINE=rs без ядра — явный отказ rc=2 (rustc не было при сборке)"
  echo "   примечание: bin/shav-scan не собран, Rust-ядро в этой среде не проверено"
fi

echo "== shav-mac compat: sha256sum и timeout"
GOT=$(sh "$ROOT/shav-mac/compat/sha256sum" "$EICAR" | awk '{print $1}')
[ "$GOT" = "$HASH" ]
check $? "compat/sha256sum совпадает с эталоном"
python3 - "$ROOT/shav-mac/compat/timeout" <<'PY' > "$T/tmo.res" 2>&1
import subprocess, sys, time
t0 = time.monotonic()
r = subprocess.run(["sh", sys.argv[1], "1", "sleep", "5"])
el = time.monotonic() - t0
assert r.returncode == 124, r.returncode
assert el < 4.5, el
print("   compat/timeout: rc=124 за %.1f c" % el)
PY
check $? "compat/timeout прерывает команду и возвращает 124"
[ -s "$T/tmo.res" ] && cat "$T/tmo.res"

echo "итог: ok=$PASS fail=$FAIL"
[ "$FAIL" = 0 ] || exit 1
if [ "$(uname -s)" = Darwin ]; then
  echo "shav-mac M1/M2: ПРОВЕРКИ ПРОЙДЕНЫ на macOS $(sw_vers -productVersion) ($(uname -m))"
else
  echo "shav-mac M1/M2: ЛОКАЛЬНЫЕ ПРОВЕРКИ ПРОЙДЕНЫ (приёмка на macOS Monterey не выполнялась)"
fi
