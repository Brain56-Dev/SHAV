#!/bin/sh
# shav-mac/build.sh — сборка общих ядер SHAV из исходников репозитория.
#
#   shav-mac/build.sh [--dest DIR] [--only db|rs|py] [--arch x86_64|arm64]
#
# Ядра не форкаются: используются core-cpp/core.cpp, core-rs/src/main.rs,
# core-py/shav-core-py и core-py/pyengine.py из корня репозитория.
# На macOS C++ собирается Clang из Xcode Command Line Tools; для Rust
# используется прямой вызов rustc, потому что Cargo.toml в дереве нет
# (так же, как в корневом build.sh). По умолчанию результат кладётся в
# shav-mac/.build/bin, чтобы не трогать корневой bin/.
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
DEST="$HERE/.build/bin"
ONLY=""
ARCH=""
host_os=$(uname -s 2>/dev/null || echo unknown)
host_arch=$(uname -m 2>/dev/null || echo unknown)

while [ $# -gt 0 ]; do
  case $1 in
    --dest) [ $# -ge 2 ] || { echo "build.sh: --dest требует путь" >&2; exit 2; }; DEST=$2; shift 2 ;;
    --dest=*) DEST=${1#*=}; shift ;;
    --only) [ $# -ge 2 ] || { echo "build.sh: --only требует db|rs|py" >&2; exit 2; }; ONLY=$2; shift 2 ;;
    --only=*) ONLY=${1#*=}; shift ;;
    --arch) [ $# -ge 2 ] || { echo "build.sh: --arch требует x86_64|arm64" >&2; exit 2; }; ARCH=$2; shift 2 ;;
    --arch=*) ARCH=${1#*=}; shift ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) echo "build.sh: неизвестный ключ: $1" >&2; exit 2 ;;
  esac
done

case $ONLY in ''|db|rs|py) ;; *) echo "build.sh: --only db|rs|py" >&2; exit 2 ;; esac

if [ -z "$ARCH" ]; then
  case $host_arch in
    x86_64|amd64) ARCH=x86_64 ;;
    arm64|aarch64) ARCH=arm64 ;;
    *) ARCH=$host_arch ;;
  esac
fi

CXX=${CXX:-}
if [ -z "$CXX" ]; then
  if command -v clang++ >/dev/null 2>&1; then CXX=clang++
  elif command -v c++ >/dev/null 2>&1; then CXX=c++
  elif command -v g++ >/dev/null 2>&1; then CXX=g++
  fi
fi

arch_cxx=""
arch_rs=""
if [ "$host_os" = Darwin ]; then
  case $ARCH in
    x86_64)
      arch_cxx="-arch x86_64"
      [ "$host_arch" = x86_64 ] || arch_rs="--target x86_64-apple-darwin" ;;
    arm64)
      arch_cxx="-arch arm64"
      case $host_arch in arm64|aarch64) ;; *) arch_rs="--target aarch64-apple-darwin" ;; esac ;;
    *) echo "build.sh: неизвестная архитектура: $ARCH" >&2; exit 2 ;;
  esac
else
  # Вне macOS допускаем локальную проверку только для архитектуры хоста.
  if [ "$ONLY" = rs ] && [ -n "$ARCH" ] && [ "$ARCH" != "$host_arch" ] \
     && ! { [ "$ARCH" = x86_64 ] && [ "$host_arch" = amd64 ]; } \
     && ! { [ "$ARCH" = arm64 ] && [ "$host_arch" = aarch64 ]; }; then
    echo "build.sh: вне macOS перекрёстная сборка $ARCH не поддерживается" >&2
    exit 2
  fi
fi

mkdir -p -- "$DEST"

if [ -z "$ONLY" ] || [ "$ONLY" = db ]; then
  if [ -z "$CXX" ]; then
    echo "build.sh: нет C++ компилятора (на macOS нужен clang++ из Xcode Command Line Tools)" >&2
    exit 1
  fi
  echo "[1/3] C++17 (ядро базы) → $DEST/shav-db"
  # shellcheck disable=SC2086
  "$CXX" -O2 -std=c++17 -Wall $arch_cxx -o "$DEST/shav-db" "$ROOT/core-cpp/core.cpp"
fi

if [ -z "$ONLY" ] || [ "$ONLY" = rs ]; then
  if command -v rustc >/dev/null 2>&1; then
    echo "[2/3] Rust (быстрый скан) → $DEST/shav-scan"
    # shellcheck disable=SC2086
    rustc -O --edition 2021 --crate-name shav_scan -C strip=symbols \
      $arch_rs -o "$DEST/shav-scan" "$ROOT/core-rs/src/main.rs"
  else
    echo "build.sh: rustc не найден — Rust-ядро не собрано (SHAV_ENGINE=rs будет недоступен)" >&2
    [ "$ONLY" = rs ] && exit 1
  fi
fi

if [ -z "$ONLY" ] || [ "$ONLY" = py ]; then
  echo "[3/3] Python-ядро → $DEST/shav-core-py"
  install -m 0755 "$ROOT/core-py/shav-core-py" "$DEST/shav-core-py"
  install -m 0644 "$ROOT/core-py/pyengine.py" "$DEST/pyengine.py"
fi

echo "готово: $DEST"
ls -1 "$DEST"
