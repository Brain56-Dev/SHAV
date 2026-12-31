#!/bin/sh
# shav-mac/launchd/shavd-fg.sh — запуск демона shavd в переднем плане (для launchd).
#
# launchd требует, чтобы процесс не демонизировался сам. Этот скрипт повторяет
# правила путей обвязки shav-mac/shav (SHAV_HOME, канонический каталог данных
# ~/Library/Application Support/shav, короткий сокет при длинном пути) и
# заменяет себя процессом python3 daemon/shavd.py.
#
# Без SHAVD_IDLE демон не завершается по простою (launchd сам перезапустит его
# при падении): --idle 31536000. SHAVD_IDLE=0 — то же; иное число — как есть.
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

# APP — общий каталог SHAV (там, где shav, daemon/shavd.py, lib/).
APP=""
for cand in "${SHAV_HOME:-}" "$HERE/.." "$HERE/../.."; do
  [ -n "$cand" ] || continue
  if [ -f "$cand/shav" ] && [ -f "$cand/daemon/shavd.py" ]; then
    APP=$(cd -- "$cand" && pwd)
    break
  fi
done
if [ -z "$APP" ]; then
  echo "shavd-fg: не найден каталог SHAV (shav + daemon/shavd.py) рядом с $HERE" >&2
  exit 2
fi
SHAV_HOME=$APP; export SHAV_HOME

DATA=${SHAV_MAC_DATA:-"$HOME/Library/Application Support/shav"}
SHAV_CONF=${SHAV_CONF:-"$DATA/shav.conf"}
# SHAV_DB — каталог базы (shavd.py добавляет /signatures.db), как в обвязке shav-mac/shav
SHAV_DB=${SHAV_DB:-"$DATA/db"}
SHAV_STATE=${SHAV_STATE:-"$DATA/state"}
SHAV_PLUGINS=${SHAV_PLUGINS:-"$DATA/plugins"}
export SHAV_CONF SHAV_DB SHAV_STATE SHAV_PLUGINS

# Сокет — как в shav-mac/shav: при длине пути > 100 байт уходим в TMPDIR.
if [ -z "${SHAVD_SOCKET:-}" ] && [ -z "${XDG_RUNTIME_DIR:-}" ]; then
  _sockdir="$SHAV_STATE/run"
  _sockpath="$_sockdir/shavd.sock"
  if [ "${#_sockpath}" -gt 100 ]; then
    _sockdir="${TMPDIR:-/tmp}/shav-$(id -u)"
    mkdir -p -- "$_sockdir" 2>/dev/null || :
    chmod 700 -- "$_sockdir" 2>/dev/null || :
    SHAVD_SOCKET="$_sockdir/shavd.sock"
    export SHAVD_SOCKET
  fi
  XDG_RUNTIME_DIR="$_sockdir"
  export XDG_RUNTIME_DIR
fi
mkdir -p -- "$SHAV_STATE/quarantine" "$SHAV_STATE/logs" "$SHAV_STATE/run" \
  "${XDG_RUNTIME_DIR:-$SHAV_STATE/run}" 2>/dev/null || :

# Имя сокета — как в shavd_socket() общего shav.
if [ -n "${SHAVD_SOCKET:-}" ]; then
  _sk=$SHAVD_SOCKET
else
  _rd=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
  if [ ! -d "$_rd" ] || [ ! -w "$_rd" ]; then _rd="$SHAV_STATE/run"; fi
  _sk="$_rd/shav.sock"
fi

# Совместимость утилит (sha256sum, timeout) — как в обвязке.
for c in "$APP/compat" "$HERE/../compat"; do
  if [ -d "$c" ]; then
    _need=0
    command -v sha256sum >/dev/null 2>&1 || _need=1
    command -v timeout >/dev/null 2>&1 || _need=1
    if [ "$_need" = 1 ]; then PATH="$c:$PATH"; export PATH; fi
    break
  fi
done

IDLE=${SHAVD_IDLE:-0}
case $IDLE in ''|0|*[!0-9]*) IDLE=31536000 ;; esac

mkdir -p -- "$SHAV_STATE/logs" 2>/dev/null || :
exec "${PYTHON:-python3}" "$APP/daemon/shavd.py" \
  --db "$SHAV_STATE/history.db" --socket "$_sk" --idle "$IDLE"
