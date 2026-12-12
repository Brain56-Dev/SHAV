#!/usr/bin/env bash
# build.sh 4.6.4 — улучшенный сборщик/инсталлер ядер shav.
#
#   bash build.sh                 собрать все ядра
#   bash build.sh --only db|rs|py собрать одно ядро
#   bash build.sh --default py|rs|custom:/путь   записать ядро скана по умолчанию в conf
#   bash build.sh --menu          интерактивное меню (сборка + выбор ядра)
#   bash build.sh --list          показать текущее ядро по умолчанию
#
# Ядра: bin/shav-db (C++ — база), bin/shav-scan (Rust — быстрый скан),
# bin/shav-core-py (Python — ФЛАГМАН: скан по умолчанию, эвристики, сеть).
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p bin
CXX=${CXX:-g++}; command -v "$CXX" >/dev/null 2>&1 || CXX=c++

CONF=conf/shav.conf
set_default() {  # $1 — значение engine_default
  case $1 in py|rs|custom:*) ;; *) echo "неизвестное ядро: $1 (py|rs|custom:/путь)" >&2; exit 2 ;; esac
  touch "$CONF"
  if grep -q '^engine_default=' "$CONF"; then
    sed -i "s|^engine_default=.*|engine_default=$1|" "$CONF"
  else
    printf '\n# Ядро скана по умолчанию (поставлено build.sh)\nengine_default=%s\n' "$1" >> "$CONF"
  fi
  echo "→ ядро скана по умолчанию: $1 (conf/shav.conf: engine_default)"
}
show_default() {
  grep -E '^engine_default=' "$CONF" 2>/dev/null | tail -1 || echo "engine_default=py (по умолчанию)"
}

ONLY=""; ACTION=""
while [ $# -gt 0 ]; do
  case $1 in
    --only) ONLY=${2:-}; shift 2 ;;
    --default) [ $# -ge 2 ] || { echo "--default требует py|rs|custom:/путь" >&2; exit 2; }; set_default "$2"; shift 2 ;;
    --list) show_default; exit 0 ;;
    --menu) ACTION=menu; shift ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "неизвестный ключ: $1 (см. bash build.sh --help)" >&2; exit 2 ;;
  esac
done

if [ "$ACTION" = menu ]; then
  echo "== Сборка shav: ядра и ядро по умолчанию =="
  echo "  Ядра скана: py — Python (флагман: эвристики, архивы, кэш, сеть)"
  echo "              rs — Rust (быстрый скан, нужен rustc)"
  echo "  Ядро базы:  db — C++ (verify/статистика/дельты)"
  printf 'Ядро по умолчанию [py/rs/custom:/путь, Enter=py]: '
  read -r ans
  set_default "${ans:-py}"
fi

if [ -z "$ONLY" ] || [ "$ONLY" = db ]; then
  echo "[1/3] C++17 (ядро базы) → bin/shav-db"
  "$CXX" -O2 -std=c++17 -Wall -o bin/shav-db core-cpp/core.cpp
fi
if [ -z "$ONLY" ] || [ "$ONLY" = rs ]; then
  if command -v rustc >/dev/null 2>&1; then
    echo "[2/3] Rust (быстрый скан) → bin/shav-scan"
    rustc -O --edition 2021 --crate-name shav_scan -C strip=symbols -o bin/shav-scan core-rs/src/main.rs
  else
    echo "[2/3] rustc не найден — скан уйдёт на Python-ядро (флагман и так py)" >&2
  fi
fi
if [ -z "$ONLY" ] || [ "$ONLY" = py ]; then
  echo "[3/3] Python (ФЛАГМАН: скан, эвристики, сеть) → bin/shav-core-py"
  install -m 0755 core-py/shav-core-py bin/shav-core-py
  # #121: движок анализа файла — отдельный модуль рядом с ядром
  [ -f core-py/pyengine.py ] && install -m 0644 core-py/pyengine.py bin/pyengine.py || :
  command -v python3 >/dev/null 2>&1 || echo "! python3 не найден" >&2
fi
echo "готово:"; ls -1 bin
