#!/bin/sh
# shav-plugin: name=severity_escalation
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Вспышка критических находок
# shav-plugin: tags=policy,detect
#
# Если за один скан накопилось N критических находок (по умолчанию 3),
# добавляет свою находку Cluster.Multiple-Critical к каталогу N-й.
# Помогает заметить «россыпь» угроз, а не отдельные файлы.
# Настройка: SHAV_PLUGIN_ESCALATE=<N>, 0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_escalate_reset() {
  mkdir -p -- "$SHAV_STATE/state" 2>/dev/null || :
  : > "$SHAV_STATE/state/critical_count" 2>/dev/null || :
}
shav_plugin_escalate_on_detect() {
  _max=${SHAV_PLUGIN_ESCALATE:-3}
  case $_max in ''|0|*[!0-9]*) return 0 ;; esac
  [ "${3:-low}" = critical ] || return 0
  _f="$SHAV_STATE/state/critical_count"
  mkdir -p -- "$SHAV_STATE/state" 2>/dev/null || :
  _n=$(cat -- "$_f" 2>/dev/null || echo 0)
  case $_n in ''|*[!0-9]*) _n=0 ;; esac
  _n=$((_n + 1))
  printf '%s\n' "$_n" > "$_f" 2>/dev/null || :
  [ "$_n" = "$_max" ] || return 0
  shav_detect "${1%/*}" "Cluster.Multiple-Critical" "critical" "plugin" \
    "критических находок подряд: $_n"
}
shav_on scan_start shav_plugin_escalate_reset
shav_on on_detect shav_plugin_escalate_on_detect
