#!/bin/sh
# shav-plugin: name=script_obfuscation
# shav-plugin: version=1.1
# shav-plugin: api=2
# shav-plugin: description=Скрипт, качающий и запускающий код
# shav-plugin: tags=heuristic,script
#
# Скрипт с shebang, где скачанное или раскодированное сразу уходит в
# оболочку: curl/wget ... | sh, base64 -d ... | sh. Базовая base64-строка
# сама по себе ловится ядром (Heuristic.Script-Base64); здесь — именно
# «скачал-и-запустил», чего ядро не проверяет.
# Событие scan_file (--progress). Настройка: SHAV_PLUGIN_SCRIPTOBF=0.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_scriptobf_check() {
  [ "${SHAV_PLUGIN_SCRIPTOBF:-1}" != 0 ] || return 0
  _f=${1:-}
  [ -f "$_f" ] || return 0
  head -c 2 -- "$_f" 2>/dev/null | grep -q '#!' || return 0
  _size=$(wc -c < "$_f" 2>/dev/null || echo 0)
  [ "$_size" -le 2097152 ] 2>/dev/null || return 0
  if grep -aqE '(curl|wget)[^|]*\|[[:space:]]*(sudo[[:space:]]+)?(sh|bash)|base64[[:space:]]+(-d|--decode)[^|]*\|[[:space:]]*(sh|bash)' \
       "$_f" 2>/dev/null; then
    shav_detect "$_f" "Heuristic.Curl-Pipe-Script" "medium" "plugin" \
      "скрипт скачивает и сразу запускает код"
  fi
}
shav_on scan_file shav_plugin_scriptobf_check
