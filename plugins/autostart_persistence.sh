#!/bin/sh
# shav-plugin: name=autostart_persistence
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Исполняемый файл автозапуска
# shav-plugin: tags=policy,persistence
#
# Находит исполняемые файлы в местах автозапуска: /etc/cron.*,
# /etc/xdg/autostart, ~/.config/autostart, ~/.config/systemd/user,
# /etc/systemd/system, /etc/init.d — частая точка закрепления.
# Событие scan_file (--progress). Настройка: SHAV_PLUGIN_AUTOSTART=0.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_autostart_check() {
  [ "${SHAV_PLUGIN_AUTOSTART:-1}" != 0 ] || return 0
  _f=${1:-}
  [ -f "$_f" ] || return 0
  case $_f in
    /etc/cron.d/*|/etc/cron.hourly/*|/etc/cron.daily/*|/etc/cron.weekly/*|\
    /etc/cron.monthly/*|/etc/xdg/autostart/*|"$HOME"/.config/autostart/*|\
    "$HOME"/.config/systemd/user/*|/etc/systemd/system/*|/etc/init.d/*)
      [ -x "$_f" ] || return 0
      shav_detect "$_f" "Policy.Autostart-Executable" "low" "plugin" \
        "исполняемый файл в каталоге автозапуска" ;;
  esac
}
shav_on scan_file shav_plugin_autostart_check
