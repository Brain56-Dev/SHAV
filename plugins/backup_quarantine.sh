#!/bin/sh
# shav-plugin: name=backup_quarantine
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Резервная копия перед карантином
# shav-plugin: tags=policy,backup
#
# Перед карантином (находки high/critical) копирует файл в
# $SHAV_STATE/backups/ с меткой времени — чтобы можно было разобраться
# после автоматической обработки. По умолчанию ВЫКЛ: SHAV_PLUGIN_BACKUP=1.
# Настройка: SHAV_PLUGIN_BACKUP_DIR=<каталог>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_backup_on_detect() {
  [ "${SHAV_PLUGIN_BACKUP:-0}" = 1 ] || return 0
  case ${3:-low} in high|critical) ;; *) return 0 ;; esac
  [ -f "$1" ] || return 0
  _d=${SHAV_PLUGIN_BACKUP_DIR:-$SHAV_STATE/backups}
  mkdir -p -- "$_d" 2>/dev/null || :
  _dst="$_d/$(date +%Y%m%d-%H%M%S 2>/dev/null || echo now)-$(basename -- "$1")"
  cp -p -- "$1" "$_dst" 2>/dev/null || :
  shav_log backup "копия перед карантином: $1 -> $_dst"
}
shav_on on_detect shav_plugin_backup_on_detect
