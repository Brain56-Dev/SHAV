#!/bin/sh
# shav-mac/install.sh — установка SHAV на macOS из каталога shav-mac/ (M1/M2).
#
#   shav-mac/install.sh [--prefix DIR] [--no-build]
#   shav-mac/install.sh --uninstall [--purge-data] [--prefix DIR]
#
# По умолчанию ставит обвязку в ~/.local/bin/shav и общий каталог приложения
# в ~/.local/lib/shav. Пользовательские данные — в
# ~/Library/Application Support/shav. Данные Linux и файлы вне shav-mac/ не
# изменяются. Нужен python3 в PATH; для сборки ядер — Clang (Xcode CLT) и,
# для Rust-ядра, rustc.
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)

PREFIX=""
NOBUILD=0; UNINSTALL=0; PURGE=0
while [ $# -gt 0 ]; do
  case $1 in
    --prefix) [ $# -ge 2 ] || { echo "установка: --prefix требует путь" >&2; exit 2; }; PREFIX=$2; shift 2 ;;
    --prefix=*) PREFIX=${1#*=}; shift ;;
    --no-build) NOBUILD=1; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    --purge-data) PURGE=1; shift ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) echo "установка: неизвестный ключ: $1" >&2; exit 2 ;;
  esac
done

[ -n "$PREFIX" ] || PREFIX="$HOME/.local"
BIN="$PREFIX/bin"
APP="$PREFIX/lib/shav"
DATA=${SHAV_MAC_DATA:-"$HOME/Library/Application Support/shav"}

if [ "$UNINSTALL" = 1 ]; then
  if [ -f "$APP/.files" ]; then
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      case $f in
        "$APP"|"$APP/"*) rm -rf -- "$f" ;;
        *) rm -f -- "$f" 2>/dev/null || : ;;
      esac
    done < "$APP/.files"
  else
    rm -f -- "$BIN/shav" "$APP/shav" 2>/dev/null || :
    rm -rf -- "$APP" 2>/dev/null || :
  fi
  if [ "$PURGE" = 1 ]; then
    rm -rf -- "$DATA"
    echo "shav-mac: программа удалена, данные удалены: $DATA"
  else
    echo "shav-mac: программа удалена; данные сохранены в $DATA"
  fi
  exit 0
fi

if [ ! -f "$ROOT/shav" ] || [ ! -d "$ROOT/lib" ]; then
  echo "shav-mac: не найден общий каталог SHAV рядом с shav-mac/ ($ROOT)" >&2
  exit 2
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "shav-mac: нужен python3 (Python 3.8+) в PATH" >&2
  exit 1
fi

echo "→ установка shav-mac в $PREFIX (данные: $DATA)"
mkdir -p -- "$BIN" "$APP/bin"
rm -rf -- "$APP/lib" "$APP/plugins" "$APP/conf" "$APP/compat" "$APP/daemon" 2>/dev/null || :

if [ "$NOBUILD" = 1 ]; then
  for f in "$ROOT/bin/shav-db" "$ROOT/bin/shav-scan" "$ROOT/bin/shav-core-py"; do
    if [ ! -e "$f" ]; then
      echo "shav-mac: --no-build, но нет $f — соберите shav-mac/build.sh или уберите --no-build" >&2
      exit 1
    fi
  done
  install -m 0755 "$ROOT/bin/shav-db" "$ROOT/bin/shav-scan" "$ROOT/bin/shav-core-py" "$APP/bin/"
  if [ -f "$ROOT/bin/pyengine.py" ]; then
    install -m 0644 "$ROOT/bin/pyengine.py" "$APP/bin/pyengine.py"
  else
    install -m 0644 "$ROOT/core-py/pyengine.py" "$APP/bin/pyengine.py"
  fi
else
  sh "$HERE/build.sh" --dest "$APP/bin"
fi

install -m 0755 "$ROOT/shav" "$APP/shav"
cp -R "$ROOT/lib" "$APP/"
cp -R "$ROOT/plugins" "$APP/"
mkdir -p "$APP/conf" "$APP/db"
cp -R "$ROOT/conf/." "$APP/conf/"
install -m 0644 "$ROOT/db/signatures.db" "$APP/db/signatures.db"
if [ -f "$ROOT/daemon/shavd.py" ]; then
  mkdir -p "$APP/daemon"
  install -m 0755 "$ROOT/daemon/shavd.py" "$APP/daemon/shavd.py"
fi
install -m 0755 "$HERE/shav" "$BIN/shav"
mkdir -p "$APP/compat"
cp -R "$HERE/compat/." "$APP/compat/"
chmod 0755 "$APP/compat/sha256sum" "$APP/compat/timeout"

{
  printf '%s\n' "$BIN/shav" "$APP"
} > "$APP/.files"

echo "→ установлено: $BIN/shav"
echo "  общий каталог: $APP"
echo "  данные: $DATA"
echo "Проверка: $BIN/shav version && $BIN/shav selftest"
echo "Данные прежних путей (~/.config/shav, ~/.local/share/shav) копируются при первом запуске без перезаписи."
