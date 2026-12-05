#!/bin/sh
# shav-plugin: name=setuid_unusual_path
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Setuid вне стандартных каталогов
# shav-plugin: tags=policy,permissions
#
# Файл с битом setuid вне /usr/bin, /usr/sbin, /bin, /sbin, /usr/libexec —
# либо локальная сборка, либо закладка. Отдаёт находку high.
# Событие scan_file (--progress). Настройка: SHAV_PLUGIN_SETUID=0.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_setuid_check() {
  [ "${SHAV_PLUGIN_SETUID:-1}" != 0 ] || return 0
  _f=${1:-}
  [ -f "$_f" ] || return 0
  [ -u "$_f" ] || return 0
  case $_f in
    /usr/bin/*|/usr/sbin/*|/bin/*|/sbin/*|/usr/libexec/*) return 0 ;;
  esac
  shav_detect "$_f" "Policy.Setuid-Unusual" "high" "plugin" \
    "setuid вне стандартных каталогов"
}
shav_on scan_file shav_plugin_setuid_check
