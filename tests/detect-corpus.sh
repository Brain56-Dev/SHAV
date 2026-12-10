#!/bin/sh
# tests/detect-corpus.sh — воспроизводимый корпус заведомо чистых Linux-файлов
# и метрики детекта (issue #33).
#
# Собирает в отдельном временном состоянии детерминированный корпус:
#   текст, POSIX-скрипты, маленький ELF-заглушку, tar/zip архивы, документацию.
# Сканирует его Python-ядром и, если есть, Rust-ядром на одной и той же базе.
# Печатает метрики по уникальным файлам: всего, проверено, пропущено и причины,
# ложные срабатывания, число отдельных совпадений, холодное/тёплое время.
#
# Использование:  bash tests/detect-corpus.sh [--keep] [--json]
# Корпус пересоздаётся каждый запуск — результат повторяем.
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
KEEP=0; JSON=0
for a in "$@"; do
  case $a in --keep) KEEP=1 ;; --json) JSON=1 ;; *) echo "неизвестный ключ: $a" >&2; exit 2 ;; esac
done

T=$(mktemp -d)
[ "$KEEP" = 1 ] && echo "корпус: $T" >&2
trap 'rm -rf -- "$T"' EXIT INT TERM
export SHAV_CONF="$T/conf" SHAV_DB="$T/db" SHAV_STATE="$T/st" HOME="$T"

mkdir -p "$T/conf" "$T/db" "$T/st" "$T/corpus/bin" "$T/corpus/docs" "$T/corpus/archives"
cp "$ROOT/conf/shav.conf" "$T/conf/shav.conf"
cp "$ROOT/db/signatures.db" "$T/db/signatures.db"

# --- 1. корпус (фиксированное содержимое) ---
gen_corpus() {
  # тексты
  printf 'hello, мир\nпростой текстовый файл без угроз\n' > "$T/corpus/readme.txt"
  printf '#!/bin/sh\n# пример скрипта\necho ok\nexit 0\n' > "$T/corpus/script.sh"
  chmod +x "$T/corpus/script.sh"
  # мини-ELF-заглушка (не настоящий исполняемый, но корректный заголовок)
  printf '\177ELF\002\001\001\000\000\000\000\000' > "$T/corpus/bin/sample.elf"
  # документация
  printf '# Заголовок\n\nТекст документации.\n' > "$T/corpus/docs/guide.md"
  # архивы
  (cd "$T/corpus/archives" && tar cf plain.tar ../readme.txt 2>/dev/null || true)
  (cd "$T/corpus/archives" && {
    command -v python3 >/dev/null 2>&1 && python3 -c '
import zipfile, sys
with zipfile.ZipFile(sys.argv[1], "w") as z:
    z.writestr("inner.txt", "содержимое архива\n")
' "$T/corpus/archives/plain.zip"
  })
  # счётчики
  nf=$(find "$T/corpus" -type f | wc -l | tr -d ' ')
  echo "$nf" > "$T/corpus.count"
}

if [ "$JSON" = 1 ]; then
  echo '{'
  echo '"corpus_path":"'"$T"'",'
fi

gen_corpus
NFILES=$(cat "$T/corpus.count")

# --- 2. скан Python-ядром (холодный и тёплый) ---
t0=$(date +%s%N 2>/dev/null || date +%s)
"$ROOT/shav" scan "$T/corpus" --json > "$T/py.json" 2>/dev/null || true
t1=$(date +%s%N 2>/dev/null || date +%s)
"$ROOT/shav" scan "$T/corpus" --json > "$T/py2.json" 2>/dev/null || true
t2=$(date +%s%N 2>/dev/null || date +%s)
py_cold=$(( (t1 - t0) / 1000000 )); py_warm=$(( (t2 - t1) / 1000000 ))

# --- 3. скан Rust-ядром (если собрано) ---
rs_out="(не собрано)"; rs_cold=""; rs_warm=""
if [ -x "$ROOT/bin/shav-scan" ]; then
  t0=$(date +%s%N 2>/dev/null || date +%s)
  SHAV_ENGINE=rs "$ROOT/shav" scan "$T/corpus" --json > "$T/rs.json" 2>/dev/null || true
  t1=$(date +%s%N 2>/dev/null || date +%s)
  rs_cold=$(( (t1 - t0) / 1000000 ))
fi

# --- 4. метрики ---
py_scanned=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("scanned",0))' "$T/py.json" 2>/dev/null || echo 0)
py_threats=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("threats",0))' "$T/py.json" 2>/dev/null || echo 0)
py_skipped=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("skipped",0))' "$T/py.json" 2>/dev/null || echo 0)
py_errors=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("errors",0))' "$T/py.json" 2>/dev/null || echo 0)
# уникальные файлы с совпадениями (повторные совпадения одного файла не завышают)
uniq_files=$(python3 -c '
import json, sys
d = json.load(open(sys.argv[1]))
print(len({f.get("path") for f in d.get("findings", [])}))' "$T/py.json" 2>/dev/null || echo 0)

if [ "$JSON" = 1 ]; then
  echo "\"files\":$NFILES,"
  echo "\"engine_py\":{\"scanned\":$py_scanned,\"skipped\":$py_skipped,\"threats\":$py_threats,\"unexpected\":$uniq_files,\"errors\":$py_errors,\"cold_ms\":$py_cold,\"warm_ms\":$py_warm},"
  echo '"engine_rs":null,'
  echo '"note":"EICAR проверяет цепочку работы, а не полноту детекта (см. issues/33)"'
  echo '}'
else
  echo "корпус: $NFILES файлов (текст, скрипты, ELF-заглушка, tar/zip, доки)"
  echo "ядро py:  проверено $py_scanned, пропущено $py_skipped, ошибок $py_errors,"
  echo "          незапланированных совпадений (ложные срабатывания): $uniq_files файлов, $py_threats совпадений"
  echo "          холодный $py_cold мс, тёплый $py_warm мс (кэш вердиктов)"
  if [ -n "$rs_cold" ]; then
    echo "ядро rs:  холодный $rs_cold мс (те же файлы и база)"
  else
    echo "ядро rs:  $rs_out"
  fi
  echo "примечание: тест EICAR проверяет цепочку работы (база→скан→отчёт→карантин),"
  echo "            а не полноту детекта против реальных угроз."
fi
exit 0