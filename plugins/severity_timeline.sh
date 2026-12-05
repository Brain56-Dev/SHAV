#!/bin/sh
# shav-plugin: name=severity_timeline
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Таймлайн по опасности
# shav-plugin: tags=stats,timeline
#
# Дописывает в $SHAV_STATE/logs/severity_timeline.csv строку на скан:
# время и сколько было critical/high/medium/low. Годится для графиков.
# Считает по накопленным счётчикам severity_counter.
# Настройка: SHAV_PLUGIN_TIMELINE=0, SHAV_PLUGIN_TIMELINE_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_timeline_on_stop() {
  [ "${SHAV_PLUGIN_TIMELINE:-1}" != 0 ] || return 0
  _p=${SHAV_PLUGIN_TIMELINE_PATH:-$SHAV_STATE/logs/severity_timeline.csv}
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  [ -s "$_p" ] || printf 'ts,critical,high,medium,low,threats\n' >> "$_p" 2>/dev/null || :
  _src="$SHAV_STATE/state/severity.tsv"
  _c=0; _h=0; _m=0; _l=0
  if [ -r "$_src" ]; then
    _c=$(awk -F'\t' '$1 == "critical" {print $2+0}' "$_src" 2>/dev/null || echo 0)
    _h=$(awk -F'\t' '$1 == "high" {print $2+0}' "$_src" 2>/dev/null || echo 0)
    _m=$(awk -F'\t' '$1 == "medium" {print $2+0}' "$_src" 2>/dev/null || echo 0)
    _l=$(awk -F'\t' '$1 == "low" {print $2+0}' "$_src" 2>/dev/null || echo 0)
  fi
  printf '%s,%s,%s,%s,%s,%s\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" \
    "${_c:-0}" "${_h:-0}" "${_m:-0}" "${_l:-0}" "${2:-0}" >> "$_p" 2>/dev/null || :
}
shav_on post_scan shav_plugin_timeline_on_stop
