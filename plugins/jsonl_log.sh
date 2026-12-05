#!/bin/sh
# shav-plugin: name=jsonl_log
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=JSONL-журнал находок
# shav-plugin: tags=log,json
#
# Каждая находка дописывается одной JSON-строкой в
# $SHAV_STATE/logs/threats.jsonl (одна строка — один объект).
# Настройка: SHAV_PLUGIN_JSONL=0 выключает, SHAV_PLUGIN_JSONL_PATH меняет путь.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_jsonl_on_detect() {
  [ "${SHAV_PLUGIN_JSONL:-1}" != 0 ] || return 0
  _p=${SHAV_PLUGIN_JSONL_PATH:-$SHAV_STATE/logs/threats.jsonl}
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  printf '{"ts":"%s","file":"%s","name":"%s","severity":"%s","type":"%s","details":"%s"}\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" \
    "$(shav_json_str "$1")" "$(shav_json_str "$2")" "${3:-low}" "${4:-}" \
    "$(shav_json_str "$5")" >> "$_p" 2>/dev/null || :
}
shav_on on_detect shav_plugin_jsonl_on_detect
