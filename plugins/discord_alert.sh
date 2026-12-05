#!/bin/sh
# shav-plugin: name=discord_alert
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Оповещение в Discord
# shav-plugin: tags=notify,network,discord
#
# Отправляет high/critical в Discord webhook.
# Адрес: SHAV_DISCORD_WEBHOOK или ключ discord_webhook в conf.
# Требует curl.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_discord_on_detect() {
  _u=${SHAV_DISCORD_WEBHOOK:-$(shav_cfg discord_webhook '')}
  [ -n "$_u" ] || return 0
  case ${3:-low} in high|critical) ;; *) return 0 ;; esac
  shav_have curl || return 0
  _txt=$(printf 'shav: %s — %s (%s)' "${2:-угроза}" "$1" "${3:-low}")
  _j=$(printf '{"content":"%s"}' "$(shav_json_str "$_txt")")
  curl -fsS -m 10 --retry 1 -o /dev/null -H 'Content-Type: application/json' \
    -X POST --data "$_j" "$_u" 2>/dev/null || :
}
shav_on on_detect shav_plugin_discord_on_detect
