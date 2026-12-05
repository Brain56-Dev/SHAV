#!/bin/sh
# shav-plugin: name=html_dashboard
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=HTML-дашборд с диаграммой
# shav-plugin: tags=report,html,dashboard
#
# Пишет $SHAV_STATE/reports/dashboard.html: накопленные находки по
# severity с горизонтальными полосами (inline SVG, без внешних файлов).
# Хорошо открывается локально или отдаётся nginx-ом.
# Настройка: SHAV_PLUGIN_DASH=0, SHAV_PLUGIN_DASH_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_dash_on_stop() {
  [ "${SHAV_PLUGIN_DASH:-1}" != 0 ] || return 0
  _p=${SHAV_PLUGIN_DASH_PATH:-$SHAV_STATE/reports/dashboard.html}
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  _src="$SHAV_STATE/state/severity.tsv"
  _c=0; _h=0; _m=0; _l=0
  if [ -r "$_src" ]; then
    _c=$(awk -F'\t' '$1 == "critical" {print $2+0}' "$_src" 2>/dev/null || echo 0)
    _h=$(awk -F'\t' '$1 == "high" {print $2+0}' "$_src" 2>/dev/null || echo 0)
    _m=$(awk -F'\t' '$1 == "medium" {print $2+0}' "$_src" 2>/dev/null || echo 0)
    _l=$(awk -F'\t' '$1 == "low" {print $2+0}' "$_src" 2>/dev/null || echo 0)
  fi
  {
    printf '<!doctype html><html lang="ru"><head><meta charset="utf-8">\n'
    printf '<title>shav — дашборд</title>\n'
    printf '<style>body{font:14px system-ui,sans-serif;margin:2em;background:#fafafa}'
    printf 'h1{font-size:1.4em}svg{background:#fff;border:1px solid #ddd}'
    printf '.row{display:flex;gap:12px;align-items:center;margin:6px 0}'
    printf '.k{width:90px;color:#555}</style></head><body>\n'
    printf '<h1>shav — сводка находок</h1>\n'
    printf '<p>обновлено: %s</p>\n' "$(date -u '+%Y-%m-%d %H:%M UTC' 2>/dev/null || echo '-')"
    printf '<div class="row"><span class="k">critical</span><svg width="400" height="18">'
    printf '<rect width="%s" height="18" fill="#c0392b"/></svg><b>%s</b></div>\n' \
      "$((_c * 20))" "$_c"
    printf '<div class="row"><span class="k">high</span><svg width="400" height="18">'
    printf '<rect width="%s" height="18" fill="#e67e22"/></svg><b>%s</b></div>\n' \
      "$((_h * 20))" "$_h"
    printf '<div class="row"><span class="k">medium</span><svg width="400" height="18">'
    printf '<rect width="%s" height="18" fill="#f1c40f"/></svg><b>%s</b></div>\n' \
      "$((_m * 20))" "$_m"
    printf '<div class="row"><span class="k">low</span><svg width="400" height="18">'
    printf '<rect width="%s" height="18" fill="#7f8c8d"/></svg><b>%s</b></div>\n' \
      "$((_l * 20))" "$_l"
    printf '</body></html>\n'
  } > "$_p" 2>/dev/null || :
}
shav_on post_scan shav_plugin_dash_on_stop
