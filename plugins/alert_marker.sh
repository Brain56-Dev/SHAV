#!/bin/sh
# shav-plugin: name=alert_marker
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Маркер тревоги для мониторинга
# shav-plugin: tags=notify,monitoring
#
# При находке high/critical перезаписывает $SHAV_STATE/ALERT
# (время, опасность, имя, путь) и дописывает строку в ALERT.history.
# Внешний мониторинг может просто проверять наличие файла.
# Настройка: SHAV_PLUGIN_MARKER=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_marker_on_detect() {
  [ "${SHAV_PLUGIN_MARKER:-1}" != 0 ] || return 0
  case ${3:-low} in high|critical) ;; *) return 0 ;; esac
  mkdir -p -- "$SHAV_STATE" 2>/dev/null || :
  _ts=$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')
  printf '%s %s %s %s\n' "$_ts" "${3:-}" "${2:-?}" "$1" > "$SHAV_STATE/ALERT" 2>/dev/null || :
  printf '%s\t%s\t%s\n' "$_ts" "${2:-?}" "$1" >> "$SHAV_STATE/ALERT.history" 2>/dev/null || :
}
shav_on on_detect shav_plugin_marker_on_detect
