#!/bin/sh
# shav-plugin: name=alert_dedup_window
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Окно дедупликации уведомлений
# shav-plugin: tags=notify,policy
#
# Не повторяет уведомление о том же имени угрозы в том же каталоге
# чаще, чем раз в N минут (по умолчанию 30). Состояние — маленькие
# файлы в $SHAV_STATE/state/dedup.
# Настройка: SHAV_PLUGIN_DEDUP_MIN=<минут>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_dedupwin_on_detect() {
  _win=${SHAV_PLUGIN_DEDUP_MIN:-30}
  case $_win in ''|*[!0-9]*) _win=30 ;; esac
  _d="$SHAV_STATE/state/dedup"
  mkdir -p -- "$_d" 2>/dev/null || :
  _key=$(printf '%s|%s' "${1%/*}" "${2:-?}" | cksum 2>/dev/null | cut -d' ' -f1)
  [ -n "$_key" ] || return 0
  _now=$(date +%s 2>/dev/null || echo 0)
  _last=0
  [ -s "$_d/$_key" ] && _last=$(cat -- "$_d/$_key" 2>/dev/null || echo 0)
  case $_last in ''|*[!0-9]*) _last=0 ;; esac
  [ $((_now - _last)) -lt $((_win * 60)) ] 2>/dev/null && return 0
  printf '%s\n' "$_now" > "$_d/$_key" 2>/dev/null || :
  shav_notify 1 "shav: ${2:-угроза} в $1"
}
shav_on on_detect shav_plugin_dedupwin_on_detect
