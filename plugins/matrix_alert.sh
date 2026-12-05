#!/bin/sh
# shav-plugin: name=matrix_alert
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Оповещение в Matrix
# shav-plugin: tags=notify,network,matrix
#
# Отправляет high/critical в комнату Matrix через client-server API.
# Нужны SHAV_MATRIX_HS (https://matrix.org), SHAV_MATRIX_ROOM (!id:server)
# и SHAV_MATRIX_TOKEN. Без них молчит. Требует curl.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_matrix_on_detect() {
  _hs=${SHAV_MATRIX_HS:-}
  _room=${SHAV_MATRIX_ROOM:-}
  _tok=${SHAV_MATRIX_TOKEN:-}
  [ -n "$_hs" ] && [ -n "$_room" ] && [ -n "$_tok" ] || return 0
  case ${3:-low} in high|critical) ;; *) return 0 ;; esac
  shav_have curl || return 0
  _txt=$(printf 'shav: %s — %s (%s)' "${2:-угроза}" "$1" "${3:-low}")
  _j=$(printf '{"msgtype":"m.text","body":"%s"}' "$(shav_json_str "$_txt")")
  _txn="shav$(date +%s 2>/dev/null || echo 0)"
  curl -fsS -m 10 --retry 1 -o /dev/null -H 'Content-Type: application/json' \
    -X PUT --data "$_j" \
    "${_hs%/}/_matrix/client/r0/rooms/${_room}/send/m.room.message/${_txn}?access_token=${_tok}" 2>/dev/null || :
}
shav_on on_detect shav_plugin_matrix_on_detect
