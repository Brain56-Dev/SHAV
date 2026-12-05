#!/bin/sh
# shav-plugin: name=gotify_alert
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Push через Gotify
# shav-plugin: tags=notify,network,gotify
#
# Отправляет находки в self-hosted Gotify.
# Нужны SHAV_GOTIFY_URL (http://host:8080) и SHAV_GOTIFY_TOKEN.
# Без них молчит. Требует curl.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_gotify_on_detect() {
  _u=${SHAV_GOTIFY_URL:-}
  _t=${SHAV_GOTIFY_TOKEN:-}
  [ -n "$_u" ] && [ -n "$_t" ] || return 0
  case ${3:-low} in high|critical) ;; *) return 0 ;; esac
  shav_have curl || return 0
  _prio=5
  [ "${3:-low}" = critical ] && _prio=9
  _msg=$(printf '%s (%s)\n%s' "${2:-угроза}" "${3:-low}" "$1")
  _j=$(printf '{"title":"shav","message":"%s","priority":%s}' \
    "$(shav_json_str "$_msg")" "$_prio")
  curl -fsS -m 10 --retry 1 -o /dev/null -H 'Content-Type: application/json' \
    -X POST --data "$_j" "${_u%/}/message?token=${_t}" 2>/dev/null || :
}
shav_on on_detect shav_plugin_gotify_on_detect
