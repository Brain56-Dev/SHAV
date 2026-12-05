#!/bin/sh
# shav-plugin: name=dedupe_alert
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Одно уведомление на имя за скан
# shav-plugin: tags=notify,policy
#
# Уведомляет о каждом имени угрозы только один раз за скан,
# даже если файлов с ним десятки. Список сбрасывается на scan_start.
# Настройка: SHAV_PLUGIN_DEDUPE=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_dedupe_file() { printf '%s' "$SHAV_STATE/state/alerted.txt"; }
shav_plugin_dedupe_reset() {
  mkdir -p -- "$SHAV_STATE/state" 2>/dev/null || :
  : > "$(shav_plugin_dedupe_file)" 2>/dev/null || :
}
shav_plugin_dedupe_on_detect() {
  [ "${SHAV_PLUGIN_DEDUPE:-1}" != 0 ] || return 0
  _f=$(shav_plugin_dedupe_file)
  mkdir -p -- "$SHAV_STATE/state" 2>/dev/null || :
  _k=${2:-unknown}
  if grep -qxF -- "$_k" "$_f" 2>/dev/null; then return 0; fi
  printf '%s\n' "$_k" >> "$_f" 2>/dev/null || :
  shav_notify 1 "новая угроза: $_k ($1)"
}
shav_on scan_start shav_plugin_dedupe_reset
shav_on on_detect shav_plugin_dedupe_on_detect
