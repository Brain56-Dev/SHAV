#!/bin/sh
# shav-plugin: name=syslog_forward
# shav-plugin: version=1.1
# shav-plugin: api=2
# shav-plugin: description=Находки в syslog
# shav-plugin: tags=log,syslog
#
# Пишет каждую находку в системный журнал через logger -t shav.
# Только если есть /dev/log, и не дольше 3 секунд: без syslogd logger
# блокируется и тормозит скан.
# Настройка: SHAV_PLUGIN_SYSLOG=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_syslog_send() {
  if shav_have timeout; then timeout 3 logger -t shav -p user.warning -- "$1" 2>/dev/null
  else logger -t shav -p user.warning -- "$1" 2>/dev/null; fi
}
shav_plugin_syslog_on_detect() {
  [ "${SHAV_PLUGIN_SYSLOG:-0}" != 0 ] || return 0
  [ -S /dev/log ] || return 0
  shav_have logger || return 0
  shav_plugin_syslog_send "угроза ${3:-low}: ${2:-?} в $1" || :
}
shav_on on_detect shav_plugin_syslog_on_detect
