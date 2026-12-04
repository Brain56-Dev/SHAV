#!/usr/bin/env bash
# Плагин: журнал сканирований. Пишет итог каждого запуска в var/scan_history.log.
# Плагины POSIX-совместимы: без bash-массивов и [[ ]].

shav_plugin_scanlog_post() {
  printf '%s scanned=%s threats=%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" "$2" \
    >> "${SHAV_STATE}/scan_history.log"
}

shav_on post_scan shav_plugin_scanlog_post
