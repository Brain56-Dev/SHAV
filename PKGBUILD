# Maintainer: Roman
pkgname=shav
pkgver=3.0.0
pkgrel=1
pkgdesc="Собственный антивирус: скан (Python/Rust), база (C++), sh-связка, русский TUI и GTK3 GUI"
arch=('x86_64' 'aarch64')
url='https://example.local/shav'
license=('MIT')
depends=('bash' 'python' 'python-gobject' 'gtk3' 'coreutils' 'grep')
makedepends=('gcc' 'rust')
source=("$pkgname-$pkgver.tar.gz")
sha256sums=('SKIP')  # updpkgsums

build() {
  cd "$pkgname-$pkgver"
  g++ -O2 -std=c++17 -Wall -o bin/shav-db core-cpp/core.cpp
  rustc -O --edition 2021 --crate-name shav_scan -C strip=symbols \
        -o bin/shav-scan core-rs/src/main.rs
  install -m755 core-py/shav-core-py bin/shav-core-py
}

check() {
  cd "$pkgname-$pkgver"
  bin/shav-scan selftest --db db/signatures.db >/dev/null
  bin/shav-db selftest >/dev/null
  bin/shav-core-py selftest --db db/signatures.db >/dev/null
}

package() {
  cd "$pkgname-$pkgver"
  install -Dm755 shav "$pkgdir/usr/bin/shav"
  install -Dm755 shav-tui "$pkgdir/usr/bin/shav-tui"
  install -Dm755 shav-gui "$pkgdir/usr/bin/shav-gui"
  install -d "$pkgdir/usr/lib/shav/bin"
  install -m755 bin/shav-db bin/shav-scan bin/shav-core-py "$pkgdir/usr/lib/shav/bin/"
  cp -R lib plugins tui gui "$pkgdir/usr/lib/shav/"
  install -d "$pkgdir/usr/lib/shav/tools" "$pkgdir/usr/lib/shav/forge"
  install -m755 tools/coreforge.py "$pkgdir/usr/lib/shav/tools/"
  cp -R forge/templates "$pkgdir/usr/lib/shav/forge/"
  install -Dm644 conf/shav.conf "$pkgdir/usr/lib/shav/conf/shav.conf"
  install -Dm644 db/signatures.db "$pkgdir/usr/share/shav/db/signatures.db"
  install -Dm644 README.md "$pkgdir/usr/share/doc/shav/README.md"
  cp -R obsidian "$pkgdir/usr/share/doc/shav/obsidian"
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/shav/LICENSE"
}
