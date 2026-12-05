#!/bin/sh
# shav-plugin: name=report_md
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Markdown-отчёт после скана
# shav-plugin: tags=report,markdown
#
# Собирает находки в $SHAV_STATE/reports/scan-<время>.md:
# заголовок, сводка и таблица «файл — угроза — опасность — тип».
# Настройка: SHAV_PLUGIN_REPORT_MD=0, SHAV_PLUGIN_REPORT_DIR=<каталог>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_md_dir() { printf '%s' "${SHAV_PLUGIN_REPORT_DIR:-$SHAV_STATE/reports}"; }
shav_plugin_md_on_detect() {
  [ "${SHAV_PLUGIN_REPORT_MD:-1}" != 0 ] || return 0
  _d=$(shav_plugin_md_dir)
  mkdir -p -- "$_d" 2>/dev/null || :
  printf '| %s | %s | %s | %s |\n' \
    "$(printf '%s' "$1" | tr '|' '/')" "$(printf '%s' "${2:-?}" | tr '|' '/')" \
    "${3:-low}" "${4:-}" >> "$_d/.current.tsv" 2>/dev/null || :
}
shav_plugin_md_on_stop() {
  [ "${SHAV_PLUGIN_REPORT_MD:-1}" != 0 ] || return 0
  _d=$(shav_plugin_md_dir)
  mkdir -p -- "$_d" 2>/dev/null || :
  _ts=$(date -u '+%Y-%m-%dT%H-%M-%SZ' 2>/dev/null || echo now)
  _o="$_d/scan-$_ts.md"
  {
    printf '# Отчёт shav — %s\n\n' "$_ts"
    printf 'Проверено файлов: %s · находок: %s\n\n' "${1:-0}" "${2:-0}"
    printf '| Файл | Угроза | Опасность | Тип |\n|---|---|---|---|\n'
    [ -s "$_d/.current.tsv" ] && cat -- "$_d/.current.tsv"
  } > "$_o" 2>/dev/null || :
  rm -f -- "$_d/.current.tsv" 2>/dev/null || :
}
shav_on on_detect shav_plugin_md_on_detect
shav_on post_scan shav_plugin_md_on_stop
