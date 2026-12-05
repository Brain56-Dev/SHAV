#!/bin/sh
# shav-plugin: name=notify_desktop
# shav-plugin: version=1.2
# shav-plugin: api=2
# shav-plugin: description=Уведомление рабочего стола на high/critical
# shav-plugin: tags=notify,desktop
#
# Вызывает notify-send для находок high и critical.
# Перед первым вызовом проверяет, что в сессии есть служба уведомлений
# org.freedesktop.Notifications (результат кешируется в state/dbus), иначе
# notify-send блокируется на пустом рабочем столе (WSL, сервер, контейнер).
# Настройка: SHAV_PLUGIN_DESKTOP=0 выключает.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_desktop_ready() {
  _cache="$SHAV_STATE/state/desktop_ready"
  if [ -r "$_cache" ]; then
    [ "$(cat -- "$_cache" 2>/dev/null)" = 1 ]
    return $?
  fi
  mkdir -p -- "$SHAV_STATE/state" 2>/dev/null || :
  if [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ] && shav_have dbus-send && shav_have timeout \
     && timeout 2 dbus-send --session --dest=org.freedesktop.DBus --type=method_call \
          --print-reply / org.freedesktop.DBus.ListNames 2>/dev/null \
        | grep -q 'org.freedesktop.Notifications'; then
    printf '1\n' > "$_cache" 2>/dev/null || :
    return 0
  fi
  printf '0\n' > "$_cache" 2>/dev/null || :
  return 1
}

shav_plugin_desktop_on_detect() {
  [ "${SHAV_PLUGIN_DESKTOP:-1}" != 0 ] || return 0
  case ${3:-low} in high|critical) ;; *) return 0 ;; esac
  shav_have notify-send || return 0
  shav_plugin_desktop_ready || return 0
  if shav_have timeout; then
    timeout 3 notify-send -u critical -a shav "$(basename -- "$1"): ${2:-угроза}" "$1" \
      >/dev/null 2>&1 || :
  else
    notify-send -u critical -a shav "$(basename -- "$1"): ${2:-угроза}" "$1" \
      >/dev/null 2>&1 || :
  fi
}
shav_on on_detect shav_plugin_desktop_on_detect
