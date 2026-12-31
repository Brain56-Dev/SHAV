#!/bin/sh
# shav-mac/tests/test_m3_launchd.sh — M3: launchd-агент демона shavd на macOS.
#
# Цикл install → status/ping → stop → start → restart → uninstall в изолированном
# HOME/данных/LaunchAgents (метка dev.shav.shavd.test), плюс длинный путь
# данных (сокет уходит в TMPDIR) и проверка отсутствия утечек процесса.
# Только macOS; на других ОС — пропуск (код 0).
set -u

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
MAC=$(CDPATH= cd -- "$HERE/.." && pwd)

if [ "$(uname -s 2>/dev/null || echo unknown)" != Darwin ]; then
  echo "shav-mac M3: launchd-проверка только на macOS — пропуск"
  exit 0
fi

ok=0; fail=0; LABEL="dev.shav.shavd.test"
check() {
  if [ "$2" = "$3" ]; then ok=$((ok + 1)); echo "  ok: $1"
  else fail=$((fail + 1)); echo "  FAIL: $1 (ожидалось rc=$2, получено $3)"; fi
}
pid_of() { launchctl print "gui/$(id -u)/$LABEL" 2>/dev/null | awk '/^[[:space:]]+pid = /{print $3; exit}'; }

T=$(mktemp -d "${TMPDIR:-/tmp}/shav-m3-test.XXXXXX")
HOME_T="$T/home with space"; mkdir -p "$HOME_T"
DATA="$T/data dir"; mkdir -p "$DATA"
PREFIX="$T/pre fix"; LA="$T/LaunchAgents"
export HOME="$HOME_T" SHAV_MAC_DATA="$DATA"

if ! "$MAC/install.sh" --prefix "$PREFIX" >"$T/install.log" 2>&1; then
  echo "FAIL: install.sh — см. $T/install.log"; tail -5 "$T/install.log"; exit 1
fi
SH="$PREFIX/bin/shav"; CTL="$PREFIX/bin/shavctl"
ctl() { "$CTL" --label "$LABEL" --launch-agents "$LA" --data "$DATA" "$@"; }

echo "— launchd-агент $LABEL"
ctl install >"$T/ctl.log" 2>&1; check "install: агент загружен и демон ответил" 0 $?
[ -f "$LA/$LABEL.plist" ]; check "plist создан в --launch-agents" 0 $?
ctl status >/dev/null 2>&1; check "status: задание загружено" 0 $?
"$SH" daemon status >/dev/null 2>&1; check "shav daemon status видит демон агента" 0 $?
"$SH" daemon rpc '{"cmd":"stats"}' 2>/dev/null | grep -q '"ok": true'
check "shav daemon rpc stats отвечает ok" 0 $?
PID1=$(pid_of)
ctl stop >/dev/null 2>&1; check "stop" 0 $?
ctl status >/dev/null 2>&1; check "status после stop: не загружен" 1 $?
ctl start >/dev/null 2>&1; check "start" 0 $?
ctl restart >/dev/null 2>&1; check "restart" 0 $?
PID2=$(pid_of)
[ -n "$PID2" ] && [ "$PID1" != "$PID2" ]; check "restart сменил pid демона" 0 $?
ctl uninstall >/dev/null 2>&1; check "uninstall" 0 $?
[ ! -f "$LA/$LABEL.plist" ]; check "plist удалён" 0 $?
ctl status >/dev/null 2>&1; check "status после uninstall: rc=1" 1 $?
pgrep -f "shavd.py.*$DATA" >/dev/null 2>&1; check "процесс shavd остановлен" 1 $?

echo "— длинный путь данных (сокет в TMPDIR)"
LONG="$T/very long data directory name for shav state check of socket path length"
mkdir -p "$LONG"
export SHAV_MAC_DATA="$LONG"
"$CTL" --label "$LABEL" --launch-agents "$LA" --data "$LONG" install >"$T/ctl2.log" 2>&1
check "install с длинным путём" 0 $?
[ -S "${TMPDIR:-/tmp}/shav-$(id -u)/shavd.sock" ]; check "сокет в TMPDIR/shav-<uid>/shavd.sock" 0 $?
"$SH" daemon status >/dev/null 2>&1; check "обвязка видит сокет TMPDIR" 0 $?
"$CTL" --label "$LABEL" --launch-agents "$LA" --data "$LONG" uninstall >/dev/null 2>&1
check "uninstall с длинным путём" 0 $?

echo "итог M3: ok=$ok fail=$fail"
rm -rf "$T"
[ "$fail" = 0 ]
