#!/bin/sh
# shav-plugin: name=stale_scan_warn
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Напоминание о давно не бывшем скане
# shav-plugin: tags=policy,monitoring
#
# При запуске смотрит время последнего скана (last_scan.summary) и,
# если он старше N дней, пишет предупреждение в журнал и в stderr.
# Помогает не забыть про регулярные проверки.
# Настройка: SHAV_PLUGIN_STALE_DAYS=7, SHAV_PLUGIN_STALE=0.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_stale_on_init() {
  [ "${SHAV_PLUGIN_STALE:-1}" != 0 ] || return 0
  _days=${SHAV_PLUGIN_STALE_DAYS:-7}
  case $_days in ''|*[!0-9]*) _days=7 ;; esac
  _p="$SHAV_STATE/last_scan.summary"
  [ -f "$_p" ] || return 0
  _now=$(date +%s 2>/dev/null || echo 0)
  _mtime=$(date -r "$_p" +%s 2>/dev/null || echo 0)
  [ "$_mtime" -gt 0 ] 2>/dev/null || return 0
  _age=$(( (_now - _mtime) / 86400 ))
  [ "$_age" -ge "$_days" ] 2>/dev/null || return 0
  shav_log stale "последний скан был $_age дн. назад"
  [ -t 2 ] && printf '[shav] последний скан был %s дн. назад\n' "$_age" >&2 || :
}
shav_on init shav_plugin_stale_on_init
