#!/bin/sh
# shav-plugin: name=slack_alert
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Оповещение в Slack
# shav-plugin: tags=notify,network,slack
#
# Отправляет находки high/critical в Slack incoming webhook.
# Адрес: SHAV_SLACK_WEBHOOK или ключ slack_webhook в conf. Без адреса молчит.
# Требует curl.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_slack_on_detect() {
  _u=${SHAV_SLACK_WEBHOOK:-$(shav_cfg slack_webhook '')}
  [ -n "$_u" ] || return 0
  case ${3:-low} in high|critical) ;; *) return 0 ;; esac
  shav_have curl || return 0
  _txt=$(printf 'shav: %s — %s (%s)' "${2:-угроза}" "$1" "${3:-low}")
  _j=$(printf '{"text":"%s"}' "$(shav_json_str "$_txt")")
  curl -fsS -m 10 --retry 1 -o /dev/null -H 'Content-Type: application/json' \
    -X POST --data "$_j" "$_u" 2>/dev/null || :
}
shav_on on_detect shav_plugin_slack_on_detect
