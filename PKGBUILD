# Maintainer: Roman <brain56.dev@gmail.com>
pkgname=shav
pkgver=6.4.2
pkgrel=1
pkgdesc="Собственный антивирус: скан (Python/Rust), база (C++), sh-связка, TUI, демон shavd и GUI GTK4"
arch=('x86_64' 'aarch64')
url='https://github.com/Brain56-Dev/SHAV'
license=('MIT')
depends=('bash' 'python' 'python-gobject' 'gtk4' 'libadwaita' 'coreutils' 'grep')
makedepends=('gcc' 'rust')
# Релизный архив tools/mkrelease.sh распаковывается прямо в $srcdir, без
# подкаталога $pkgname-$pkgver, поэтому все функции работают из "$srcdir".
# В релизном CI sha256sums подставляется из фактического файла архива
# (tools/mkarch.sh), в репозитории стоит SKIP для локальной сборки.
source=("$pkgname-$pkgver.tar.gz")
sha256sums=('SKIP')

build() {
  cd "$srcdir"
  # архив не содержит bin/ — создаём перед компиляцией ядер
  mkdir -p bin
  g++ -O2 -std=c++17 -Wall -o bin/shav-db core-cpp/core.cpp
  rustc -O --edition 2021 --crate-name shav_scan -C strip=symbols \
        -o bin/shav-scan core-rs/src/main.rs
  install -m755 core-py/shav-core-py bin/shav-core-py
  # #139: PyEngine v2 ставится рядом с ядром — serve с SHAV_PY_ENGINE=v2
  # должен находить bin/pyengine.py
  install -m644 core-py/pyengine.py bin/pyengine.py
}

check() {
  cd "$srcdir"
  bin/shav-scan selftest --db db/signatures.db >/dev/null
  bin/shav-db selftest >/dev/null
  bin/shav-core-py selftest --db db/signatures.db >/dev/null
}

package() {
  cd "$srcdir"
  install -Dm755 shav "$pkgdir/usr/bin/shav"
  install -Dm755 shav-tui "$pkgdir/usr/bin/shav-tui"
  install -Dm755 shav-gui "$pkgdir/usr/bin/shav-gui"
  install -d "$pkgdir/usr/lib/shav/bin" "$pkgdir/usr/lib/shav/daemon"
  install -m755 bin/shav-db bin/shav-scan bin/shav-core-py "$pkgdir/usr/lib/shav/bin/"
  install -m644 bin/pyengine.py "$pkgdir/usr/lib/shav/bin/pyengine.py"
  install -m755 daemon/shavd.py "$pkgdir/usr/lib/shav/daemon/shavd.py"
  cp -R lib plugins "$pkgdir/usr/lib/shav/"
  cp -R gui "$pkgdir/usr/lib/shav/gui"
  install -d "$pkgdir/usr/lib/shav/tui"
  install -m755 tui/shav_tui.py "$pkgdir/usr/lib/shav/tui/shav_tui.py"
  install -d "$pkgdir/usr/lib/shav/tools" "$pkgdir/usr/lib/shav/forge"
  install -m755 tools/coreforge.py "$pkgdir/usr/lib/shav/tools/"
  install -m755 tools/scan_diff.py "$pkgdir/usr/lib/shav/tools/"
  install -m755 tools/mkrelease.sh "$pkgdir/usr/lib/shav/tools/"
  cp -R forge/templates "$pkgdir/usr/lib/shav/forge/"
  install -Dm644 conf/shav.conf "$pkgdir/usr/lib/shav/conf/shav.conf"
  install -Dm644 db/signatures.db "$pkgdir/usr/share/shav/db/signatures.db"
  install -Dm644 README.md "$pkgdir/usr/share/doc/shav/README.md"
  cp -R obsidian "$pkgdir/usr/share/doc/shav/obsidian"
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/shav/LICENSE"
}
