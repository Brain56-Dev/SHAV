#!/bin/sh
# shav-plugin: name=hidden_elf
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Скрытый ELF (имя с точки)
# shav-plugin: tags=heuristic,elf
#
# Исполняемый ELF, имя которого начинается с точки: в домашнем каталоге
# так прячут дропперы. Проверяются только скрытые файлы, магия ELF.
# Событие scan_file (--progress). Настройка: SHAV_PLUGIN_HIDDEN_ELF=0.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_hidden_elf_check() {
  [ "${SHAV_PLUGIN_HIDDEN_ELF:-1}" != 0 ] || return 0
  _f=${1:-}
  [ -f "$_f" ] || return 0
  case ${_f##*/} in .?*) ;; *) return 0 ;; esac
  _magic=$(head -c 4 -- "$_f" 2>/dev/null | od -An -tx1 | tr -d ' \n')
  [ "$_magic" = 7f454c46 ] || return 0
  shav_detect "$_f" "Heuristic.Hidden-ELF" "medium" "plugin" "ELF со скрытым именем"
}
shav_on scan_file shav_plugin_hidden_elf_check
