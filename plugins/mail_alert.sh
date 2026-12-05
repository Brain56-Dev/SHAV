#!/bin/sh
# shav-plugin: name=mail_alert
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Письмо о критической находке
# shav-plugin: tags=notify,mail
#
# Отправляет письмо на адрес из SHAV_MAIL_TO или ключа mail_to.
# Использует mail, если его нет — sendmail -t.
# Для потоков находок сочетайте с rate_limit (см. каталог плагинов).
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_mail_on_detect() {
  _to=${SHAV_MAIL_TO:-$(shav_cfg mail_to '')}
  [ -n "$_to" ] || return 0
  case ${3:-low} in high|critical) ;; *) return 0 ;; esac
  _sub="shav: ${2:-угроза}"
  _body=$(printf 'Файл: %s\nУгроза: %s\nОпасность: %s\nТип: %s' \
    "$1" "${2:-}" "${3:-}" "${4:-}")
  if shav_have mail; then
    printf '%s\n' "$_body" | mail -s "$_sub" "$_to" 2>/dev/null || :
  elif shav_have sendmail; then
    printf 'To: %s\nSubject: %s\n\n%s\n' "$_to" "$_sub" "$_body" | sendmail -t 2>/dev/null || :
  fi
}
shav_on on_detect shav_plugin_mail_on_detect
