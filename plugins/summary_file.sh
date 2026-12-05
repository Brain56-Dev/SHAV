#!/bin/sh
# shav-plugin: name=summary_file
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Последняя сводка в одном файле
# shav-plugin: tags=report,summary
#
# Перезаписывает $SHAV_STATE/last_scan.summary строкой
# «время, файлов, находок» — удобно читать из скриптов и мониторинга.
# Настройка: SHAV_PLUGIN_SUMMARY_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_summary_on_stop() {
  _p=${SHAV_PLUGIN_SUMMARY_PATH:-$SHAV_STATE/last_scan.summary}
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  printf 'ts=%s scanned=%s threats=%s\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" "${1:-0}" "${2:-0}" \
    > "$_p" 2>/dev/null || :
}
shav_on post_scan shav_plugin_summary_on_stop
