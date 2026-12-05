#!/bin/sh
# shav-plugin: name=audit_trail
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Аудит запусков: начало и конец скана
# shav-plugin: tags=audit,log
#
# Пишет в $SHAV_STATE/logs/audit.log строки start/stop с путём,
# pid, числом проверенных файлов и находок.
# Настройка: SHAV_PLUGIN_AUDIT_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_audit_path() { printf '%s' "${SHAV_PLUGIN_AUDIT_PATH:-$SHAV_STATE/logs/audit.log}"; }
shav_plugin_audit_on_start() {
  _p=$(shav_plugin_audit_path)
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  printf '%s start path=%s pid=%s\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" "${1:-?}" "$$" >> "$_p" 2>/dev/null || :
}
shav_plugin_audit_on_stop() {
  _p=$(shav_plugin_audit_path)
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  printf '%s stop scanned=%s threats=%s pid=%s\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" "${1:-0}" "${2:-0}" "$$" >> "$_p" 2>/dev/null || :
}
shav_on scan_start shav_plugin_audit_on_start
shav_on post_scan shav_plugin_audit_on_stop
