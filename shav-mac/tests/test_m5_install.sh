#!/bin/sh
# shav-mac/tests/test_m5_install.sh — M5: установка одной командой (--all) на macOS.
#
# Изолированный HOME: install --all (CLI + SHAV.app + LaunchAgent), проверка
# бандла/подписи/архитектуры, агента launchd, идемпотентности повторного
# запуска и удаления с сохранением данных. Метка агента — dev.shav.shavd.m5test.
set -u

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
MAC=$(CDPATH= cd -- "$HERE/.." && pwd)

if [ "$(uname -s 2>/dev/null || echo unknown)" != Darwin ]; then
  echo "shav-mac M5: только macOS — пропуск"
  exit 0
fi

ok=0; fail=0
check() {
  if [ "$2" = "$3" ]; then ok=$((ok + 1)); echo "  ok: $1"
  else fail=$((fail + 1)); echo "  FAIL: $1 (ожидалось rc=$2, получено $3)"; fi
}

T=$(mktemp -d "${TMPDIR:-/tmp}/shav-m5-test.XXXXXX")
H="$T/home"; mkdir -p "$H"
LABEL="dev.shav.shavd.m5test"
export HOME="$H" SHAV_MAC_LABEL="$LABEL"
unset SHAV_MAC_DATA SHAV_STATE SHAV_CONF SHAV_DB SHAV_HOME 2>/dev/null || :

APP="$H/Applications/SHAV.app"
BIN="$H/.local/bin/shav"
DATA="$H/Library/Application Support/shav"
MARKER="$DATA/state/marker-m5.txt"

echo "— установка одной командой"
"$MAC/install.sh" --all >"$T/install.log" 2>&1; check "install --all" 0 $?
[ -x "$APP/Contents/MacOS/SHAV" ]; check "SHAV.app собран и поставлен" 0 $?
codesign -dv "$APP" 2>&1 | grep -q "Signature=adhoc"; check "ad-hoc подпись" 0 $?
lipo -archs "$APP/Contents/MacOS/SHAV" 2>/dev/null | grep -q "x86_64"; check "архитектура x86_64 в бандле" 0 $?
[ -x "$BIN" ] && "$BIN" version >/dev/null 2>&1; check "CLI работает" 0 $?
launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; check "агент launchd загружен" 0 $?
"$H/.local/bin/shav" daemon status >/dev/null 2>&1; check "демон отвечает по сокету" 0 $?

echo "— повторная установка"
mkdir -p "$DATA/state"; echo "keep" > "$MARKER"
"$MAC/install.sh" --all >"$T/install2.log" 2>&1; check "повторный install --all" 0 $?
[ "$(launchctl list 2>/dev/null | grep -c "$LABEL")" = 1 ]; check "задание launchd не дублируется" 0 $?
[ -f "$MARKER" ]; check "пользовательские данные не перезаписаны" 0 $?
"$H/.local/bin/shav" daemon status >/dev/null 2>&1; check "демон отвечает после повтора" 0 $?

echo "— удаление"
"$MAC/install.sh" --uninstall >"$T/uninstall.log" 2>&1; check "install --uninstall" 0 $?
[ ! -d "$APP" ]; check "SHAV.app удалён" 0 $?
[ ! -f "$H/Library/LaunchAgents/$LABEL.plist" ]; check "plist агента удалён" 0 $?
launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; print_rc=$?
[ "$print_rc" -ne 0 ]; check "задание launchd выгружено (launchctl print rc=$print_rc)" 0 $?
[ ! -x "$BIN" ]; check "CLI удалён" 0 $?
[ -f "$MARKER" ]; check "данные сохранены после удаления" 0 $?

launchctl bootout "gui/$(id -u)/$LABEL" >/dev/null 2>&1 || :
echo "итог M5: ok=$ok fail=$fail"
rm -rf "$T"
[ "$fail" = 0 ]
