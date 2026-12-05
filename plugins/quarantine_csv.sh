#!/bin/sh
# shav-plugin: name=quarantine_csv
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Реестр карантина в CSV
# shav-plugin: tags=quarantine,report
#
# При каждом помещении файла в карантин дописывает строку в
# $SHAV_STATE/quarantine/registry.csv: время, id, файл, угроза, опасность.
# Реестр читается из Excel/LibreOffice и переживает purge карантина.
# Настройка: SHAV_PLUGIN_QC_CSV=0, SHAV_PLUGIN_QC_CSV_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_qcsv_path() {
  printf '%s' "${SHAV_PLUGIN_QC_CSV_PATH:-$SHAV_STATE/quarantine/registry.csv}"
}
shav_plugin_qcsv_q() {
  printf '"%s"' "$(printf '%s' "${1:-}" | tr '\n' ' ' | sed 's/"/""/g')"
}
shav_plugin_qcsv_on_quarantine() {
  [ "${SHAV_PLUGIN_QC_CSV:-1}" != 0 ] || return 0
  _p=$(shav_plugin_qcsv_path)
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  [ -s "$_p" ] || printf 'ts,id,file,threat,severity\n' >> "$_p" 2>/dev/null || :
  printf '%s,%s,%s,%s,%s\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" \
    "$(shav_plugin_qcsv_q "${2:-?}")" "$(shav_plugin_qcsv_q "${1:-?}")" \
    "$(shav_plugin_qcsv_q "${3:-?}")" "${4:-low}" >> "$_p" 2>/dev/null || :
}
shav_on on_quarantine shav_plugin_qcsv_on_quarantine
