#!/bin/sh
# tools/pkgcheck.sh — проверка УСТАНОВЛЕННОГО пакета shav (Arch/Debian/Ubuntu).
# Не зависит от каталога репозитория: работает с тем, что стоит в системе.
#   sh tools/pkgcheck.sh
# Переменные: SHAV_NO_GUI=1 — не запускать GTK4-смоук.
set -eu
command -v shav >/dev/null 2>&1 || { echo "pkgcheck: shav не установлен" >&2; exit 1; }
T=$(mktemp -d)
trap 'rm -rf -- "$T"' EXIT INT TERM
export SHAV_CONF=$T/conf/shav.conf SHAV_DB=$T/db SHAV_STATE=$T/state
export TERM=${TERM:-xterm}
mkdir -p "$SHAV_DB" "$SHAV_STATE"

fail() { echo "FAIL: $*" >&2; exit 1; }

echo "— версия";    shav version | head -1 | grep -q '^shav ' || fail "shav version"
echo "— самотест";  shav selftest >/dev/null || fail "shav selftest"
echo "— демон"
shav daemon start >/dev/null || fail "daemon start"
shav daemon rpc '{"cmd":"ping"}' | grep -q '"ok": true' || fail "daemon ping"
shav daemon rpc '{"cmd":"stats"}' | grep -q '"stats"' || fail "daemon stats"
shav daemon stop >/dev/null 2>&1 || :
echo "— скан EICAR"
printf 'X5O!P%%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*\n' > "$T/eicar.txt"
SH=$(mktemp); rc=0; shav scan "$T/eicar.txt" --json > "$SH" || rc=$?
[ "$rc" = 1 ] || fail "скан EICAR: код $rc"
grep -q '"threats": *[1-9]' "$SH" || fail "EICAR не найден"
rm -f "$SH"
echo "— TUI (headless)"
if command -v script >/dev/null 2>&1; then
  script -qec "shav tui --smoke --theme midnight" /dev/null | grep -q 'SMOKE OK' \
    || fail "tui --smoke"
else
  shav tui --smoke | grep -q 'SMOKE OK' || fail "tui --smoke"
fi
echo "— GUI (GTK4, Xvfb)"
if [ "${SHAV_NO_GUI:-0}" = 1 ]; then
  echo "  пропущено (SHAV_NO_GUI=1)"
elif command -v xvfb-run >/dev/null 2>&1 && \
     python3 -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1")' 2>/dev/null; then
  # контейнерам нужен XDG_RUNTIME_DIR и, по возможности, сессионный D-Bus
  _rt=$(mktemp -d); chmod 700 "$_rt"
  XDG_RUNTIME_DIR=$_rt; export XDG_RUNTIME_DIR
  _run="xvfb-run -a"
  command -v dbus-run-session >/dev/null 2>&1 && _run="xvfb-run -a dbus-run-session --"
  if ! _out=$($_run shav gui --smoke 2>&1); then
    printf '%s\n' "$_out" | tail -n 15 >&2
    rm -rf -- "$_rt"
    fail "gui --smoke"
  fi
  rm -rf -- "$_rt"
else
  echo "  пропущено (нет xvfb-run или python3-gi/GTK4)"
fi
echo "pkgcheck: ок"
