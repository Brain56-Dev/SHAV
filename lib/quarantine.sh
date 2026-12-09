# quarantine.sh — карантин shav 6.0-alpha: связующая sh-логика, ядрам не свойственна.
# Протокол связки: quarantine_add печатает "QMOV\t<файл>\t<id>" в stdout (попадает
# в отчёт), сообщения — в stderr; list печатает "QITEM\t<id>\t<оригинал>\t<имя>\t<когда>"
# (TUI разбирает строки QITEM).
QU_DIR=${QU_DIR:-"${SHAV_STATE:?}/quarantine"}
QU_MANIFEST="$QU_DIR/manifest.db"

# qu_parse «id|оригинал|угроза|когда» -> qid/qorig/qsig/qwhen.
# Оригинал может содержать "|", поэтому поля справа отрезаются от конца строки.
qu_parse() {
  qrow=$1
  qid=${qrow%%|*}
  qrest=${qrow#*|}
  [ "$qrest" != "$qrow" ] || { qorig=""; qsig=""; qwhen=""; return 1; }
  qwhen=${qrest##*|}
  qrest=${qrest%|*}
  qsig=${qrest##*|}
  qorig=${qrest%|*}
  return 0
}

quarantine_add() { # <файл> <имя угрозы>
  f=$1; sig=${2:-unknown}
  mkdir -p -- "$QU_DIR" 2>/dev/null || :
  id=$(date +%s)-$(basename -- "$f" | tr -d '\n' | tr -c 'A-Za-z0-9._-' '_')
  while [ -e "$QU_DIR/$id" ]; do id="${id}x"; done
  if ! mv -- "$f" "$QU_DIR/$id" 2>/dev/null; then
    printf 'shav: не удалось поместить в карантин: %s\n' "$f" >&2
    return 1
  fi
  chmod 000 "$QU_DIR/$id" 2>/dev/null || :
  printf '%s|%s|%s|%s\n' "$id" "$f" "$sig" "$(date '+%Y-%m-%d %H:%M:%S')" >> "$QU_MANIFEST"
  printf 'карантин: %s → %s\n' "$f" "$id" >&2
  printf 'QMOV\t%s\t%s\n' "$f" "$id"
}

cmd_quarantine() {
  sub=${1:-list}
  case $sub in
    list)
      if [ -r "$QU_MANIFEST" ] && grep -q . "$QU_MANIFEST"; then
        while IFS= read -r row; do
          [ -n "$row" ] || continue
          qu_parse "$row" || continue
          printf 'QITEM\t%s\t%s\t%s\t%s\n' "$qid" "$qorig" "$qsig" "$qwhen"
        done < "$QU_MANIFEST"
      else
        echo "карантин пуст"
      fi
      ;;
    restore)
      id=${2:-}
      [ -n "$id" ] || { echo "shav: quarantine restore: укажи id" >&2; return 2; }
      [ -r "$QU_MANIFEST" ] || { echo "shav: карантин пуст" >&2; return 1; }
      orig=""
      while IFS= read -r row; do
        qu_parse "$row" || continue
        [ "$qid" = "$id" ] || continue
        orig=$qorig
        break
      done < "$QU_MANIFEST"
      [ -n "$orig" ] || { echo "shav: не найдено в карантине: $id" >&2; return 1; }
      mkdir -p -- "$(dirname -- "$orig")" 2>/dev/null || :
      dst=$orig; n=0
      while [ -e "$dst" ]; do n=$((n+1)); dst="$orig.restored$n"; done
      chmod 600 "$QU_DIR/$id" 2>/dev/null || :
      if mv -- "$QU_DIR/$id" "$dst"; then
        awk -F'|' -v i="$id" '$1 != i' "$QU_MANIFEST" > "$QU_MANIFEST.tmp" && mv -- "$QU_MANIFEST.tmp" "$QU_MANIFEST"
        echo "возвращено из карантина: $dst"
        return 0
      fi
      echo "shav: не удалось вернуть: $orig" >&2
      return 1
      ;;
    purge)
      rm -rf -- "$QU_DIR"
      echo "карантин очищен"
      ;;
    *)
      echo "shav: quarantine: list | restore <id> | purge" >&2
      return 2 ;;
  esac
}
