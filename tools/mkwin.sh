#!/bin/sh
# tools/mkwin.sh — собрать портативный Windows-пакет shav (бета).
#   sh tools/mkwin.sh            → dist-win/shav-<версия>-win64.zip
#   SHAV_WIN_PY=3.12.7 sh tools/mkwin.sh
# Пакет локальный: в релиз GitHub он не попадает (dist-win/ в .gitignore).
set -eu
cd "$(dirname "$0")/.."
VER=$(./shav version | head -1 | awk '{print $2}')
PYV=${SHAV_WIN_PY:-3.12.7}
DIST=dist-win
OUT="$DIST/shav-$VER-win64"
ZIP="$DIST/shav-$VER-win64.zip"
CACHE="$DIST/.cache"
PYZIP="python-$PYV-embed-amd64.zip"
URL="https://www.python.org/ftp/python/$PYV/$PYZIP"

echo "[1/5] каталоги"
rm -rf "$OUT" "$ZIP"
mkdir -p "$OUT/runtime" "$CACHE"

echo "[2/5] python $PYV (embeddable)"
if [ ! -s "$CACHE/$PYZIP" ]; then
  curl -fsSL --retry 3 -o "$CACHE/$PYZIP.part" "$URL"
  mv -f "$CACHE/$PYZIP.part" "$CACHE/$PYZIP"
fi
python3 - "$CACHE/$PYZIP" "$OUT/runtime" <<'PY'
import sys, zipfile
zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])
print("распакован python:", sys.argv[2])
PY
ls "$OUT/runtime" | head -5

echo "[3/5] файлы shav"
cp win/shav.py win/shav.cmd win/shav-menu.bat "$OUT/"
cp -r core-py "$OUT/core-py"
mkdir -p "$OUT/lib"
for f in dbstore.py dbsources.py ed25519.py clamav2shav.py; do
  [ -f "lib/$f" ] && cp "lib/$f" "$OUT/lib/"
done
mkdir -p "$OUT/db" "$OUT/conf"
cp db/signatures.db "$OUT/db/"
cp conf/shav.conf "$OUT/conf/"
cp -r plugins "$OUT/plugins"
mkdir -p "$OUT/docs"
cp docs/STRUCTURE.md docs/DEVELOPERS.md docs/PLUGINS.md "$OUT/docs/"
cp README.md CHANGELOG.md LICENSE "$OUT/" 2>/dev/null || :
cp win/README-WINDOWS.md "$OUT/"
rm -rf "$OUT/plugins/__pycache__" 2>/dev/null || :

echo "[4/5] контрольные суммы"
( cd "$OUT" && find . -type f ! -name SHA256SUMS -exec sha256sum {} \; | sort -k2 > SHA256SUMS )

echo "[5/5] архив"
python3 - "$OUT" "$ZIP" <<'PY'
import os, sys, zipfile
root, zip_path = sys.argv[1], sys.argv[2]
base = os.path.dirname(root)
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            full = os.path.join(dirpath, name)
            z.write(full, os.path.relpath(full, base))
print("архив:", zip_path, os.path.getsize(zip_path), "байт")
PY
echo "готово: $ZIP"
