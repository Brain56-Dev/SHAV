#!/bin/sh
# shav-plugin: name=healthcheck_ping
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Пинг healthchecks.io после скана
# shav-plugin: tags=monitoring,healthcheck
#
# Сообщает внешнему сервису (healthchecks.io, cronitor, свой URL), что
# скан прошёл: GET на адрес. По умолчанию пингует только чистый скан
# (SHAV_HC_ONLY_CLEAN=0 — пинговать всегда).
# Настройка: SHAV_HC_URL=<адрес>; без него молчит.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_hc_on_stop() {
  _u=${SHAV_HC_URL:-}
  [ -n "$_u" ] || return 0
  shav_have curl || return 0
  if [ "${SHAV_HC_ONLY_CLEAN:-1}" = 1 ]; then
    _th=${2:-0}; case $_th in ''|*[!0-9]*) _th=0 ;; esac
    [ "$_th" -gt 0 ] && return 0
  fi
  curl -fsS -m 10 --retry 1 -o /dev/null "$_u" 2>/dev/null || :
}
shav_on post_scan shav_plugin_hc_on_stop
