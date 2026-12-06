#!/usr/bin/env bash
# install.sh 4.6.0 — интеграция shav в систему (Arch и любой Linux с systemd-user).
# По умолчанию — пользовательская установка в ~/.local, root не нужен.
#
#   ./install.sh                 пользовательская (~/.local)
#   ./install.sh --system        общесистемная (/usr/local, нужен root)
#   ./install.sh --prefix DIR    свой префикс
#   ./install.sh --with-timer    включить еженедельный таймер сканов
#   ./install.sh --no-build      не собирать ядра (уже собраны)
#   ./install.sh --uninstall     удалить программу (данные остаются)
#   ./install.sh --uninstall --purge-data   удалить и данные
set -euo pipefail
cd "$(dirname "$0")"

MODE=user; PREFIX=""; WITH_TIMER=0; UNINSTALL=0; PURGE_DATA=0; NOBUILD=0; DCORE=""
while [ $# -gt 0 ]; do
  case $1 in
    --user) MODE=user ;;
    --system) MODE=system ;;
    --prefix) [ $# -ge 2 ] || { echo "--prefix требует путь" >&2; exit 2; }; PREFIX=$2; shift ;;
    --with-timer) WITH_TIMER=1 ;;
    --no-build) NOBUILD=1 ;;
    --default-core) [ $# -ge 2 ] || { echo "--default-core требует py|rs|custom:/путь" >&2; exit 2; }; DCORE=$2; shift ;;
    --uninstall) UNINSTALL=1 ;;
    --purge-data) PURGE_DATA=1 ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "неизвестный ключ: $1" >&2; exit 2 ;;
  esac
  shift
done

if [ "$MODE" = system ]; then
  PREFIX=${PREFIX:-/usr/local}
  [ "$(id -u)" = 0 ] || { echo "--system требует root: sudo ./install.sh --system" >&2; exit 1; }
else
  PREFIX=${PREFIX:-$HOME/.local}
fi
BIN=$PREFIX/bin
APP=$PREFIX/lib/shav
SDIR=$HOME/.config/systemd/user
[ "$(id -u)" = 0 ] && [ "$MODE" = system ] && SDIR=/etc/systemd/user

if [ "$UNINSTALL" = 1 ]; then
  if command -v systemctl >/dev/null 2>&1; then
    systemctl --user disable --now shav-scan.timer shav-dbupdate.timer 2>/dev/null || true
    rm -f "$SDIR/shav-scan.service" "$SDIR/shav-scan.timer" "$SDIR/shav-dbupdate.service" "$SDIR/shav-dbupdate.timer"
    systemctl --user daemon-reload 2>/dev/null || true
  fi
  rm -f "$BIN/shav" "$BIN/shav-tui" "$BIN/shav-gui"
  rm -rf "$APP"
  # ярлык и иконка GUI
  _xd=${XDG_DATA_HOME:-$HOME/.local/share}
  if [ "$MODE" = system ]; then _dd=$PREFIX/share/applications; _id=$PREFIX/share/icons/hicolor/scalable/apps
  else _dd=$_xd/applications; _id=$_xd/icons/hicolor/scalable/apps; fi
  rm -f "$_dd/shav.desktop" "$_id/shav.svg"
  _dk=$(xdg-user-dir DESKTOP 2>/dev/null || true)
  [ -n "$_dk" ] || _dk=$HOME/Desktop
  rm -f "$_dk/shav.desktop" 2>/dev/null || true
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$_dd" 2>/dev/null || true
  echo "shav удалён из $PREFIX (конфиг, база и карантин не тронуты)"
  if [ "$PURGE_DATA" = 1 ]; then
    rm -rf "$HOME/.config/shav" "$HOME/.local/share/shav" "$HOME/.local/state/shav"
    echo "пользовательские данные тоже удалены"
  fi
  exit 0
fi

[ "$NOBUILD" = 1 ] || bash build.sh
[ -x bin/shav-db ] || { echo "ядро базы не собрано (bin/shav-db) — запусти bash build.sh" >&2; exit 1; }
[ -x bin/shav-scan ] || [ -x bin/shav-core-py ] || { echo "скан недоступен: нет ни bin/shav-scan, ни bin/shav-core-py — запусти bash build.sh" >&2; exit 1; }
[ -x bin/shav-scan ] || echo "! bin/shav-scan не собран (нет rustc) — скан уйдёт на Python-ядро (медленнее)" >&2
command -v python3 >/dev/null 2>&1 || echo "! python3 не найден — сеть (db update, update-check), подписи, TUI и GUI недоступны" >&2
if command -v python3 >/dev/null 2>&1; then
  python3 -c 'import gi; gi.require_version("Gtk","3.0")' 2>/dev/null \
    || echo "! GTK3/PyGObject не найден — GUI не запустится (python3-gi, gir1.2-gtk-3.0)" >&2
fi

find . -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || :
echo "→ файлы: $APP"
install -d "$APP/bin" "$APP/tui" "$APP/gui" "$BIN"
install -m755 bin/shav-db bin/shav-scan bin/shav-core-py "$APP/bin/" 2>/dev/null || :
cp -R lib conf db plugins "$APP/"
install -m755 tui/shav_tui.py "$APP/tui/shav_tui.py"
install -m755 gui/shav_gui.py "$APP/gui/shav_gui.py"
# Конструктор ядер (shav forge) и исходники для него
mkdir -p "$APP/tools" "$APP/forge/templates"
[ -f tools/coreforge.py ] && install -m755 tools/coreforge.py "$APP/tools/"
cp -R forge/templates/. "$APP/forge/templates/" 2>/dev/null || :
cp -R core-py "$APP/core-py" 2>/dev/null || :
cp -R core-rs "$APP/core-rs" 2>/dev/null || :
install -m755 shav "$BIN/shav"
{ echo '#!/bin/sh'; echo 'exec "$(dirname "$0")/shav" tui "$@"'; } > "$BIN/shav-tui"
chmod 755 "$BIN/shav-tui"
{ echo '#!/bin/sh'; echo 'exec "$(dirname "$0")/shav" gui "$@"'; } > "$BIN/shav-gui"
chmod 755 "$BIN/shav-gui"

# --- иконка и ярлык GUI: меню приложений (whisker/меню DE) и рабочий стол
XDG_DATA=${XDG_DATA_HOME:-$HOME/.local/share}
if [ "$MODE" = system ]; then
  DDIR=$PREFIX/share/applications; IDIR=$PREFIX/share/icons/hicolor/scalable/apps
else
  DDIR=$XDG_DATA/applications; IDIR=$XDG_DATA/icons/hicolor/scalable/apps
fi
install -d "$IDIR" "$DDIR"
if [ -f assets/shav-logo.svg ]; then
  install -m644 assets/shav-logo.svg "$IDIR/shav.svg"
  install -m644 assets/shav-logo.svg "$APP/shav.svg"
elif [ -f assets/shav.svg ]; then
  install -m644 assets/shav.svg "$IDIR/shav.svg"
  install -m644 assets/shav.svg "$APP/shav.svg"
fi
cat > "$DDIR/shav.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Version=1.0
Name=shav
GenericName=Антивирус
Comment=Сканирование файлов, база сигнатур и карантин
Exec=$BIN/shav gui
TryExec=$BIN/shav
Icon=shav
Terminal=false
Categories=Utility;Security;System;
Keywords=antivirus;scan;security;virus;shav;
StartupNotify=true
DESKTOP
chmod 644 "$DDIR/shav.desktop"
# рабочий стол: ярлык с правом запуска (XFCE требует и trusted-метаданные)
DESK=$(xdg-user-dir DESKTOP 2>/dev/null || true)
if [ -z "$DESK" ]; then
  DESK=$(sed -n 's/^XDG_DESKTOP_DIR="\(.*\)"/\1/p' "$HOME/.config/user-dirs.dirs" 2>/dev/null | head -1)
fi
DESK=${DESK:-$HOME/Desktop}
[ "$DESK" = "$HOME" ] && DESK=$HOME/Desktop
if [ -d "$DESK" ]; then
  cp "$DDIR/shav.desktop" "$DESK/shav.desktop" 2>/dev/null || :
  chmod 755 "$DESK/shav.desktop" 2>/dev/null || :
  command -v gio >/dev/null 2>&1 && gio set "$DESK/shav.desktop" metadata::trusted true 2>/dev/null || :
  echo "→ ярлык на рабочем столе: $DESK/shav.desktop"
fi
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DDIR" 2>/dev/null || :
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t "${IDIR%/scalable/apps}" 2>/dev/null || :
echo "→ значок в меню приложений: shav (запускает shav gui)"

# пользовательские каталоги и первый посев
mkdir -p "$HOME/.config/shav" "$HOME/.local/share/shav/db" \
         "$HOME/.local/state/shav/quarantine" "$HOME/.local/state/shav/logs"
[ -f "$HOME/.config/shav/shav.conf" ] || cp conf/shav.conf "$HOME/.config/shav/shav.conf"
[ -f "$HOME/.local/share/shav/db/signatures.db" ] || cp db/signatures.db "$HOME/.local/share/shav/db/signatures.db"
if [ -n "$DCORE" ]; then
  case $DCORE in py|rs|custom:*) ;; *) echo "неизвестное ядро: $DCORE" >&2; exit 2 ;; esac
  sed -i "s|^engine_default=.*|engine_default=$DCORE|" "$HOME/.config/shav/shav.conf"
  echo "→ ядро скана по умолчанию: $DCORE"
fi

# systemd-user: еженедельное сканирование
if command -v systemctl >/dev/null 2>&1; then
  mkdir -p "$SDIR"
  sed "s|__BIN__|$BIN/shav|" systemd/shav-scan.service.template > "$SDIR/shav-scan.service"
  cp systemd/shav-scan.timer "$SDIR/shav-scan.timer"
  sed "s|__BIN__|$BIN/shav|" systemd/shav-dbupdate.service.template > "$SDIR/shav-dbupdate.service"
  cp systemd/shav-dbupdate.timer "$SDIR/shav-dbupdate.timer"
  echo "→ авто-обновление базы: задай db_update_url в conf и systemctl --user enable --now shav-dbupdate.timer"
  systemctl --user daemon-reload 2>/dev/null || true
  if [ "$WITH_TIMER" = 1 ]; then
    systemctl --user enable --now shav-scan.timer 2>/dev/null \
      && echo "→ таймер shav-scan включён (пятница 03:00, догоняет пропущенные)" \
      || echo "! пользовательский systemd недоступен — позже: systemctl --user enable --now shav-scan.timer"
  else
    echo "→ таймер готов: systemctl --user enable --now shav-scan.timer"
  fi
fi

echo
echo "Готово. Проверка: shav doctor · shav selftest · shav-tui · shav-gui"
echo "Пути: конфиг ~/.config/shav · база ~/.local/share/shav/db · карантин ~/.local/state/shav"
