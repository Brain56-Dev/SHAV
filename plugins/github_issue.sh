#!/bin/sh
# shav-plugin: name=github_issue
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Issue в GitHub на critical
# shav-plugin: tags=integration,github
#
# Создаёт issue в репозитории при первой критической находке за скан.
# По умолчанию ВЫКЛ: включение — SHAV_GITHUB_ISSUES=1.
# Нужны SHAV_GITHUB_TOKEN (repo) и SHAV_GITHUB_REPO (owner/name)
# или ключи github_token/github_repo в conf. Требует curl.
# Предохранитель: не больше одного issue за запуск.
# Плагин API 2: docs/PLUGINS.md, wiki «Plugin-API».

shav_plugin_github_token() { printf '%s' "${SHAV_GITHUB_TOKEN:-$(shav_cfg github_token '')}"; }
shav_plugin_github_repo() { printf '%s' "${SHAV_GITHUB_REPO:-$(shav_cfg github_repo '')}"; }
shav_plugin_github_on_detect() {
  [ "${SHAV_GITHUB_ISSUES:-0}" = 1 ] || return 0
  [ "${3:-low}" = critical ] || return 0
  _tok=$(shav_plugin_github_token); _repo=$(shav_plugin_github_repo)
  [ -n "$_tok" ] && [ -n "$_repo" ] || return 0
  shav_have curl || return 0
  _guard="$SHAV_STATE/state/github_issue_sent"
  [ -e "$_guard" ] && return 0
  mkdir -p -- "$SHAV_STATE/state" 2>/dev/null || :
  : > "$_guard" 2>/dev/null || :
  _title=$(printf 'shav: критическая находка %s' "${2:-угроза}")
  _body=$(printf 'Файл: %s\nУгроза: %s\nТип: %s\nОпасность: %s\nВремя: %s' \
    "$1" "${2:-}" "${4:-}" "${3:-}" "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo '-')")
  _j=$(printf '{"title":"%s","body":"%s"}' \
    "$(shav_json_str "$_title")" "$(shav_json_str "$_body")")
  curl -fsS -m 10 --retry 1 -o /dev/null \
    -H "Authorization: Bearer $_tok" -H 'Accept: application/vnd.github+json' \
    -H 'Content-Type: application/json' -X POST --data "$_j" \
    "https://api.github.com/repos/$_repo/issues" 2>/dev/null || :
}
shav_plugin_github_reset() { rm -f -- "$SHAV_STATE/state/github_issue_sent" 2>/dev/null || :; }
shav_on scan_start shav_plugin_github_reset
shav_on on_detect shav_plugin_github_on_detect
