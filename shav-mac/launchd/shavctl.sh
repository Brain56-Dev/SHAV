#!/bin/sh
# shav-mac/launchd/shavctl.sh — launchd-агент демона shavd (этап M3, только macOS).
#
#   shavctl [--label LABEL] [--data DIR] [--launch-agents DIR] <команда>
#
# Команды:
#   install      записать plist в ~/Library/LaunchAgents и загрузить (bootstrap)
#   uninstall    выгрузить агент (bootout) и удалить plist; данные не трогаются
#   start        загрузить/запустить агент (bootstrap или kickstart)
#   stop         выгрузить агент; plist остаётся и загрузится при следующем входе
#   restart      stop + start
#   status       состояние задания launchd и ответ демона по сокету
#   logs [N]     последние N строк журнала shavd (50 по умолчанию)
#   print-plist  напечатать сгенерированный plist (без записи)
#
# Label по умолчанию dev.shav.shavd. Данные — как у обвязки shav-mac/shav:
# SHAV_MAC_DATA или ~/Library/Application Support/shav. Сокет — как shavd_socket().
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
LABEL=dev.shav.shavd
DATA=${SHAV_MAC_DATA:-"$HOME/Library/Application Support/shav"}
LA_DIR="$HOME/Library/LaunchAgents"
CMD=""; ARG=""

while [ $# -gt 0 ]; do
  case $1 in
    --label) [ $# -ge 2 ] || { echo "shavctl: --label требует значение" >&2; exit 2; }; LABEL=$2; shift 2 ;;
    --label=*) LABEL=${1#*=}; shift ;;
    --data) [ $# -ge 2 ] || { echo "shavctl: --data требует путь" >&2; exit 2; }; DATA=$2; shift 2 ;;
    --data=*) DATA=${1#*=}; shift ;;
    --launch-agents) [ $# -ge 2 ] || { echo "shavctl: --launch-agents требует путь" >&2; exit 2; }; LA_DIR=$2; shift 2 ;;
    --launch-agents=*) LA_DIR=${1#*=}; shift ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    -*) echo "shavctl: неизвестный ключ: $1" >&2; exit 2 ;;
    *) if [ -z "$CMD" ]; then CMD=$1; else ARG=$1; fi; shift ;;
  esac
done
[ -n "$CMD" ] || { sed -n '2,20p' "$0" >&2; exit 2; }

if [ "$(uname -s 2>/dev/null || echo unknown)" != Darwin ]; then
  echo "shavctl: launchd-агент доступен только на macOS" >&2
  exit 2
fi
UID_=$(id -u)
DOMAIN="gui/$UID_"
LOG="$DATA/state/logs/shavd.log"

APP=""
for cand in "${SHAV_HOME:-}" "$HERE/.." "$HERE/../lib/shav" "$HERE/../.."; do
  [ -n "$cand" ] || continue
  if [ -f "$cand/shav" ] && [ -f "$cand/daemon/shavd.py" ]; then
    APP=$(cd -- "$cand" && pwd); break
  fi
done
[ -n "$APP" ] || { echo "shavctl: не найден каталог SHAV (shav + daemon/shavd.py)" >&2; exit 2; }
RUNNER="$APP/launchd/shavd-fg.sh"
[ -f "$RUNNER" ] || { echo "shavctl: нет $RUNNER (переустановите shav-mac/install.sh)" >&2; exit 2; }
PLIST="$LA_DIR/$LABEL.plist"

sock_path() {
  if [ -n "${SHAVD_SOCKET:-}" ]; then printf '%s\n' "$SHAVD_SOCKET"; return 0; fi
  if [ -n "${XDG_RUNTIME_DIR:-}" ]; then printf '%s/shav.sock\n' "$XDG_RUNTIME_DIR"; return 0; fi
  _d="$DATA/state/run"
  _p="$_d/shavd.sock"
  if [ "${#_p}" -gt 100 ]; then
    printf '%s/shav-%s/shavd.sock\n' "${TMPDIR:-/tmp}" "$UID_"
  else
    printf '%s/shav.sock\n' "$_d"
  fi
}

ping() { # 0 — демон отвечает по сокету; печатает версию и pid
  _p=$(sock_path)
  [ -S "$_p" ] || { echo "сокет не найден: $_p"; return 1; }
  python3 - "$_p" <<'PYE'
import json, socket, sys
try:
    c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); c.settimeout(3)
    c.connect(sys.argv[1]); c.sendall(b'{"cmd":"ping"}\n')
    r = json.loads(c.recv(65536).decode('utf-8', 'replace').splitlines()[0]); c.close()
    if r.get('ok'):
        print("shavd %s · pid %s · сокет %s" % (r.get('version'), r.get('pid'), sys.argv[1]))
        sys.exit(0)
except Exception as e:
    print("демон не ответил: %s" % e)
sys.exit(1)
PYE
}

write_plist() { # <файл|-> : plist через plistlib (корректный XML)
  python3 - "$1" "$LABEL" "$RUNNER" "$DATA" "$LOG" <<'PYE'
import plistlib, sys
out, label, runner, data, log = sys.argv[1:6]
pl = {
    "Label": label,
    "ProgramArguments": ["/bin/sh", runner],
    "RunAtLoad": True,
    # перезапуск только при аварийном выходе; штатный выход (код 0) — стоп
    "KeepAlive": {"SuccessfulExit": False},
    "ThrottleInterval": 5,
    "Nice": 10,
    "EnvironmentVariables": {"SHAV_MAC_DATA": data},
    "StandardOutPath": log,
    "StandardErrorPath": log,
}
b = plistlib.dumps(pl)
if out == "-":
    sys.stdout.buffer.write(b)
else:
    open(out, "wb").write(b)
PYE
}

loaded() { launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; }

bootout_wait() { # выгрузить агент и дождаться, пока launchd его забудет
  if loaded; then launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || :; fi
  i=0
  while loaded && [ $i -lt 40 ]; do i=$((i + 1)); sleep 0.25; done
}

wait_down() { # дождаться исчезновения сокета после остановки демона
  _p=$(sock_path)
  i=0
  while [ -S "$_p" ] && [ $i -lt 40 ]; do i=$((i + 1)); sleep 0.25; done
}

bootstrap_retry() { # bootstrap с повторами: сразу после bootout launchd не готов
  i=0
  while [ $i -lt 20 ]; do
    launchctl bootstrap "$DOMAIN" "$PLIST" 2>/dev/null && return 0
    loaded && return 0
    i=$((i + 1)); sleep 0.5
  done
  return 1
}

wait_up() {
  i=0
  while [ $i -lt 40 ]; do
    if ping >/dev/null 2>&1; then return 0; fi
    i=$((i + 1)); sleep 0.5
  done
  return 1
}

case $CMD in
  print-plist)
    write_plist - ;;
  install)
    mkdir -p -- "$LA_DIR" "$DATA/state/logs" "$DATA/plugins"
    # ручной демон не должен делить сокет с launchd-агентом
    if ! loaded && [ -S "$(sock_path)" ]; then
      echo "shavctl: найден ручной shavd на $(sock_path) — останавливаю"
      python3 - "$(sock_path)" <<'PYE' || :
import socket, sys
try:
    c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); c.settimeout(2)
    c.connect(sys.argv[1]); c.sendall(b'{"cmd":"shutdown"}\n'); c.recv(1024); c.close()
except Exception:
    pass
PYE
      wait_down
    fi
    write_plist "$PLIST"
    bootout_wait
    wait_down
    bootstrap_retry || { echo "shavctl: launchctl bootstrap не прошёл" >&2; exit 1; }
    if wait_up; then
      ping
      echo "агент $LABEL установлен: $PLIST"
    else
      echo "shavctl: агент загружен, но демон не ответил за 20с — см. $LOG" >&2
      exit 1
    fi ;;
  uninstall)
    bootout_wait
    wait_down
    rm -f -- "$PLIST"
    echo "агент $LABEL выгружен и удалён (данные в $DATA сохранены)" ;;
  start)
    if loaded; then
      launchctl kickstart "$DOMAIN/$LABEL" 2>/dev/null || launchctl start "$LABEL"
    elif [ -f "$PLIST" ]; then
      bootstrap_retry || { echo "shavctl: не удалось загрузить агент $LABEL" >&2; exit 1; }
    else
      echo "shavctl: агент не установлен — сначала install" >&2; exit 1
    fi
    wait_up && ping ;;
  stop)
    if loaded; then
      bootout_wait
      wait_down
      echo "агент $LABEL выгружен; plist остался ($PLIST) — загрузится при следующем входе"
    else
      echo "агент $LABEL не загружен"
    fi ;;
  restart)
    bootout_wait
    wait_down
    [ -f "$PLIST" ] || { echo "shavctl: агент не установлен — сначала install" >&2; exit 1; }
    bootstrap_retry || { echo "shavctl: не удалось загрузить агент $LABEL" >&2; exit 1; }
    wait_up && ping ;;
  status)
    if loaded; then
      echo "задание $DOMAIN/$LABEL:"
      launchctl print "$DOMAIN/$LABEL" | grep -E '^[[:space:]]+(state|pid|last exit code|runs) = ' | sed 's/^[[:space:]]*/  /'
    else
      echo "задание $DOMAIN/$LABEL не загружено (plist: $([ -f "$PLIST" ] && echo есть || echo нет))"
    fi
    if ping; then exit 0; else exit 1; fi ;;
  logs)
    [ -f "$LOG" ] || { echo "нет журнала: $LOG"; exit 1; }
    tail -n "${ARG:-50}" "$LOG" ;;
  *)
    echo "shavctl: неизвестная команда: $CMD (install|uninstall|start|stop|restart|status|logs|print-plist)" >&2
    exit 2 ;;
esac
