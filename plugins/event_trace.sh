#!/bin/sh
# shav-plugin: name=event_trace
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Трассировка событий для разработки
# shav-plugin: tags=debug,dev
#
# Пишет все события плагинов в $SHAV_STATE/logs/event_trace.log,
# когда задано SHAV_PLUGIN_DEBUG=1. Основной инструмент отладки плагинов.
# Настройка: SHAV_PLUGIN_DEBUG=1, SHAV_PLUGIN_TRACE_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_trace_line() {
  [ "${SHAV_PLUGIN_DEBUG:-0}" = 1 ] || return 0
  _p=${SHAV_PLUGIN_TRACE_PATH:-$SHAV_STATE/logs/event_trace.log}
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  printf '%s %-10s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" \
    "${1:-event}" "${2:-}" >> "$_p" 2>/dev/null || :
}
shav_plugin_trace_start() { shav_plugin_trace_line scan_start "${1:-?}"; }
shav_plugin_trace_detect() { shav_plugin_trace_line on_detect "${2:-?}:${3:-?}"; }
shav_plugin_trace_stop() { shav_plugin_trace_line post_scan "scanned=${1:-0} threats=${2:-0}"; }
shav_on scan_start shav_plugin_trace_start
shav_on on_detect shav_plugin_trace_detect
shav_on post_scan shav_plugin_trace_stop
