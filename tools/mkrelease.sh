#!/bin/sh
# tools/mkrelease.sh — собирает каталог релиза: архив, база, sha256 и manifest.json.
# Каталог можно залить в GitHub Releases или на любой статический сервер.
#   SHAV_BASE_URL=https://example.org/shav sh tools/mkrelease.sh [dist]
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VER=$(sed -n 's/^VERSION="\([^"]*\)"/\1/p' "$ROOT/shav" | head -1)
[ -n "$VER" ] || { echo "нет VERSION в shav" >&2; exit 1; }
BASE=${SHAV_BASE_URL:-https://github.com/OWNER/shav/releases/latest/download}
OUT=${1:-$ROOT/dist}
rm -rf "$OUT"; mkdir -p "$OUT"
PARENT=$(dirname "$ROOT"); NAME=$(basename "$ROOT")

# #65: воспроизводимый исходный архив.
# Пакyем только отслеживаемые git-файлы (незакоммиченный мусор не попадает),
# нормализуем mtime, владельца и режимы, чтобы два снимка давали один хэш.
COMMIT=$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)
TMP=$(mktemp -d)
trap 'rm -rf -- "$TMP"' EXIT INT TERM
ARCHIVE_LIST_FILE="$TMP/files.txt"
if git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git -C "$ROOT" ls-files > "$ARCHIVE_LIST_FILE"
else
  # вне git (скачанный архив, распакованный релиз): берём всё дерево, кроме
  # мусора рабочей копии. Раньше здесь был неполный список каталогов — архив
  # терял core-cpp/core-py/core-rs, forge, assets, docs, obsidian и, наоборот,
  # включал собранный bin/ (#118).
  (cd "$ROOT" && find . -type f \
    -not -path './.git/*' -not -path './bin/*' -not -path './dist/*' \
    -not -path './logs/*' -not -path '*/__pycache__/*' \
    -not -name '*.tar.gz' -not -name 'RELEASE_NOTES.md' \
    | sed 's|^\./||' | sort) > "$ARCHIVE_LIST_FILE"
fi
# копируем по списку в чистый каталог и пакyем его — так tar не несёт
# временных меток рабочей копии
SRCROOT="$TMP/src"
mkdir -p "$SRCROOT"
while IFS= read -r f; do
  [ -n "$f" ] || continue
  [ -f "$ROOT/$f" ] || continue
  mkdir -p "$SRCROOT/$(dirname "$f")"
  cp -a "$ROOT/$f" "$SRCROOT/$f"
done < "$ARCHIVE_LIST_FILE"
# нормализация: единые mtime и владелец
find "$SRCROOT" -exec touch -t 198001010000 {} + 2>/dev/null || :
tar --sort=name --mtime='1980-01-01' --owner=0 --group=0 --numeric-owner \
  -czf "$OUT/shav-$VER.tar.gz" -C "$SRCROOT" .
cp "$ROOT/db/signatures.db" "$OUT/signatures.db"
DBSHA=$(sha256sum "$OUT/signatures.db" | cut -d' ' -f1)
printf '%s\n' "$DBSHA" > "$OUT/signatures.db.sha256"
ARSHA=$(sha256sum "$OUT/shav-$VER.tar.gz" | cut -d' ' -f1)

# #65: машиночитаемый инвентарь содержимого архива
tar -tzf "$OUT/shav-$VER.tar.gz" | sort > "$OUT/inventory.txt"
NFILES=$(wc -l < "$OUT/inventory.txt" | tr -d ' ')
cat > "$OUT/manifest.json" <<JSON
{
  "name": "shav",
  "version": "$VER",
  "commit": "$COMMIT",
  "archive": "$BASE/shav-$VER.tar.gz",
  "archive_sha256": "$ARSHA",
  "db_url": "$BASE/signatures.db",
  "db_sha256_url": "$BASE/signatures.db.sha256",
  "db_sha256": "$DBSHA",
  "files": $NFILES,
  "inventory": "$BASE/inventory.txt",
  "reproducible": true
}
JSON
# #102: SHA256SUMS собирается один раз — после подписи (см. ниже), иначе
# manifest.json попадает в список дважды с разными хэшами и `sha256sum -c` падает
# #44: подписанный манифест (опционально): SHAV_SIGN_KEY=приватный ключ
# создаёт manifest.json.sig и db .sig — идентификатор ключа помещается в
# manifest (key_id — первые 8 байт sha256 публичного ключа).
SIGN=${SHAV_SIGN_KEY:-}
if [ -n "$SIGN" ] && [ -r "$SIGN" ]; then
  PUB=${SHAV_SIGN_PUB:-"$SIGN.pub"}
  if [ -r "$PUB" ]; then
    KEY_ID=$(sha256sum "$PUB" | cut -d' ' -f1 | head -c 16)
    python3 "$ROOT/lib/ed25519.py" sign "$OUT/manifest.json" "$SIGN" || :
    python3 "$ROOT/lib/ed25519.py" sign "$OUT/signatures.db" "$SIGN" \
      && echo "подписаны manifest.json/база (key_id=$KEY_ID)"
    # добавить key_id в manifest
    python3 - "$OUT/manifest.json" "$KEY_ID" <<'PY'
import json, sys
p, kid = sys.argv[1], sys.argv[2]
try:
    d = json.load(open(p, encoding="utf-8"))
    d["key_id"] = kid
    d["signed"] = True
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
except Exception:
    pass
PY
  else
    echo "SHAV_SIGN_KEY задан, но нет публичного ключа $PUB — подпись не создана" >&2
  fi
fi
# #102: контрольные суммы — после подписи и по всем файлам каталога релиза
(cd "$OUT" && sha256sum shav-"$VER".tar.gz signatures.db signatures.db.sha256 \
  manifest.json inventory.txt > SHA256SUMS)
for _sig in "$OUT"/*.sig; do
  [ -f "$_sig" ] || continue
  (cd "$OUT" && sha256sum "${_sig##*/}" >> SHA256SUMS)
done
echo "релиз shav $VER ($COMMIT) → $OUT; файлов в архиве: $NFILES"; ls -l "$OUT"
