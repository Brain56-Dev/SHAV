#!/bin/sh
# shav-plugin: name=dangerous_shebang
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Интерпретатор вне стандартных каталогов
# shav-plugin: tags=heuristic,script
#
# Скрипт с shebang, который ссылается на интерпретатор вне
# /bin, /usr/bin, /usr/local/bin, /usr/bin/env или на несуществующий путь
# (#!/tmp/x, #!/home/user/bin/sh). Так запускают свои «обёртки», но и
# закладки тоже. Тип скрипта ядро не проверяет.
# Событие scan_file (--progress). Настройка: SHAV_PLUGIN_SHEBANG=0.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_shebang_check() {
  [ "${SHAV_PLUGIN_SHEBANG:-1}" != 0 ] || return 0
  _f=${1:-}
  [ -f "$_f" ] || return 0
  _line=$(head -c 256 -- "$_f" 2>/dev/null | head -1)
  case $_line in '#!'*) ;; *) return 0 ;; esac
  _interp=${_line#\#!}
  _interp=${_interp%% *}
  [ -n "$_interp" ] || return 0
  [ "$_interp" = /usr/bin/env ] && return 0
  case $_interp in
    /bin/*|/usr/bin/*|/usr/local/bin/*) return 0 ;;
  esac
  if [ -e "$_interp" ]; then
    _why="интерпретатор вне стандартных каталогов: $_interp"
  else
    _why="интерпретатор отсутствует: $_interp"
  fi
  shav_detect "$_f" "Heuristic.Shebang-Anomaly" "medium" "plugin" "$_why"
}
shav_on scan_file shav_plugin_shebang_check
