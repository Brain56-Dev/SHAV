#!/bin/sh
# shav-plugin: name=repeat_offender
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Повторная находка по тому же адресу
# shav-plugin: tags=policy,detect
#
# Помнит пары «угроза + файл» между запусками и отмечает повтор
# находкой Recurring.Threat (low): файл вернулся или его не убрали.
# Реестр: $SHAV_STATE/state/offenders.tsv.
# Настройка: SHAV_PLUGIN_REPEAT=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_repeat_on_detect() {
  [ "${SHAV_PLUGIN_REPEAT:-1}" != 0 ] || return 0
  _d="$SHAV_STATE/state"
  mkdir -p -- "$_d" 2>/dev/null || :
  _f="$_d/offenders.tsv"
  _key=$(printf '%s|%s' "${2:-?}" "$1" | cksum 2>/dev/null | cut -d' ' -f1)
  [ -n "$_key" ] || return 0
  if [ -s "$_f" ] && grep -q "^$_key	" "$_f" 2>/dev/null; then
    shav_detect "$1" "Recurring.Threat" "low" "plugin" "находка повторяется: ${2:-?}"
  else
    printf '%s\t%s\t%s\n' "$_key" "${2:-?}" "$1" >> "$_f" 2>/dev/null || :
  fi
}
shav_on on_detect shav_plugin_repeat_on_detect
