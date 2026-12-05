#!/bin/sh
# shav-plugin: name=junit_export
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=JUnit XML для CI
# shav-plugin: tags=report,junit,ci
#
# Пишет $SHAV_STATE/reports/scan-<время>.junit.xml: каждая находка —
# отдельный failed testcase. Jenkins/GitLab/TeamCity показывают такие отчёты
# как результаты тестов, без отдельного парсера.
# Настройка: SHAV_PLUGIN_JUNIT=0, SHAV_PLUGIN_REPORT_DIR=<каталог>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_junit_dir() { printf '%s' "${SHAV_PLUGIN_REPORT_DIR:-$SHAV_STATE/reports}"; }
shav_plugin_junit_x() {
  printf '%s' "${1:-}" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g; s/"/\&quot;/g'
}
shav_plugin_junit_on_detect() {
  [ "${SHAV_PLUGIN_JUNIT:-1}" != 0 ] || return 0
  _d=$(shav_plugin_junit_dir)
  mkdir -p -- "$_d" 2>/dev/null || :
  printf '%s\t%s\t%s\t%s\n' "$1" "${2:-?}" "${3:-low}" "${4:-}" \
    >> "$_d/.junit.tsv" 2>/dev/null || :
}
shav_plugin_junit_on_stop() {
  [ "${SHAV_PLUGIN_JUNIT:-1}" != 0 ] || return 0
  _d=$(shav_plugin_junit_dir)
  _src="$_d/.junit.tsv"
  mkdir -p -- "$_d" 2>/dev/null || :
  _ts=$(date -u '+%Y-%m-%dT%H-%M-%SZ' 2>/dev/null || echo now)
  _o="$_d/scan-$_ts.junit.xml"
  _n=0
  [ -s "$_src" ] && _n=$(awk 'END{print NR+0}' "$_src")
  {
    printf '<?xml version="1.0" encoding="UTF-8"?>\n'
    printf '<testsuite name="shav" tests="%s" failures="%s" errors="0" time="0">\n' "$_n" "$_n"
    if [ -s "$_src" ]; then
      while IFS="$(printf '\t')" read -r _pf _nm _sv _tp; do
        printf '  <testcase classname="shav.%s" name="%s">\n' \
          "$(shav_plugin_junit_x "$_tp")" "$(shav_plugin_junit_x "$_pf")"
        printf '    <failure message="%s" type="%s"/>\n' \
          "$(shav_plugin_junit_x "$_nm ($_sv)")" "$(shav_plugin_junit_x "$_sv")"
        printf '  </testcase>\n'
      done < "$_src"
    fi
    printf '</testsuite>\n'
  } > "$_o" 2>/dev/null || :
  rm -f -- "$_src" 2>/dev/null || :
}
shav_on on_detect shav_plugin_junit_on_detect
shav_on post_scan shav_plugin_junit_on_stop
