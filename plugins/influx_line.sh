#!/bin/sh
# shav-plugin: name=influx_line
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Метрики в InfluxDB line protocol
# shav-plugin: tags=metrics,influxdb
#
# Пишет строку line protocol: shav,host=... scanned=N,threats=M <время>.
# Без URL — в файл $SHAV_STATE/metrics/influx.lp (его забирает telegraf).
# С SHAV_INFLUX_URL — POST туда (bucket/database в URL).
# Настройка: SHAV_PLUGIN_INFLUX=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_influx_on_stop() {
  [ "${SHAV_PLUGIN_INFLUX:-1}" != 0 ] || return 0
  _h=$(hostname 2>/dev/null || echo localhost)
  _line="shav,host=$_h scanned=${1:-0}i,threats=${2:-0}i $(date +%s 2>/dev/null || echo 0)"
  _url=${SHAV_INFLUX_URL:-}
  if [ -n "$_url" ] && shav_have curl; then
    printf '%s\n' "$_line" | curl -fsS -m 10 -o /dev/null --data-binary @- "$_url" 2>/dev/null || :
  else
    _p=${SHAV_PLUGIN_INFLUX_PATH:-$SHAV_STATE/metrics/influx.lp}
    mkdir -p -- "${_p%/*}" 2>/dev/null || :
    printf '%s\n' "$_line" >> "$_p" 2>/dev/null || :
  fi
}
shav_on post_scan shav_plugin_influx_on_stop
