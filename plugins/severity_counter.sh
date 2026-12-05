#!/bin/sh
# shav-plugin: name=severity_counter
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Накопительные счётчики по опасности
# shav-plugin: tags=stats,counter
#
# Хранит количество находок по severity в $SHAV_STATE/state/severity.tsv
# (low/medium/high/critical) — основа для графиков и порогов.
# Настройка: SHAV_PLUGIN_SEV_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_sev_path() { printf '%s' "${SHAV_PLUGIN_SEV_PATH:-$SHAV_STATE/state/severity.tsv}"; }
shav_plugin_sev_on_detect() {
  _p=$(shav_plugin_sev_path)
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  _k=${3:-low}
  if [ -r "$_p" ]; then
    awk -F'\t' -v k="$_k" '{ if ($1 == k) { print $1 "\t" ($2 + 1); seen = 1 } else print }
      END { if (!seen) print k "\t1" }' "$_p" > "$_p.tmp" 2>/dev/null \
      && mv -f -- "$_p.tmp" "$_p" || :
  else
    printf '%s\t1\n' "$_k" > "$_p" 2>/dev/null || :
  fi
}
shav_on on_detect shav_plugin_sev_on_detect
