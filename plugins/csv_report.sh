#!/bin/sh
# shav-plugin: name=csv_report
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=CSV-журнал находок для таблиц
# shav-plugin: tags=log,csv
#
# Пишет находки в $SHAV_STATE/logs/threats.csv с заголовком,
# поля экранируются кавычками — файл открывается в Excel/LibreOffice.
# Настройка: SHAV_PLUGIN_CSV=0, SHAV_PLUGIN_CSV_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_csv_path() { printf '%s' "${SHAV_PLUGIN_CSV_PATH:-$SHAV_STATE/logs/threats.csv}"; }
shav_plugin_csv_q() { printf '"%s"' "$(printf '%s' "${1:-}" | tr '\n' ' ' | sed 's/"/""/g')"; }
shav_plugin_csv_on_detect() {
  [ "${SHAV_PLUGIN_CSV:-1}" != 0 ] || return 0
  _p=$(shav_plugin_csv_path)
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  [ -s "$_p" ] || printf 'ts,file,name,severity,type,details\n' >> "$_p" 2>/dev/null || :
  printf '%s,%s,%s,%s,%s,%s\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" \
    "$(shav_plugin_csv_q "$1")" "$(shav_plugin_csv_q "$2")" "${3:-low}" "${4:-}" \
    "$(shav_plugin_csv_q "$5")" >> "$_p" 2>/dev/null || :
}
shav_on on_detect shav_plugin_csv_on_detect
