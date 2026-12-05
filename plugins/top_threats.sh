#!/bin/sh
# shav-plugin: name=top_threats
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Топ-10 имён угроз
# shav-plugin: tags=stats,report
#
# Копит имена находок и после каждого скана пишет
# $SHAV_STATE/reports/top.txt — десять самых частых имён за всё время.
# Настройка: SHAV_PLUGIN_TOP_PATH=<каталог состояния>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_top_dir() { printf '%s' "${SHAV_PLUGIN_TOP_PATH:-$SHAV_STATE}"; }
shav_plugin_top_on_detect() {
  _d=$(shav_plugin_top_dir)
  mkdir -p -- "$_d/state" 2>/dev/null || :
  printf '%s\n' "${2:-?}" >> "$_d/state/names.txt" 2>/dev/null || :
}
shav_plugin_top_on_stop() {
  _d=$(shav_plugin_top_dir)
  _src="$_d/state/names.txt"
  [ -s "$_src" ] || return 0
  mkdir -p -- "$_d/reports" 2>/dev/null || :
  sort -- "$_src" 2>/dev/null | uniq -c | sort -rn | head -10 \
    > "$_d/reports/top.txt" 2>/dev/null || :
}
shav_on on_detect shav_plugin_top_on_detect
shav_on post_scan shav_plugin_top_on_stop
