#!/bin/sh
# shav-plugin: name=telegram_alert
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Оповещение в Telegram
# shav-plugin: tags=notify,network
#
# Отправляет находки high/critical ботом Telegram Bot API.
# Нужны токен и chat_id: SHAV_TELEGRAM_TOKEN / SHAV_TELEGRAM_CHAT
# или ключи telegram_token / telegram_chat в conf. Без них плагин молчит.
# Требует curl.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_telegram_on_detect() {
  _tok=${SHAV_TELEGRAM_TOKEN:-$(shav_cfg telegram_token '')}
  _chat=${SHAV_TELEGRAM_CHAT:-$(shav_cfg telegram_chat '')}
  [ -n "$_tok" ] && [ -n "$_chat" ] || return 0
  case ${3:-low} in high|critical) ;; *) return 0 ;; esac
  shav_have curl || return 0
  _txt=$(printf 'shav: %s\n%s\nОпасность: %s' "${2:-угроза}" "$1" "${3:-low}")
  curl -fsS -m 10 --retry 1 -o /dev/null \
    --data-urlencode "chat_id=$_chat" --data-urlencode "text=$_txt" \
    "https://api.telegram.org/bot$_tok/sendMessage" 2>/dev/null || :
}
shav_on on_detect shav_plugin_telegram_on_detect
