#!/bin/sh
# shav-plugin: name=terminal_bell
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Звонок и строка в терминале
# shav-plugin: tags=notify,tty
#
# При находке в интерактивном терминале подаёт звуковой сигнал и печатает
# строку в stderr (в конвейерах и при --json молчит).
# Настройка: SHAV_PLUGIN_BELL=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_bell_on_detect() {
  [ "${SHAV_PLUGIN_BELL:-1}" != 0 ] || return 0
  [ -t 2 ] || return 0
  printf '\a' >&2 2>/dev/null || :
  printf '[shav] %s: %s (%s)\n' "${2:-угроза}" "$1" "${3:-low}" >&2 2>/dev/null || :
}
shav_on on_detect shav_plugin_bell_on_detect
