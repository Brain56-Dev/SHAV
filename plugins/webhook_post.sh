#!/bin/sh
# shav-plugin: name=webhook_post
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=POST JSON на свой вебхук
# shav-plugin: tags=notify,network,webhook
#
# Отправляет каждую находку JSON-объектом на адрес вебхука.
# Адрес: SHAV_WEBHOOK_URL или ключ webhook_url в conf. Без адреса молчит.
# Тело: {"tool":"shav","file":…,"name":…,"severity":…,"type":…,"details":…}.
# Требует curl.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_webhook_on_detect() {
  _u=${SHAV_WEBHOOK_URL:-$(shav_cfg webhook_url '')}
  [ -n "$_u" ] || return 0
  shav_have curl || return 0
  _j=$(printf '{"tool":"shav","file":"%s","name":"%s","severity":"%s","type":"%s","details":"%s"}' \
    "$(shav_json_str "$1")" "$(shav_json_str "$2")" "${3:-low}" "${4:-}" "$(shav_json_str "$5")")
  curl -fsS -m 10 --retry 1 -o /dev/null -H 'Content-Type: application/json' \
    -X POST --data "$_j" "$_u" 2>/dev/null || :
}
shav_on on_detect shav_plugin_webhook_on_detect
