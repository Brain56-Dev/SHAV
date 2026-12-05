#!/bin/sh
# shav-plugin: name=nagios_status
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Статус-файл для Nagios/Zabbix
# shav-plugin: tags=monitoring,nagios
#
# Пишет $SHAV_STATE/status/shav.status строкой
# «OK|CRITICAL scanned=… threats=… ts=…» — внешняя проверка читает одну строку.
# Настройка: SHAV_PLUGIN_NAGIOS=0, SHAV_PLUGIN_NAGIOS_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_nagios_on_stop() {
  [ "${SHAV_PLUGIN_NAGIOS:-1}" != 0 ] || return 0
  _p=${SHAV_PLUGIN_NAGIOS_PATH:-$SHAV_STATE/status/shav.status}
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  _th=${2:-0}; case $_th in ''|*[!0-9]*) _th=0 ;; esac
  if [ "$_th" -gt 0 ]; then _s=CRITICAL; else _s=OK; fi
  printf '%s scanned=%s threats=%s ts=%s\n' "$_s" "${1:-0}" "$_th" \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" > "$_p" 2>/dev/null || :
}
shav_on post_scan shav_plugin_nagios_on_stop
