#!/bin/sh
# tools/mkarch.sh — собрать пакет Arch Linux из релизного архива shav.
# Запускать внутри Arch Linux (или контейнера archlinux) от обычного
# пользователя: makepkg отказывается работать от root.
#   sh tools/mkarch.sh [dist]        # dist/shav-<версия>-1-x86_64.pkg.tar.zst
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
VER=$(sed -n 's/^VERSION="\([^"]*\)"/\1/p' "$ROOT/shav" | head -1)
[ -n "$VER" ] || { echo "нет VERSION в shav" >&2; exit 1; }
OUT=${1:-$ROOT/dist}
command -v makepkg >/dev/null 2>&1 || { echo "mkarch: нужен makepkg (Arch Linux)" >&2; exit 1; }
[ "$(id -u)" = 0 ] && { echo "mkarch: makepkg нельзя запускать от root" >&2; exit 1; }
mkdir -p "$OUT"
OUT=$(CDPATH= cd -- "$OUT" && pwd)
ARCHIVE="$OUT/shav-$VER.tar.gz"
if [ ! -f "$ARCHIVE" ]; then
  echo "mkarch: нет $ARCHIVE — собираю через mkrelease.sh"
  sh "$ROOT/tools/mkrelease.sh" "$OUT" >/dev/null
fi

WORK=$(mktemp -d)
trap 'rm -rf -- "$WORK"' EXIT INT TERM
cp "$ROOT/PKGBUILD" "$WORK/PKGBUILD"
cp "$ARCHIVE" "$WORK/shav-$VER.tar.gz"
# sha256sums: проверяем именно тот архив, из которого собираем
SUM=$(sha256sum "$WORK/shav-$VER.tar.gz" | cut -d' ' -f1)
sed -i "s/^sha256sums=.*/sha256sums=('$SUM')/" "$WORK/PKGBUILD"

cd "$WORK"
makepkg --noconfirm --cleanbuild
PKG=$(ls -1 ./*.pkg.tar.zst 2>/dev/null | head -1)
[ -n "$PKG" ] || { echo "mkarch: makepkg не создал пакет" >&2; exit 1; }
cp "$PKG" "$OUT/"
echo "пакет: $OUT/${PKG##*/}"
