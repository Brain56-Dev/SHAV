#!/bin/sh
# tools/mkdeb.sh — собрать .deb (Debian/Ubuntu) из исходников каталога.
# Раскладка как в PKGBUILD: /usr/bin/shav и /usr/lib/shav/{bin,lib,plugins,
# gui,tui,daemon,tools,forge,conf}, база в /usr/share/shav/db.
# Ядра должны быть собраны заранее (bash build.sh).
#   sh tools/mkdeb.sh [dist]     # dist/shav_<версия>-1_amd64.deb
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
VER=$(sed -n 's/^VERSION="\([^"]*\)"/\1/p' "$ROOT/shav" | head -1)
[ -n "$VER" ] || { echo "нет VERSION в shav" >&2; exit 1; }
OUT=${1:-$ROOT/dist}
ARCH=${SHAV_DEB_ARCH:-amd64}
command -v dpkg-deb >/dev/null 2>&1 || { echo "mkdeb: нужен dpkg-deb" >&2; exit 1; }
for c in bin/shav-db bin/shav-scan bin/shav-core-py; do
  [ -x "$ROOT/$c" ] || { echo "mkdeb: нет $c — сначала bash build.sh" >&2; exit 1; }
done
mkdir -p "$OUT"
STAGE=$(mktemp -d)
trap 'rm -rf -- "$STAGE"' EXIT INT TERM
D="$STAGE/pkg"
APP="$D/usr/lib/shav"
install -d "$D/DEBIAN" "$D/usr/bin" "$APP/bin" "$APP/daemon" "$APP/tui" \
  "$APP/tools" "$APP/forge" "$APP/conf" "$D/usr/share/shav/db" \
  "$D/usr/share/doc/shav" "$D/usr/share/licenses/shav"

install -m755 "$ROOT/shav" "$D/usr/bin/shav"
printf '#!/bin/sh\nexec "$(dirname "$0")/shav" tui "$@"\n' > "$D/usr/bin/shav-tui"
printf '#!/bin/sh\nexec "$(dirname "$0")/shav" gui "$@"\n' > "$D/usr/bin/shav-gui"
chmod 755 "$D/usr/bin/shav-tui" "$D/usr/bin/shav-gui"

install -m755 "$ROOT/bin/shav-db" "$ROOT/bin/shav-scan" "$ROOT/bin/shav-core-py" "$APP/bin/"
# #139: PyEngine v2 — модуль рядом с ядром, иначе serve с SHAV_PY_ENGINE=v2
# молча остаётся на старом py-core
if [ -f "$ROOT/bin/pyengine.py" ]; then
  install -m644 "$ROOT/bin/pyengine.py" "$APP/bin/pyengine.py"
elif [ -f "$ROOT/core-py/pyengine.py" ]; then
  install -m644 "$ROOT/core-py/pyengine.py" "$APP/bin/pyengine.py"
else
  echo "mkdeb: нет pyengine.py — сначала bash build.sh" >&2; exit 1
fi
install -m755 "$ROOT/daemon/shavd.py" "$APP/daemon/shavd.py"
install -m755 "$ROOT/tui/shav_tui.py" "$APP/tui/shav_tui.py"
cp -R "$ROOT/lib" "$ROOT/plugins" "$ROOT/gui" "$APP/"
for f in coreforge.py scan_diff.py mkrelease.sh; do
  [ -f "$ROOT/tools/$f" ] && install -m755 "$ROOT/tools/$f" "$APP/tools/"
done
cp -R "$ROOT/forge/templates" "$APP/forge/templates"
install -m644 "$ROOT/conf/shav.conf" "$APP/conf/shav.conf"
install -m644 "$ROOT/db/signatures.db" "$D/usr/share/shav/db/signatures.db"
install -m644 "$ROOT/README.md" "$D/usr/share/doc/shav/README.md"
install -m644 "$ROOT/LICENSE" "$D/usr/share/licenses/shav/LICENSE"
[ -d "$ROOT/obsidian" ] && cp -R "$ROOT/obsidian" "$D/usr/share/doc/shav/obsidian"

SIZE=$(du -sk "$D" | cut -f1)
cat > "$D/DEBIAN/control" <<CTRL
Package: shav
Version: $VER-1
Section: utils
Priority: optional
Architecture: $ARCH
Maintainer: Roman <brain56.dev@gmail.com>
Installed-Size: $SIZE
Depends: bash, python3, coreutils, grep
Recommends: python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1
Description: антивирус shav — скан, база сигнатур, карантин, демон и GUI
 Связка на sh с тремя ядрами: Python (скан, эвристики, сеть),
 Rust (быстрый скан) и C++ (база сигнатур). Включает TUI, GTK4 GUI,
 фоновый демон shavd, карантин с проверкой sha256 и Конструктор ядер.
CTRL

dpkg-deb --build --root-owner-group "$D" "$OUT/shav_${VER}-1_${ARCH}.deb" >/dev/null
echo "пакет: $OUT/shav_${VER}-1_${ARCH}.deb"
