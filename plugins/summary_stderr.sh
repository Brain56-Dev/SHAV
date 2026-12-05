#!/bin/sh
# shav-plugin: name=summary_stderr
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Итоговая строка для терминала
# shav-plugin: tags=ux,tty
#
# После скана печатает в stderr «проверено N, находок M», если stderr —
# терминал. Удобно при интерактивной работе; в пайплайнах молчит.
# Настройка: SHAV_PLUGIN_QUIET=1 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_summary_stderr_on_stop() {
  [ "${SHAV_PLUGIN_QUIET:-0}" = 1 ] && return 0
  [ -t 2 ] || return 0
  printf '[shav] проверено %s, находок %s\n' "${1:-0}" "${2:-0}" >&2 2>/dev/null || :
}
shav_on post_scan shav_plugin_summary_stderr_on_stop
