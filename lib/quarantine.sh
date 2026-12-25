# quarantine.sh — карантин shav 6.1: связующая sh-логика, ядрам не свойственна.
# Протокол связки: quarantine_add печатает "QMOV\t<файл>\t<id>" в stdout (попадает
# в отчёт), сообщения — в stderr; list печатает "QITEM\t<id>\t<оригинал>\t<имя>\t<когда>"
# (TUI разбирает строки QITEM).
QU_DIR=${QU_DIR:-"${SHAV_STATE:?}/quarantine"}
QU_MANIFEST="$QU_DIR/manifest.db"

# qu_parse «id|оригинал|угроза|когда[|sha256]» -> qid/qorig/qsig/qwhen[/qhash].
# Оригинал может содержать "|", поэтому поля справа отрезаются от конца строки.
# Хэшем считается только ровно 64 hex-символа: старый 4-польный манифест
# заканчивается датой («2026-12-10 …»), и две hex-цифры в начале не повод
# принять дату за sha256 (#100).
qu_parse() {
  qrow=$1
  qid=${qrow%%|*}
  qrest=${qrow#*|}
  [ "$qrest" != "$qrow" ] || { qorig=""; qsig=""; qwhen=""; qhash=""; return 1; }
  qhash=""
  _tail=${qrest##*|}
  case $_tail in
    [0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]*)
      # кандидат — только если это ровно 64 hex-символа (страховка от даты)
      case ${#_tail} in
        64) case $_tail in *[!0-9a-f]*) ;; *) qhash=$_tail; qrest=${qrest%|*} ;; esac ;;
      esac ;;
  esac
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
  # #52: контроль свободного места перед перемещением — исходник не теряем
  _sz=0
  if [ -f "$f" ]; then _sz=$(wc -c < "$f" 2>/dev/null | tr -d ' ' || echo 0); fi
  _free=$(df -Pk "${QU_DIR:-.}" 2>/dev/null | awk 'NR==2{print $4*1024}')
  if [ -n "$_free" ] && [ "${_free:-0}" -lt "${_sz:-1}" ] 2>/dev/null; then
    printf 'shav: мало места в карантине (%s байт свободно, нужно %s) — файл не перемещён: %s\n' \
      "$_free" "$_sz" "$f" >&2
    return 1
  fi
  if ! mv -- "$f" "$QU_DIR/$id" 2>/dev/null; then
    printf 'shav: не удалось поместить в карантин: %s\n' "$f" >&2
    return 1
  fi
  # #49: sha256 считаем ДО chmod 000 (после — файл не читается)
  _hash=""
  if command -v sha256sum >/dev/null 2>&1; then
    _hash=$(sha256sum "$QU_DIR/$id" 2>/dev/null | awk '{print $1}' || true)
  fi
  chmod 000 "$QU_DIR/$id" 2>/dev/null || :
  printf '%s|%s|%s|%s|%s\n' "$id" "$f" "$sig" "$(date '+%Y-%m-%d %H:%M:%S')" "$_hash" >> "$QU_MANIFEST"
  printf 'карантин: %s → %s\n' "$f" "$id" >&2
  printf 'QMOV\t%s\t%s\n' "$f" "$id"
}

# qu_verify <id> — проверить sha256 записи: 0=verified, 1=mismatch, 2=unknown, 3=нет файла
qu_verify() {
  want=$1
  [ -r "$QU_MANIFEST" ] || return 2
  qhash=""
  while IFS= read -r row; do
    qu_parse "$row" || continue
    [ "$qid" = "$want" ] || continue
    break
  done < "$QU_MANIFEST"
  [ -n "$qhash" ] || return 2
  [ -f "$QU_DIR/$want" ] || return 3
  _cur=""
  if command -v sha256sum >/dev/null 2>&1; then
    _cur=$(sha256sum "$QU_DIR/$want" 2>/dev/null | awk '{print $1}' || true)
  fi
  [ -n "$_cur" ] || return 2
  [ "$_cur" = "$qhash" ] && return 0
  return 1
}

cmd_quarantine() {
  sub=${1:-list}
  case $sub in
    list)
      if [ -r "$QU_MANIFEST" ] && grep -q . "$QU_MANIFEST"; then
        while IFS= read -r row; do
          [ -n "$row" ] || continue
          qu_parse "$row" || continue
          st="unknown"
          [ -n "$qhash" ] && st="ok"
          [ -f "$QU_DIR/$qid" ] || st="missing"
          printf 'QITEM\t%s\t%s\t%s\t%s\t%s\n' "$qid" "$qorig" "$qsig" "$qwhen" "$st"
        done < "$QU_MANIFEST"
      else
        echo "карантин пуст"
      fi
      ;;
    restore)
      id=${2:-}
      [ -n "$id" ] || { echo "shav: quarantine restore: укажи id" >&2; return 2; }
      # #49: перед обычным восстановлением проверяем sha256 (кроме --force)
      _force=0; _dry=0
      case " $* " in *" --force "*) _force=1 ;; esac
      case " $* " in *" --dry-run "*) _dry=1 ;; esac
      if [ "$_force" = 0 ] && [ "$_dry" = 0 ]; then
        _vrc=0; qu_verify "$id" || _vrc=$?
        case $_vrc in
          1) echo "shav: контрольная сумма не совпадает — файл повреждён; используй restore $id --force" >&2; return 1 ;;
          3) echo "shav: файл карантина отсутствует: $id" >&2; return 1 ;;
        esac
      fi
      [ -r "$QU_MANIFEST" ] || { echo "shav: карантин пуст" >&2; return 1; }
      orig=""
      while IFS= read -r row; do
        qu_parse "$row" || continue
        [ "$qid" = "$id" ] || continue
        orig=$qorig
        break
      done < "$QU_MANIFEST"
      [ -n "$orig" ] || { echo "shav: не найдено в карантине: $id" >&2; return 1; }
      dst=$orig; n=0
      while [ -e "$dst" ]; do n=$((n+1)); dst="$orig.restored$n"; done
      # #50: предпросмотр — показываем целевой путь и конфликт, ничего не пишем
      if [ "$_dry" = 1 ]; then
        if [ "$dst" = "$orig" ]; then
          echo "restore предпросмотр: $id → $orig (свободно)"
        else
          echo "restore предпросмотр: $id → $dst (исходный путь занят)"
        fi
        return 0
      fi
      # #143: каталог назначения создаём только при настоящем восстановлении,
      # предпросмотр --dry-run не должен менять файловую систему
      mkdir -p -- "$(dirname -- "$orig")" 2>/dev/null || :
      chmod 600 "$QU_DIR/$id" 2>/dev/null || :
      if mv -- "$QU_DIR/$id" "$dst"; then
        awk -F'|' -v i="$id" '$1 != i' "$QU_MANIFEST" > "$QU_MANIFEST.tmp" && mv -- "$QU_MANIFEST.tmp" "$QU_MANIFEST"
        echo "возвращено из карантина: $dst"
        return 0
      fi
      echo "shav: не удалось вернуть: $orig" >&2
      return 1
      ;;
    rm)
      # #51: удаление одной записи по ID (пакетная очистка остаётся в purge)
      id=${2:-}
      [ -n "$id" ] || { echo "shav: quarantine rm: укажи id" >&2; return 2; }
      [ -r "$QU_MANIFEST" ] || { echo "shav: карантин пуст" >&2; return 1; }
      found=0
      while IFS= read -r row; do
        qu_parse "$row" || continue
        [ "$qid" = "$id" ] || continue
        found=1
        break
      done < "$QU_MANIFEST"
      [ "$found" = 1 ] || { echo "shav: не найдено в карантине: $id" >&2; return 1; }
      rm -f -- "$QU_DIR/$id" 2>/dev/null || :
      awk -F'|' -v i="$id" '$1 != i' "$QU_MANIFEST" > "$QU_MANIFEST.tmp" && mv -- "$QU_MANIFEST.tmp" "$QU_MANIFEST"
      echo "удалено из карантина: $id"
      ;;
    reconcile)
      # #48/#101: сверка реестра и хранилища. Без --apply — только диагностика;
      # с --apply удаляются orphan-файлы (файлы карантина без записи).
      _dry=1
      case " $* " in *" --apply "*) _dry=0 ;; esac
      [ -r "$QU_MANIFEST" ] && grep -q . "$QU_MANIFEST" || { echo "карантин пуст"; return 0; }
      _ids="$QU_MANIFEST.ids"
      awk -F'|' 'NF { print $1 }' "$QU_MANIFEST" > "$_ids" 2>/dev/null || :
      echo "reconcile: сверка $QU_MANIFEST и $QU_DIR"
      _nd=0; _nm=0; _rmd=0
      while IFS= read -r row; do
        [ -n "$row" ] || continue
        qu_parse "$row" || continue
        if [ ! -e "$QU_DIR/$qid" ]; then
          echo "  запись без файла: $qid (${qorig})"
          _nd=$((_nd+1))
        fi
      done < "$QU_MANIFEST"
      for _f in "$QU_DIR"/*; do
        [ -e "$_f" ] || continue
        _b=$(basename -- "$_f")
        [ "$_b" = "manifest.db" ] && continue
        # служебные файлы плагинов и наш список id — не расхождения
        case $_b in integrity.txt|registry.csv|*.tmp|*.ids) continue ;; esac
        # -F: имя файла не regex (символы [ * . в имени не должны трактоваться)
        if ! grep -qxF -- "$_b" "$_ids" 2>/dev/null; then
          echo "  файл без записи: $_b"
          _nm=$((_nm+1))
          if [ "$_dry" = 0 ]; then
            rm -f -- "$_f" 2>/dev/null && _rmd=$((_rmd+1))
          fi
        fi
      done
      rm -f -- "$_ids" 2>/dev/null || :
      echo "итог: записей без файла — $_nd, файлов без записи — $_nm"
      if [ "$_dry" = 1 ]; then
        echo "ничего не изменено (reconcile --apply удалит orphan-файлы)"
      else
        echo "удалено orphan-файлов: $_rmd"
      fi
      # 0 — расхождений нет или все orphan-файлы убраны; записи без файла — 1
      [ "$_nd" = 0 ] || return 1
      [ "$_nm" = 0 ] || [ "$_rmd" = "$_nm" ] || return 1
      ;;
    purge)
      rm -rf -- "$QU_DIR"
      echo "карантин очищен"
      ;;
    *)
      echo "shav: quarantine: list | restore <id> [--force] | rm <id> | reconcile [--apply] | purge" >&2
      return 2 ;;
  esac
}
