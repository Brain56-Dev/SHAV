#!/bin/sh
# shav-plugin: name=report_json
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Структурированный JSON-отчёт скана
# shav-plugin: tags=report,json
#
# Пишет $SHAV_STATE/reports/scan-<время>.json с итогами и списком находок
# (путь, имя, опасность, тип). В отличие от `shav scan --json`, файл
# остаётся на диске и удобен для последующей обработки.
# Настройка: SHAV_PLUGIN_REPORT_JSON=0, SHAV_PLUGIN_REPORT_DIR=<каталог>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_rjson_dir() { printf '%s' "${SHAV_PLUGIN_REPORT_DIR:-$SHAV_STATE/reports}"; }
shav_plugin_rjson_on_detect() {
  [ "${SHAV_PLUGIN_REPORT_JSON:-1}" != 0 ] || return 0
  _d=$(shav_plugin_rjson_dir)
  mkdir -p -- "$_d" 2>/dev/null || :
  printf '%s\t%s\t%s\t%s\n' "$1" "${2:-?}" "${3:-low}" "${4:-}" \
    >> "$_d/.report.tsv" 2>/dev/null || :
}
shav_plugin_rjson_on_stop() {
  [ "${SHAV_PLUGIN_REPORT_JSON:-1}" != 0 ] || return 0
  _d=$(shav_plugin_rjson_dir)
  _src="$_d/.report.tsv"
  mkdir -p -- "$_d" 2>/dev/null || :
  _ts=$(date -u '+%Y-%m-%dT%H-%M-%SZ' 2>/dev/null || echo now)
  _o="$_d/scan-$_ts.json"
  {
    printf '{"tool":"shav","ts":"%s","scanned":%s,"threats":%s,"findings":[' \
      "$_ts" "${1:-0}" "${2:-0}"
    if [ -s "$_src" ]; then
      awk -F'\t' '
        function esc(s) { gsub(/\\/, "\\\\", s); gsub(/"/, "\\\"", s); return s }
        { printf "%s{\"file\":\"%s\",\"name\":\"%s\",\"severity\":\"%s\",\"type\":\"%s\"}",
            (NR > 1 ? "," : ""), esc($1), esc($2), esc($3), esc($4) }' "$_src" 2>/dev/null
    fi
    printf ']}\n'
  } > "$_o" 2>/dev/null || :
  rm -f -- "$_src" 2>/dev/null || :
}
shav_on on_detect shav_plugin_rjson_on_detect
shav_on post_scan shav_plugin_rjson_on_stop
