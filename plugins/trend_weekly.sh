#!/bin/sh
# shav-plugin: name=trend_weekly
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Недельная динамика находок
# shav-plugin: tags=stats,trend
#
# Копит дневные счётчики и после скана пишет
# $SHAV_STATE/reports/trend.txt: последние 7 дней и итог за неделю.
# Показывает, растёт ли число угроз или снижается.
# Настройка: SHAV_PLUGIN_TREND_PATH=<каталог состояния>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_trend_dir() { printf '%s' "${SHAV_PLUGIN_TREND_PATH:-$SHAV_STATE}"; }
shav_plugin_trend_on_stop() {
  _d=$(shav_plugin_trend_dir)
  mkdir -p -- "$_d/state" 2>/dev/null || :
  _day=$(date -u '+%Y-%m-%d' 2>/dev/null || echo '?')
  _f="$_d/state/trend.tsv"
  _th=${2:-0}
  case $_th in ''|*[!0-9]*) _th=0 ;; esac
  if [ -r "$_f" ] && grep -q "^$_day	" "$_f" 2>/dev/null; then
    awk -F'\t' -v d="$_day" -v n="$_th" '
      $1 == d { $2 = $2 + n } { print }' "$_f" > "$_f.tmp" 2>/dev/null \
      && mv -f -- "$_f.tmp" "$_f"
  else
    printf '%s\t%s\n' "$_day" "$_th" >> "$_f" 2>/dev/null || :
  fi
  mkdir -p -- "$_d/reports" 2>/dev/null || :
  {
    printf 'неделя shav — %s\n\n' "$(date -u '+%Y-%m-%d' 2>/dev/null || echo '?')"
    tail -7 "$_f" 2>/dev/null | awk -F'\t' '{ printf "%s: %s находок\n", $1, $2; sum += $2 }
      END { printf "\nвсего за неделю: %d\n", sum+0 }'
  } > "$_d/reports/trend.txt" 2>/dev/null || :
}
shav_on post_scan shav_plugin_trend_on_stop
