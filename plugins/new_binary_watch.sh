#!/bin/sh
# shav-plugin: name=new_binary_watch
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Новый исполняемый файл в системе
# shav-plugin: tags=policy,detect,hash
#
# Считает sha256 новых ELF (до 32 МБ) и, если такой файл встретился
# впервые, отмечает его находкой New.Binary (low). Реестр —
# $SHAV_STATE/state/binaries.txt. Полезно для наблюдения за появлением
# новых бинарников. Событие scan_file (--progress).
# Настройка: SHAV_PLUGIN_NEWBIN=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_newbin_check() {
  [ "${SHAV_PLUGIN_NEWBIN:-1}" != 0 ] || return 0
  _f=${1:-}
  [ -f "$_f" ] || return 0
  _magic=$(head -c 4 -- "$_f" 2>/dev/null | od -An -tx1 | tr -d ' \n')
  [ "$_magic" = 7f454c46 ] || return 0
  _size=$(wc -c < "$_f" 2>/dev/null || echo 0)
  [ "$_size" -le 33554432 ] 2>/dev/null || return 0
  shav_have sha256sum || return 0
  _h=$(sha256sum -- "$_f" 2>/dev/null | cut -d' ' -f1)
  [ -n "$_h" ] || return 0
  _d="$SHAV_STATE/state"; mkdir -p -- "$_d" 2>/dev/null || :
  _reg="$_d/binaries.txt"
  grep -qxF -- "$_h" "$_reg" 2>/dev/null && return 0
  printf '%s\n' "$_h" >> "$_reg" 2>/dev/null || :
  shav_detect "$_f" "New.Binary" "low" "plugin" "новый ELF: $_h"
}
shav_on scan_file shav_plugin_newbin_check
