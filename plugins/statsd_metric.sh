#!/bin/sh
# shav-plugin: name=statsd_metric
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Метрики в StatsD
# shav-plugin: tags=metrics,statsd
#
# Отправляет счётчики shav.scanned и shav.threats по UDP в StatsD
# (Graphite, Telegraf, Datadog-agent). По умолчанию ВЫКЛ.
# Включение: SHAV_STATSD=1; адрес: SHAV_STATSD_HOST, SHAV_STATSD_PORT.
# Требует nc с поддержкой -u.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_statsd_on_stop() {
  [ "${SHAV_STATSD:-0}" = 1 ] || return 0
  shav_have nc || return 0
  _h=${SHAV_STATSD_HOST:-127.0.0.1}
  _p=${SHAV_STATSD_PORT:-8125}
  printf 'shav.scanned:%s|c\nshav.threats:%s|c\n' "${1:-0}" "${2:-0}" \
    | nc -u -w 1 "$_h" "$_p" >/dev/null 2>&1 || :
}
shav_on post_scan shav_plugin_statsd_on_stop
