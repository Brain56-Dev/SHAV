#!/bin/sh
# shav-plugin: name=sarif_export
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=SARIF 2.1.0 для GitHub Code Scanning
# shav-plugin: tags=report,sarif,ci
#
# Пишет $SHAV_STATE/reports/scan-<время>.sarif — формат SARIF 2.1.0
# для загрузки в GitHub Code Scanning или другие SARIF-просмотрщики.
# Уровни: critical/high → error, medium → warning, low → note.
# Настройка: SHAV_PLUGIN_SARIF=0, SHAV_PLUGIN_REPORT_DIR=<каталог>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_sarif_dir() { printf '%s' "${SHAV_PLUGIN_REPORT_DIR:-$SHAV_STATE/reports}"; }
shav_plugin_sarif_on_detect() {
  [ "${SHAV_PLUGIN_SARIF:-1}" != 0 ] || return 0
  _d=$(shav_plugin_sarif_dir)
  mkdir -p -- "$_d" 2>/dev/null || :
  printf '%s\t%s\t%s\t%s\n' "$1" "${2:-?}" "${3:-low}" "${4:-}" \
    >> "$_d/.sarif.tsv" 2>/dev/null || :
}
shav_plugin_sarif_on_stop() {
  [ "${SHAV_PLUGIN_SARIF:-1}" != 0 ] || return 0
  _d=$(shav_plugin_sarif_dir)
  _src="$_d/.sarif.tsv"
  mkdir -p -- "$_d" 2>/dev/null || :
  _ts=$(date -u '+%Y-%m-%dT%H-%M-%SZ' 2>/dev/null || echo now)
  _o="$_d/scan-$_ts.sarif"
  _ver=$(shav_cfg shav_version 2>/dev/null || echo 0)
  {
    printf '{"version":"2.1.0","$schema":"https://json.schemastore.org/sarif-2.1.0.json",\n'
    printf '"runs":[{"tool":{"driver":{"name":"shav","informationUri":"https://github.com/Brain56-Dev/SHAV","rules":['
    if [ -s "$_src" ]; then
      cut -f2 -- "$_src" 2>/dev/null | sort -u | awk '
        { printf "%s{\"id\":\"%s\"}", (NR > 1 ? "," : ""), $0 }'
    fi
    printf ']}},"results":['
    if [ -s "$_src" ]; then
      awk -F'\t' '
        function esc(s) { gsub(/\\/, "\\\\", s); gsub(/"/, "\\\"", s); return s }
        function lvl(s) {
          if (s == "critical" || s == "high") return "error";
          if (s == "medium") return "warning";
          return "note"
        }
        { printf "%s{\"ruleId\":\"%s\",\"level\":\"%s\",\"message\":{\"text\":\"%s (%s): %s\"},",
            (NR > 1 ? "," : ""), esc($2), lvl($3), esc($2), esc($3), esc($4);
          printf "\"locations\":[{\"physicalLocation\":{\"artifactLocation\":{\"uri\":\"file://%s\"}}}]}",
            esc($1) }' "$_src" 2>/dev/null
    fi
    printf ']}]}\n'
  } > "$_o" 2>/dev/null || :
  rm -f -- "$_src" 2>/dev/null || :
}
shav_on on_detect shav_plugin_sarif_on_detect
shav_on post_scan shav_plugin_sarif_on_stop
