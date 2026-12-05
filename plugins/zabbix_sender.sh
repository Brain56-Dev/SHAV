#!/bin/sh
# shav-plugin: name=zabbix_sender
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Данные в Zabbix
# shav-plugin: tags=monitoring,zabbix
#
# Отправляет zabbix_sender значения shav.threats и shav.scanned.
# Нужны SHAV_ZABBIX_SERVER и SHAV_ZABBIX_HOSTNAME; без них молчит.
# Требует утилиту zabbix_sender.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_zabbix_on_stop() {
  _srv=${SHAV_ZABBIX_SERVER:-}
  _host=${SHAV_ZABBIX_HOSTNAME:-$(hostname 2>/dev/null || echo localhost)}
  [ -n "$_srv" ] || return 0
  shav_have zabbix_sender || return 0
  zabbix_sender -z "$_srv" -s "$_host" -k shav.threats -o "${2:-0}" >/dev/null 2>&1 || :
  zabbix_sender -z "$_srv" -s "$_host" -k shav.scanned -o "${1:-0}" >/dev/null 2>&1 || :
}
shav_on post_scan shav_plugin_zabbix_on_stop
