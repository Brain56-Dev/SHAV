#!/bin/sh
# shav-plugin: name=prometheus_metrics
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Метрики Prometheus
# shav-plugin: tags=metrics,prometheus
#
# Копит суммарные счётчики и пишет $SHAV_STATE/metrics/shav.prom
# в формате textfile collector (node_exporter):
# shav_scanned_total, shav_threats_total.
# Настройка: SHAV_PLUGIN_PROM_PATH=<файл>.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_prom_on_stop() {
  _d="$SHAV_STATE/state"; mkdir -p -- "$_d" 2>/dev/null || :
  _f="$_d/prom.tsv"
  _sc=${1:-0}; case $_sc in ''|*[!0-9]*) _sc=0 ;; esac
  _th=${2:-0}; case $_th in ''|*[!0-9]*) _th=0 ;; esac
  _tsc=0; _tth=0
  if [ -r "$_f" ]; then
    _tsc=$(awk '{s += $1} END{print s+0}' "$_f" 2>/dev/null || echo 0)
    _tth=$(awk '{s += $2} END{print s+0}' "$_f" 2>/dev/null || echo 0)
  fi
  case $_tsc in ''|*[!0-9]*) _tsc=0 ;; esac
  case $_tth in ''|*[!0-9]*) _tth=0 ;; esac
  _nsc=$((_tsc + _sc)); _nth=$((_tth + _th))
  printf '%s %s\n' "$_nsc" "$_nth" > "$_f" 2>/dev/null || :
  _p=${SHAV_PLUGIN_PROM_PATH:-$SHAV_STATE/metrics/shav.prom}
  mkdir -p -- "${_p%/*}" 2>/dev/null || :
  {
    printf '# HELP shav_scanned_total Файлов проверено суммарно\n'
    printf '# TYPE shav_scanned_total counter\n'
    printf 'shav_scanned_total %s\n' "$_nsc"
    printf '# HELP shav_threats_total Находок суммарно\n'
    printf '# TYPE shav_threats_total counter\n'
    printf 'shav_threats_total %s\n' "$_nth"
  } > "$_p" 2>/dev/null || :
}
shav_on post_scan shav_plugin_prom_on_stop
