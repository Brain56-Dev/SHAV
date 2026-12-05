#!/bin/sh
# shav-plugin: name=report_html
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=HTML-отчёт после скана
# shav-plugin: tags=report,html
#
# Пишет автономный HTML-отчёт $SHAV_STATE/reports/scan-<время>.html
# с таблицей находок; открывается в браузере без внешних ресурсов.
# Настройка: SHAV_PLUGIN_REPORT_HTML=0, SHAV_PLUGIN_REPORT_DIR=<каталог>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_html_dir() { printf '%s' "${SHAV_PLUGIN_REPORT_DIR:-$SHAV_STATE/reports}"; }
shav_plugin_html_esc() {
  printf '%s' "${1:-}" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g; s/"/\&quot;/g'
}
shav_plugin_html_on_detect() {
  [ "${SHAV_PLUGIN_REPORT_HTML:-1}" != 0 ] || return 0
  _d=$(shav_plugin_html_dir)
  mkdir -p -- "$_d" 2>/dev/null || :
  printf '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>\n' \
    "$(shav_plugin_html_esc "$1")" "$(shav_plugin_html_esc "${2:-?}")" \
    "$(shav_plugin_html_esc "${3:-low}")" "$(shav_plugin_html_esc "${4:-}")" \
    >> "$_d/.current.html" 2>/dev/null || :
}
shav_plugin_html_on_stop() {
  [ "${SHAV_PLUGIN_REPORT_HTML:-1}" != 0 ] || return 0
  _d=$(shav_plugin_html_dir)
  mkdir -p -- "$_d" 2>/dev/null || :
  _ts=$(date -u '+%Y-%m-%dT%H-%M-%SZ' 2>/dev/null || echo now)
  _o="$_d/scan-$_ts.html"
  {
    printf '<!doctype html>\n<html lang="ru"><head><meta charset="utf-8">\n'
    printf '<title>shav — отчёт %s</title>\n' "$_ts"
    printf '<style>body{font:14px system-ui,sans-serif;margin:2em}table{border-collapse:collapse}'
    printf 'th,td{border:1px solid #ccc;padding:4px 8px;text-align:left}th{background:#f2f2f2}</style>\n'
    printf '</head><body>\n<h1>Отчёт shav — %s</h1>\n' "$_ts"
    printf '<p>Проверено файлов: %s · находок: %s</p>\n' "${1:-0}" "${2:-0}"
    printf '<table><tr><th>Файл</th><th>Угроза</th><th>Опасность</th><th>Тип</th></tr>\n'
    [ -s "$_d/.current.html" ] && cat -- "$_d/.current.html"
    printf '</table>\n</body></html>\n'
  } > "$_o" 2>/dev/null || :
  rm -f -- "$_d/.current.html" 2>/dev/null || :
}
shav_on on_detect shav_plugin_html_on_detect
shav_on post_scan shav_plugin_html_on_stop
