#!/bin/sh
# shav-plugin: name=world_writable_etc
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Конфиг в /etc доступен на запись всем
# shav-plugin: tags=policy,permissions
#
# Файл в /etc с правом записи для остальных (o+w) — путь к подмене
# конфигурации без root. Отдаёт находку high.
# Событие scan_file (--progress). Настройка: SHAV_PLUGIN_WW_ETC=0.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_wwetc_check() {
  [ "${SHAV_PLUGIN_WW_ETC:-1}" != 0 ] || return 0
  _f=${1:-}
  case $_f in /etc/*) ;; *) return 0 ;; esac
  [ -f "$_f" ] || return 0
  find "$_f" -maxdepth 0 -perm -o+w 2>/dev/null | grep -q . || return 0
  shav_detect "$_f" "Policy.World-Writable-Config" "high" "plugin" \
    "файл в /etc доступен на запись всем"
}
shav_on scan_file shav_plugin_wwetc_check
