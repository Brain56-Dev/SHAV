#!/usr/bin/env bash
# Плагин (пример эвристики): ELF-файл крупнее 10 МБ в /tmp или /var/tmp — подозрение.
# Хук scan_file: связка вызывает его уже после проверки файла ядром скана,
# поэтому путь приходит аргументом ($1), размер и магию плагин смотрит сам.

shav_plugin_elftmp_check() {
  f="$1"
  case "$f" in /tmp/*|/var/tmp/*) ;; *) return 0 ;; esac
  size=$(wc -c < "$f" 2>/dev/null) || return 0
  [ "$size" -ge $((10*1024*1024)) ] || return 0
  if head -c 4 -- "$f" 2>/dev/null | od -An -tx1 | grep -qi '7f 45 4c 46'; then
    shav_detect "$f" "Heuristic.ELF-in-TMP" "low" "plugin" "ELF >10 МБ во временном каталоге"
  fi
  return 0
}

shav_on scan_file shav_plugin_elftmp_check
