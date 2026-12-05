#!/bin/sh
# shav-plugin: name=session_timer
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Длительность каждого скана
# shav-plugin: tags=stats,time
#
# Фиксирует время начала и дописывает длительность в
# $SHAV_STATE/logs/timings.log вместе с числом файлов и находок.
# Настройка: SHAV_PLUGIN_TIMINGS_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_timer_path() { printf '%s' "${SHAV_PLUGIN_TIMINGS_PATH:-$SHAV_STATE/logs/timings.log}"; }
shav_plugin_timer_start() {
  mkdir -p -- "$SHAV_STATE/state" 2>/dev/null || :
  [ -f "$SHAV_STATE/state/timer.start" ] || date +%s > "$SHAV_STATE/state/timer.start" 2>/dev/null || :
}
shav_plugin_timer_stop() {
  _f="$SHAV_STATE/state/timer.start"
  [ -r "$_f" ] || return 0
  _t0=$(cat -- "$_f" 2>/dev/null || echo 0)
  rm -f -- "$_f" 2>/dev/null || :
  _t1=$(date +%s 2>/dev/null || echo 0)
  _d=$((_t1 - _t0))
  [ "$_d" -ge 0 ] 2>/dev/null || _d=0
  _p=$(shav_plugin_timer_path)
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  printf '%s seconds=%s scanned=%s threats=%s\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" "$_d" "${1:-0}" "${2:-0}" \
    >> "$_p" 2>/dev/null || :
}
shav_on scan_start shav_plugin_timer_start
shav_on post_scan shav_plugin_timer_stop
