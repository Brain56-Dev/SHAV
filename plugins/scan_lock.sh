#!/bin/sh
# shav-plugin: name=scan_lock
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Защита от параллельных сканов
# shav-plugin: tags=policy,concurrency
#
# Помечает начатый скан каталогом-замком; если замок уже стоит,
# пишет в журнал предупреждение о параллельном скане.
# Замок снимается на post_scan; после аварийного завершения его нужно
# удалить вручную: $SHAV_STATE/state/scan.lock.
# Настройка: SHAV_PLUGIN_LOCK=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_lock_dir() { printf '%s' "$SHAV_STATE/state/scan.lock"; }
shav_plugin_lock_start() {
  [ "${SHAV_PLUGIN_LOCK:-1}" != 0 ] || return 0
  _d=$(shav_plugin_lock_dir)
  mkdir -p -- "$SHAV_STATE/state" 2>/dev/null || :
  if mkdir -- "$_d" 2>/dev/null; then
    printf '%s\n' "$$" > "$_d/pid" 2>/dev/null || :
  else
    _o=$(cat -- "$_d/pid" 2>/dev/null || echo '?')
    shav_log scan_lock "скан уже идёт (pid $_o), этот запуск: $$"
  fi
}
shav_plugin_lock_stop() {
  [ "${SHAV_PLUGIN_LOCK:-1}" != 0 ] || return 0
  rm -rf -- "$(shav_plugin_lock_dir)" 2>/dev/null || :
}
shav_on scan_start shav_plugin_lock_start
shav_on post_scan shav_plugin_lock_stop
