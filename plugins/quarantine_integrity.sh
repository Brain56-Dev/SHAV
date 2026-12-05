#!/bin/sh
# shav-plugin: name=quarantine_integrity
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Проверка целостности карантина
# shav-plugin: tags=quarantine,audit
#
# После скана сверяет manifest.db с файлами в карантине: пропавшие
# объекты и осиротевшие файлы. Результат — $SHAV_STATE/quarantine/integrity.txt,
# при расхождении создаётся INTEGRITY-FAIL и запись в журнал плагинов.
# Настройка: SHAV_PLUGIN_QINT=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_qint_on_stop() {
  [ "${SHAV_PLUGIN_QINT:-1}" != 0 ] || return 0
  _q="$SHAV_STATE/quarantine"
  _m="$_q/manifest.db"
  [ -r "$_m" ] || return 0
  _miss=0; _orph=0; _rows=0
  while IFS='|' read -r _id _rest; do
    [ -n "$_id" ] || continue
    _rows=$((_rows + 1))
    [ -e "$_q/$_id" ] || _miss=$((_miss + 1))
  done < "$_m"
  for _f in "$_q"/*; do
    [ -f "$_f" ] || continue
    case ${_f##*/} in manifest.db|integrity.txt|INTEGRITY-FAIL|registry.csv) continue ;; esac
    grep -q "^${_f##*/}|" "$_m" 2>/dev/null || _orph=$((_orph + 1))
  done
  _out="$_q/integrity.txt"
  printf 'ts=%s entries=%s missing=%s orphan=%s\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')" \
    "$_rows" "$_miss" "$_orph" > "$_out" 2>/dev/null || :
  if [ "$_miss" -gt 0 ] || [ "$_orph" -gt 0 ]; then
    : > "$_q/INTEGRITY-FAIL" 2>/dev/null || :
    shav_log quarantine "целостность: пропало $_miss, лишних $_orph"
  else
    rm -f -- "$_q/INTEGRITY-FAIL" 2>/dev/null || :
  fi
}
shav_on post_scan shav_plugin_qint_on_stop
