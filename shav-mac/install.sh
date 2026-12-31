#!/bin/sh
# shav-mac/install.sh — установка SHAV на macOS (M1–M5): CLI, приложение, launchd.
#
#   shav-mac/install.sh [--prefix DIR] [--no-build]
#   shav-mac/install.sh --all [--prefix DIR] [--app-dest DIR]
#   shav-mac/install.sh --uninstall [--purge-data] [--prefix DIR]
#
# По умолчанию ставит обвязку в ~/.local/bin/shav и общий каталог приложения
# в ~/.local/lib/shav. Пользовательские данные — в
# ~/Library/Application Support/shav. Данные Linux и файлы вне shav-mac/ не
# изменяются. Нужен python3 в PATH; для сборки ядер — Clang (Xcode CLT) и,
# для Rust-ядра, rustc.
# --app: собрать SHAV.app (xcodebuild, Release) в --app-dest (по умолчанию
# ~/Applications), ad-hoc подпись; --launchd: LaunchAgent dev.shav.shavd
# (shavctl install); --all = CLI + приложение + launchd. Повторный запуск
# не дублирует службу и не перезаписывает данные.
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)

PREFIX=""
APP_DEST="$HOME/Applications"
NOBUILD=0; UNINSTALL=0; PURGE=0; BUILD_APP=0; LAUNCHD=0
while [ $# -gt 0 ]; do
  case $1 in
    --prefix) [ $# -ge 2 ] || { echo "установка: --prefix требует путь" >&2; exit 2; }; PREFIX=$2; shift 2 ;;
    --prefix=*) PREFIX=${1#*=}; shift ;;
    --app-dest) [ $# -ge 2 ] || { echo "установка: --app-dest требует путь" >&2; exit 2; }; APP_DEST=$2; shift 2 ;;
    --app-dest=*) APP_DEST=${1#*=}; shift ;;
    --no-build) NOBUILD=1; shift ;;
    --app) BUILD_APP=1; shift ;;
    --launchd) LAUNCHD=1; shift ;;
    --all) BUILD_APP=1; LAUNCHD=1; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    --purge-data) PURGE=1; shift ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "установка: неизвестный ключ: $1" >&2; exit 2 ;;
  esac
done

[ -n "$PREFIX" ] || PREFIX="$HOME/.local"
BIN="$PREFIX/bin"
APP="$PREFIX/lib/shav"
DATA=${SHAV_MAC_DATA:-"$HOME/Library/Application Support/shav"}

if [ "$UNINSTALL" = 1 ]; then
  if [ -x "$BIN/shavctl" ]; then
    "$BIN/shavctl" --label "${SHAV_MAC_LABEL:-dev.shav.shavd}" uninstall >/dev/null 2>&1 || :
  fi
  if [ -f "$APP/.files" ]; then
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      case $f in
        "$APP"|"$APP/"*) rm -rf -- "$f" ;;
        *.app) rm -rf -- "$f" 2>/dev/null || : ;;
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

if [ -d "$HERE/launchd" ]; then
  mkdir -p "$APP/launchd"
  cp -R "$HERE/launchd/." "$APP/launchd/"
  chmod 0755 "$APP/launchd/shavctl.sh" "$APP/launchd/shavd-fg.sh"
  install -m 0755 "$HERE/launchd/shavctl.sh" "$BIN/shavctl"
fi

APP_INSTALLED=""
if [ "$BUILD_APP" = 1 ]; then
  if ! command -v xcodebuild >/dev/null 2>&1; then
    echo "shav-mac: --app требует Xcode (xcodebuild не найден в PATH)" >&2
    exit 1
  fi
  PROJ="$HERE/app/SHAV.xcodeproj"
  if [ ! -d "$PROJ" ]; then
    echo "shav-mac: нет $PROJ" >&2
    exit 1
  fi
  ARCH=$(uname -m)
  case $ARCH in arm64|x86_64) ;; *) echo "shav-mac: неизвестная архитектура $ARCH" >&2; exit 1 ;; esac
  DD="$HERE/app/.build/installer-dd"
  BUILD_LOG="$DD/xcodebuild.log"
  mkdir -p "$DD"
  echo "→ сборка SHAV.app (xcodebuild, Release, $ARCH)…"
  if ! xcodebuild -project "$PROJ" -scheme SHAV -configuration Release \
       -destination "platform=macOS,arch=$ARCH" -derivedDataPath "$DD" build \
       >"$BUILD_LOG" 2>&1; then
    echo "shav-mac: сборка приложения не удалась (подробности: $BUILD_LOG)" >&2
    grep -E "error:" "$BUILD_LOG" | sort -u | head -10 >&2 || tail -10 "$BUILD_LOG" >&2
    exit 1
  fi
  BUILT="$DD/Build/Products/Release/SHAV.app"
  if [ ! -d "$BUILT" ]; then
    echo "shav-mac: xcodebuild не дал $BUILT" >&2
    exit 1
  fi
  mkdir -p "$APP_DEST"
  rm -rf -- "$APP_DEST/SHAV.app"
  cp -R "$BUILT" "$APP_DEST/SHAV.app"
  # локальная ad-hoc подпись (не публичный пакет и не нотаризация)
  if codesign --force --deep --sign - "$APP_DEST/SHAV.app" 2>/dev/null; then
    echo "→ приложение: $APP_DEST/SHAV.app (ad-hoc подпись, $(lipo -archs "$APP_DEST/SHAV.app/Contents/MacOS/SHAV" 2>/dev/null || echo "$ARCH"))"
  else
    echo "→ приложение: $APP_DEST/SHAV.app (ad-hoc подпись не выполнена; копия собрана xcodebuild)" >&2
  fi
  APP_INSTALLED="$APP_DEST/SHAV.app"
fi

{
  printf '%s\n' "$BIN/shav" "$BIN/shavctl" "$APP"
  if [ -n "$APP_INSTALLED" ]; then printf '%s\n' "$APP_INSTALLED"; fi
} > "$APP/.files"

echo "→ установлено: $BIN/shav"
if [ -x "$BIN/shavctl" ]; then
  if [ "$LAUNCHD" = 1 ]; then
    echo "→ launchd-агент ${SHAV_MAC_LABEL:-dev.shav.shavd}…"
    "$BIN/shavctl" --label "${SHAV_MAC_LABEL:-dev.shav.shavd}" install
  else
    echo "  launchd-агент: $BIN/shavctl install (или install.sh --all)"
  fi
fi
echo "  общий каталог: $APP"
echo "  данные: $DATA"
echo "Проверка: $BIN/shav version && $BIN/shav selftest"
echo "Данные прежних путей (~/.config/shav, ~/.local/share/shav) копируются при первом запуске без перезаписи."
