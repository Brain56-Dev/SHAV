#!/bin/sh
# shav-plugin: name=elf_tmp_heuristic
# shav-plugin: version=1.1
# shav-plugin: api=2
# shav-plugin: description=ELF крупнее 10 МБ во временном каталоге
# shav-plugin: tags=heuristic,elf
#
# Пример эвристики на событии scan_file: если ядро сообщило о файле,
# плагин сам смотрит размер и магию. ELF больше 10 МБ в /tmp или /var/tmp —
# подозрительно (дроппер, распакованный во временный каталог).
# Событие scan_file приходит при скане с --progress.
# Настройка: SHAV_PLUGIN_ELF_TMP_MB=<МБ> меняет порог.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_elftmp_check() {
  _f=${1:-}
  case $_f in /tmp/*|/var/tmp/*) ;; *) return 0 ;; esac
  [ -f "$_f" ] || return 0
  _mb=${SHAV_PLUGIN_ELF_TMP_MB:-10}
  case $_mb in ''|*[!0-9]*) _mb=10 ;; esac
  _size=$(wc -c < "$_f" 2>/dev/null) || return 0
  [ "$_size" -ge $((_mb * 1024 * 1024)) ] || return 0
  if head -c 4 -- "$_f" 2>/dev/null | od -An -tx1 | grep -qi '7f 45 4c 46'; then
    shav_detect "$_f" "Heuristic.ELF-in-TMP" "low" "plugin" \
      "ELF больше ${_mb} МБ во временном каталоге"
  fi
  return 0
}

shav_on scan_file shav_plugin_elftmp_check
