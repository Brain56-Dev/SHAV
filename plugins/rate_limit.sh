#!/bin/sh
# shav-plugin: name=rate_limit
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Не больше N уведомлений за скан
# shav-plugin: tags=notify,policy
#
# Ограничивает поток уведомлений: не больше N за один запуск скана
# (по умолчанию 5). Счётчик сбрасывается на scan_start.
# Настройка: SHAV_PLUGIN_RATE_MAX=<число>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_rate_file() { printf '%s' "$SHAV_STATE/state/notify_count"; }
shav_plugin_rate_reset() {
  mkdir -p -- "$SHAV_STATE/state" 2>/dev/null || :
  printf '0\n' > "$(shav_plugin_rate_file)" 2>/dev/null || :
}
shav_plugin_rate_on_detect() {
  _max=${SHAV_PLUGIN_RATE_MAX:-5}
  _f=$(shav_plugin_rate_file)
  mkdir -p -- "$SHAV_STATE/state" 2>/dev/null || :
  _n=$(cat -- "$_f" 2>/dev/null || echo 0)
  case $_n in ''|*[!0-9]*) _n=0 ;; esac
  _n=$((_n + 1))
  printf '%s\n' "$_n" > "$_f" 2>/dev/null || :
  [ "$_n" -le "$_max" ] 2>/dev/null || return 0
  shav_notify "$_n" "shav: ${2:-угроза} в $1"
}
shav_on scan_start shav_plugin_rate_reset
shav_on on_detect shav_plugin_rate_on_detect
