#!/bin/sh
# shav-plugin: name=downloads_policy
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Исполняемое в каталоге загрузок
# shav-plugin: tags=policy,downloads
#
# Отмечает исполняемые файлы (.exe, .scr, .msi, .js, .vbs, .hta) в
# ~/Downloads и /tmp: типичный путь доставки. Уровень — medium,
# чтобы такие файлы не терялись среди прочих загрузок.
# Событие scan_file (--progress). Настройка: SHAV_PLUGIN_DOWNLOADS=0.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_downloads_check() {
  [ "${SHAV_PLUGIN_DOWNLOADS:-1}" != 0 ] || return 0
  _f=${1:-}
  [ -f "$_f" ] || return 0
  case $_f in
    "$HOME"/Downloads/*|"$HOME"/Загрузки/*|/tmp/*) ;;
    *) return 0 ;;
  esac
  case ${_f##*/} in
    *.exe|*.EXE|*.scr|*.SCR|*.msi|*.MSI|*.js|*.JS|*.vbs|*.VBS|*.hta|*.HTA|*.jar|*.JAR)
      shav_detect "$_f" "Policy.Executable-Download" "medium" "plugin" \
        "исполняемый файл в каталоге загрузок" ;;
  esac
}
shav_on scan_file shav_plugin_downloads_check
