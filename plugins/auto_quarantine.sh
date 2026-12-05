#!/bin/sh
# shav-plugin: name=auto_quarantine
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Авто-карантин critical
# shav-plugin: tags=policy,quarantine
#
# Переводит в карантин всё, что получило critical. По умолчанию ВЫКЛ:
# включение — SHAV_PLUGIN_AUTOQUAR=1. Не сочетайте с «scan --quarantine»:
# карантин сработает один раз, второй вызов не найдёт файл.
# Журнал: $SHAV_STATE/logs/plugins.log.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_autoquar_on_detect() {
  [ "${SHAV_PLUGIN_AUTOQUAR:-0}" = 1 ] || return 0
  [ "${3:-low}" = critical ] || return 0
  [ -e "$1" ] || return 0
  _id=$(quarantine_add "$1" "${2:-autoquarantine}" 2>/dev/null) || _id=""
  if [ -n "$_id" ]; then
    shav_log auto_quarantine "в карантин: $1 (id: $_id)"
  else
    shav_log auto_quarantine "не удалось поместить в карантин: $1"
  fi
}
shav_on on_detect shav_plugin_autoquar_on_detect
