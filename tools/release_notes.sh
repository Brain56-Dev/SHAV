#!/bin/sh
# tools/release_notes.sh — текст GitHub-релиза shav: инструкция по запуску
# и раздел «Что нового» из CHANGELOG. Зовётся из .github/workflows/release.yml.
#   sh tools/release_notes.sh 4.5.0 .release-notes.md
set -eu
V=${1:?нужна версия}
OUT=${2:?нужен путь к файлу}
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
CH="$ROOT/CHANGELOG.md"

{
  echo "## shav $V"
  echo
  echo "Архив \`shav-$V.tar.gz\`: связка, три ядра (Python/Rust/C++), TUI, GTK4 GUI,"
  echo "база сигнатур, Конструктор ядер и скрипты установки — всё в одном файле."
  echo
  echo "### Запуск без установки"
  echo '```sh'
  echo "tar -xzf shav-$V.tar.gz"
  echo "cd SHAV"
  echo "./shav version            # версии связки и ядер"
  echo "./shav selftest           # самопроверка всех ядер"
  echo "./shav scan ~/Downloads   # скан каталога"
  echo "./shav tui                # консольный интерфейс"
  echo "./shav gui                # GTK4 + libadwaita (если есть python3-gi)"
  echo '```'
  echo
  echo "Rust и C++ ядра в архив не входят: они собираются на месте через \`./build.sh\`"
  echo "(нужны g++ и rustc). Python-ядро работает сразу, если есть \`python3\` (3.8+)."
  echo
  echo "### Готовые пакеты"
  echo
  echo "Собраны из архива этого релиза и проверены установкой в чистых системах"
  echo "(Arch Linux; Debian stable; Ubuntu 24.04): \`shav version\`, \`shav selftest\`,"
  echo "\`shavd\`, TUI и GTK4 GUI."
  echo
  echo '```sh'
  echo "# Arch Linux x86_64"
  echo "sudo pacman -U ./shav-$V-1-x86_64.pkg.tar.zst"
  echo
  echo "# Debian / Ubuntu amd64"
  echo "sudo apt install ./shav_$V-1_amd64.deb"
  echo '```'
  echo
  echo "Целостность: \`sha256sum -c SHA256SUMS\` (пакеты перечислены там же)."
  echo
  echo "### Установка в систему"
  echo '```sh'
  echo "./install.sh              # в ~/.local/bin (без root)"
  echo "./install.sh --system     # в /usr/local (нужен root)"
  echo "shav doctor               # что доступно: ядра, GUI, таймеры"
  echo '```'
  echo
  echo "### База сигнатур"
  echo '```sh'
  echo "shav net sources          # открытые источники и зеркала"
  echo "shav net doctor           # проверить доступность адресов"
  echo "shav net fetch            # скачать сырьё"
  echo "shav net build            # собрать базу (дедуп, манифест, подпись)"
  echo "shav db migrate           # перевести базу в SQLite"
  echo "shav db verify            # проверить целостность"
  echo '```'
  echo
  echo "### Проверки этого релиза"
  SEC=$(grep -c '^echo "== ' "$ROOT/tests/test_all.sh" 2>/dev/null || echo "?")
  echo "Полный сьют ($SEC секций + GUI-смоук) проходит на CI перед публикацией:"
  echo "\`bash tests/test_all.sh\`. Контрольные суммы — в \`SHA256SUMS\`."
  echo
  if [ -r "$CH" ] && grep -q "^## $V " "$CH"; then
    echo "### Что нового"
    echo
    awk -v v="## $V " '
      index($0, v) == 1 {on = 1; next}
      on && /^## / {exit}
      on {print}
    ' "$CH"
  fi
} > "$OUT"
echo "release notes: $OUT"
