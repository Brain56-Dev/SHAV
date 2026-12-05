#!/bin/sh
# shav-plugin: name=elf_packed_sections
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=ELF с признаками упаковщика
# shav-plugin: tags=heuristic,elf
#
# Смотрит начало ELF больше 64 КБ и ищет подписи упаковщиков
# (UPX, MPRESS, petite, aspack). Упакованный ELF — повод посмотреть вручную.
# Событие scan_file приходит при скане с --progress.
# Настройка: SHAV_PLUGIN_ELF_PACK=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_elfpack_check() {
  [ "${SHAV_PLUGIN_ELF_PACK:-1}" != 0 ] || return 0
  _f=${1:-}
  [ -f "$_f" ] || return 0
  _magic=$(head -c 4 -- "$_f" 2>/dev/null | od -An -tx1 | tr -d ' \n')
  [ "$_magic" = 7f454c46 ] || return 0
  _size=$(wc -c < "$_f" 2>/dev/null || echo 0)
  [ "$_size" -ge 65536 ] 2>/dev/null || return 0
  if head -c 262144 -- "$_f" 2>/dev/null \
     | grep -aqE 'UPX!|\.upx|MPRESS1|\.petite|\.aspack|\.nsp0'; then
    shav_detect "$_f" "Heuristic.ELF-Packed" "medium" "plugin" \
      "ELF с признаками упаковщика"
  fi
}
shav_on scan_file shav_plugin_elfpack_check
