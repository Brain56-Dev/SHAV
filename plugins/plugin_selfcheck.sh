#!/bin/sh
# shav-plugin: name=plugin_selfcheck
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Самопроверка API при загрузке
# shav-plugin: tags=dev,diagnostics
#
# При init проверяет наличие хелперов API 2 и пишет результат в
# $SHAV_STATE/logs/plugins.log. Поломка хелперов после обновления shav
# видна сразу, а не в момент первой находки.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_selfcheck_init() {
  _miss=""
  for _h in shav_on shav_emit shav_detect shav_log shav_cfg shav_have shav_notify shav_json_str; do
    command -v "$_h" >/dev/null 2>&1 || _miss="$_miss $_h"
  done
  if [ -n "$_miss" ]; then
    shav_log selfcheck "API $SHAV_API: нет хелперов:$_miss"
  else
    shav_log selfcheck "API $SHAV_API: хелперы на месте, плагинов загружено: ${SHAV_PLUGIN_COUNT:-?}"
  fi
}
shav_on init shav_plugin_selfcheck_init
