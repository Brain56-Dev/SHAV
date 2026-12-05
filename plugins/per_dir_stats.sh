#!/bin/sh
# shav-plugin: name=per_dir_stats
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Статистика по каталогам
# shav-plugin: tags=stats,report
#
# Копит «каталог + имя угрозы» и после скана сводит в
# $SHAV_STATE/reports/by_dir.txt: сколько находок пришлось на каталог.
# Настройка: SHAV_PLUGIN_DIRSTAT_PATH=<каталог состояния>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_dirstat_dir() { printf '%s' "${SHAV_PLUGIN_DIRSTAT_PATH:-$SHAV_STATE}"; }
shav_plugin_dirstat_on_detect() {
  _d=$(shav_plugin_dirstat_dir)
  mkdir -p -- "$_d/state" 2>/dev/null || :
  printf '%s\n' "$(dirname -- "$1")" >> "$_d/state/dirs.txt" 2>/dev/null || :
}
shav_plugin_dirstat_on_stop() {
  _d=$(shav_plugin_dirstat_dir)
  _src="$_d/state/dirs.txt"
  [ -s "$_src" ] || return 0
  mkdir -p -- "$_d/reports" 2>/dev/null || :
  sort -- "$_src" 2>/dev/null | uniq -c | sort -rn | head -25 \
    > "$_d/reports/by_dir.txt" 2>/dev/null || :
}
shav_on on_detect shav_plugin_dirstat_on_detect
shav_on post_scan shav_plugin_dirstat_on_stop
