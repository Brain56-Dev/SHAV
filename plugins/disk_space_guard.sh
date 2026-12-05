#!/bin/sh
# shav-plugin: name=disk_space_guard
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Контроль свободного места
# shav-plugin: tags=policy,disk
#
# Перед сканом проверяет свободное место на разделе пути и пишет
# предупреждение в журнал плагинов, если его меньше порога (200 МБ):
# карантин и отчёты могут не поместиться.
# Настройка: SHAV_PLUGIN_DISK_MIN_MB=<МБ>, SHAV_PLUGIN_DISK=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_disk_on_start() {
  [ "${SHAV_PLUGIN_DISK:-1}" != 0 ] || return 0
  _min=${SHAV_PLUGIN_DISK_MIN_MB:-200}
  case $_min in ''|*[!0-9]*) _min=200 ;; esac
  _free=$(df -Pm -- "$1" 2>/dev/null | awk 'NR == 2 {print $4+0}')
  [ -n "$_free" ] || return 0
  [ "$_free" -ge "$_min" ] 2>/dev/null && return 0
  shav_log disk_guard "мало места: $1 — ${_free} МБ < ${_min} МБ"
  [ -t 2 ] && printf '[shav] мало места на %s: %s МБ\n' "$1" "$_free" >&2 || :
}
shav_on scan_start shav_plugin_disk_on_start
