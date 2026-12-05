#!/bin/sh
# shav-plugin: name=ntfy_alert
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Push-уведомление через ntfy
# shav-plugin: tags=notify,network,ntfy
#
# Отправляет находки в ntfy (self-hosted или ntfy.sh).
# Адрес: SHAV_NTFY_URL (полный URL топика) или SHAV_NTFY_TOPIC
# (тогда берётся https://ntfy.sh/<топик>). Без настройки молчит.
# Требует curl.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_ntfy_on_detect() {
  _u=${SHAV_NTFY_URL:-}
  if [ -z "$_u" ] && [ -n "${SHAV_NTFY_TOPIC:-}" ]; then
    _u="https://ntfy.sh/$SHAV_NTFY_TOPIC"
  fi
  [ -n "$_u" ] || return 0
  case ${3:-low} in high|critical) ;; *) return 0 ;; esac
  shav_have curl || return 0
  _prio=default
  [ "${3:-low}" = critical ] && _prio=urgent
  _txt=$(printf '%s (%s): %s' "${2:-угроза}" "${3:-low}" "$1")
  curl -fsS -m 10 --retry 1 -o /dev/null \
    -H "Title: shav: ${2:-угроза}" -H "Priority: $_prio" -H 'Tags: warning' \
    -d "$_txt" "$_u" 2>/dev/null || :
}
shav_on on_detect shav_plugin_ntfy_on_detect
