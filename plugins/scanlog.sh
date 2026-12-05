#!/bin/sh
# shav-plugin: name=scanlog
# shav-plugin: version=1.1
# shav-plugin: api=2
# shav-plugin: description=История сканирований
# shav-plugin: tags=log,history
#
# Пишет итог каждого запуска в $SHAV_STATE/scan_history.log:
# время, сколько проверено, сколько найдено.
# Настройка: SHAV_PLUGIN_SCANLOG=0 выключает, SHAV_PLUGIN_SCANLOG_PATH — путь.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_scanlog_post() {
  [ "${SHAV_PLUGIN_SCANLOG:-1}" != 0 ] || return 0
  _p=${SHAV_PLUGIN_SCANLOG_PATH:-$SHAV_STATE/scan_history.log}
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  printf '%s scanned=%s threats=%s\n' \
    "$(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null || echo '-')" "${1:-0}" "${2:-0}" \
    >> "$_p" 2>/dev/null || :
}
shav_on post_scan shav_plugin_scanlog_post
