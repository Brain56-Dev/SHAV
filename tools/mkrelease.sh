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
tar czf "$OUT/shav-$VER.tar.gz" --exclude="$NAME/dist" --exclude="$NAME/.git" --exclude='__pycache__' -C "$PARENT" "$NAME"
cp "$ROOT/db/signatures.db" "$OUT/signatures.db"
DBSHA=$(sha256sum "$OUT/signatures.db" | cut -d' ' -f1)
printf '%s\n' "$DBSHA" > "$OUT/signatures.db.sha256"
ARSHA=$(sha256sum "$OUT/shav-$VER.tar.gz" | cut -d' ' -f1)
cat > "$OUT/manifest.json" <<JSON
{
  "name": "shav",
  "version": "$VER",
  "archive": "$BASE/shav-$VER.tar.gz",
  "archive_sha256": "$ARSHA",
  "db_url": "$BASE/signatures.db",
  "db_sha256_url": "$BASE/signatures.db.sha256",
  "db_sha256": "$DBSHA"
}
JSON
(cd "$OUT" && sha256sum shav-"$VER".tar.gz signatures.db signatures.db.sha256 manifest.json > SHA256SUMS)
echo "релиз shav $VER → $OUT"; ls -l "$OUT"
