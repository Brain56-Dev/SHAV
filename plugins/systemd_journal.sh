#!/bin/sh
# shav-plugin: name=systemd_journal
# shav-plugin: version=1.1
# shav-plugin: api=2
# shav-plugin: description=Находки в systemd-journal
# shav-plugin: tags=log,journal
#
# Пишет находки в журнал systemd через systemd-cat -t shav.
# Только если есть сокет журнала, и не дольше 3 секунд: без journald
# systemd-cat блокируется и тормозит скан.
# Настройка: SHAV_PLUGIN_JOURNAL=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_journal_cat() {
  if shav_have timeout; then timeout 3 systemd-cat -t shav -p warning 2>/dev/null
  else systemd-cat -t shav -p warning 2>/dev/null; fi
}
shav_plugin_journal_on_detect() {
  [ "${SHAV_PLUGIN_JOURNAL:-0}" != 0 ] || return 0
  [ -S /run/systemd/journal/socket ] || return 0
  shav_have systemd-cat || return 0
  printf 'угроза: %s в %s (%s)\n' "${2:-?}" "$1" "${3:-low}" \
    | shav_plugin_journal_cat || :
}
shav_on on_detect shav_plugin_journal_on_detect
