# shav 4.2.0 — собственный антивирус

Сигнатурный сканер для Linux (Arch и любой systemd-user): три ядра, карантин,
плагины, русский TUI и лёгкий GTK3 GUI. Пускач `shav` не зависит от ядра и
интерфейса.

- **bin/shav-core-py** — Python 3 (stdlib), ядро по умолчанию: скан, эвристики,
  кэш вердиктов и вся сеть (обновление базы, зеркала, Ed25519, дельты).
- **bin/shav-scan** — Rust: быстрый альтернативный скан (`SHAV_ENGINE=rs`).
- **bin/shav-db** — C++17: проверка, статистика, дельты и дедуп базы.
- **shav** — POSIX sh-связка: CLI, отчёты, карантин, плагины, уведомления.
- **TUI** — curses, 18 экранов и 353 действия; **GUI** — GTK3, 8 экранов.

## Быстрый старт
```bash
./build.sh                  # bin/shav-core-py, bin/shav-db, bin/shav-scan
./install.sh --with-timer   # ~/.local без root + таймер по пятницам
shav doctor                 # проверка окружения
shav-tui                    # консольный интерфейс
shav-gui                    # графический интерфейс (GTK3)
```

Для GUI нужны GTK3 и PyGObject: в Arch — `python-gobject gtk3`, в Debian/Ubuntu —
`python3-gi gir1.2-gtk-3.0`. Без них остальные режимы работают как обычно.

## CLI
```
shav scan <путь> [--quarantine] [--progress]     сканировать
shav scan <путь> --jobs 4 --incremental FILE     параллельно и по изменениям
shav check <файл>                                один файл
shav db info | add-hash | add-sig | add-name | update
shav db build --src DIR | verify | stats | delta | dedup | rollback | keygen | sign
shav net sources | doctor [URL] | update | fetch | build
shav quarantine list | restore <id> | purge
shav stats [--json] · conf list|get|set · update-check [--json]
shav selftest | doctor | tui | gui | forge | engine | version
```

## Сборка и pacman
```bash
./build.sh            # rustc не обязателен: без него скан идёт через Python
makepkg -si           # из каталога архива; или ./install.sh --system
```
`PKGBUILD` ставит все три ядра, TUI, GUI и Конструктор.

## Пути
конфиг `~/.config/shav/shav.conf` · база `~/.local/share/shav/db/signatures.db` ·
карантин и журналы `~/.local/state/shav`. Первый запуск сам сеет конфиг и базу,
существующее не перезаписывает. Пускач и GUI понимают `SHAV_CONF`, `SHAV_DB`
(каталог), `SHAV_STATE`.

## Таймер
```bash
systemctl --user enable --now shav-scan.timer   # пятница 03:00, догоняет пропуски
journalctl --user -u shav-scan.service          # логи
```

## Структура
```
shav, shav-tui, shav-gui   пускачи (CLI, TUI, GUI)
build.sh, install.sh       сборка и интеграция
PKGBUILD                   пакет для pacman
core-py/shav-core-py       ядро Python: скан по умолчанию, эвристики, сеть
core-rs/src/main.rs        ядро Rust: быстрый скан (свой mini-regex Pike VM)
core-cpp/core.cpp          ядро C++17: обслуживание базы
lib/                       связка: карантин, report.awk, ed25519, ClamAV
db/signatures.db           база (2 хэша, 4 regex, 1 имя)
conf/shav.conf             настройки (engine_default=py)
plugins/*.sh               плагины: init/scan_file/on_detect/post_scan
systemd/                   юниты таймеров скана и обновления базы
tui/shav_tui.py            TUI (curses, stdlib)
gui/shav_gui.py            GUI (GTK3/PyGObject, stdlib + gi)
tools/coreforge.py         Конструктор ядер (py/rs/cpp)
obsidian/shav-vault        база знаний проекта (Obsidian)
```

Подробности — `docs/STRUCTURE.md`.

## Ограничения
Сигнатурный детект и простые эвристики: без распаковщиков «всё в память»,
эмуляции и руткит-детекта. Лицензия MIT (LICENSE).

## Отчёты и автоматизация
```sh
shav scan ~/Downloads --json                 # отчёт JSON в stdout
shav scan / --json --fail-on high            # код 3, если есть находка >= high
shav scan ~ /etc --json                      # несколько путей в одном отчёте
shav check arch.tar.gz --json                # проверка одного файла
shav stats [--json]                          # база, карантин, журнал сканов
shav db stats                                # сигнатуры по типам/severity, дубликаты
shav conf list | get KEY | set KEY=VALUE     # конфиг без редактора
shav update-check [--json]                   # сверить версию с сервером релизов
```

`--json` даёт один объект: `paths`, `scanned`, `skipped`, `threats`,
`quarantined`, `by_severity`, `findings[]` (path/name/severity/type/detail,
`quarantine_id` при карантине) и `ok`. `core` показывает реально работавшее ядро.

Каждый скан дописывает строку в журнал `~/.local/state/shav/logs/scan.jsonl`
(JSON Lines) — по нему `shav stats` и экран «Журнал» считают сканы и находки.
Отключить: `--no-log`.

## Подписи, дельты, зеркала, ClamAV
```sh
shav db keygen ~/.config/shav/db_sign.key    # пара ключей Ed25519
shav db sign db/signatures.db                # -> signatures.db.sig рядом с базой
shav db update --delta                       # дельта вместо полной базы
shav import-clamav ~/clam/*.hsb ~/clam/*.ndb --severity high --merge
```
Ключи `conf/shav.conf`: `db_update_mirrors`, `db_update_pubkey` (hex64),
`notify_cmd` / `notify_on` (текст в `$SHAV_NOTIFY_MSG`), `engine_default`,
`scan_heuristics` (entropy/elf/zip/tar/dbl/pe/script/zipbomb), `scan_cache`.

## Открытые источники (4.0.0)
`lib/dbsources.py` собирает базу из открытых наборов: ClamAV (`main`, `daily`,
`bytecode` — `.cvd`/`.cld` и распакованные `.hdb/.hsb/.ndb/.mdb`), MalwareBazaar,
ThreatFox, URLhaus, Feodo Tracker, OpenPhish.
```sh
shav net sources                       # что умеем и откуда качать
shav net doctor                        # HEAD-проверка адресов и зеркал (код, мс, размер)
shav net fetch --src ~/.cache/shav-dbs # скачать сырьё (повторы, докачка, gzip, лимит)
shav net build --src ~/.cache/shav-dbs # собрать базу: дедуп, лимиты, манифест
shav db build --src DIR --sign ~/.config/shav/db_sign.key
```
Типы сигнатур: `H` sha256 · `M` md5 · `B` байтовый образец (hex/`??`) ·
`R` regex содержимого · `F` regex имени. Импорт идёт локально: наборы не
распространяются вместе с shav, соблюдайте лицензии источников.

## GUI
`shav-gui` или `shav gui` — одно окно, светлая тема, восемь экранов: Сводка,
Скан с живым прогрессом и таблицей находок, Угрозы, Карантин (восстановление и
очистка), База (просмотр, поиск, verify/update), Журнал, Настройки (правка
`shav.conf`), О программе. Вся работа — через CLI `shav`, поэтому GUI не
дублирует логику ядер. Скриншот-режим для разработки:

```sh
GDK_BACKEND=x11 xvfb-run -a python3 gui/shav_gui.py --smoke --shots /tmp/shav-shots
```

## AUR
PKGBUILD в корне готов к отправке:
```bash
git clone https://aur.archlinux.org/shav.git && cp PKGBUILD shav/ && cd shav \
  && makepkg --printsrcinfo > .SRCINFO && git add -A \
  && git commit -m "4.2.0" && git push
```

## История изменений
Полный список — в [CHANGELOG.md](CHANGELOG.md).
- **4.2.0** — TUI: цветной статус-бар (зелёный/жёлтый/красный, синий — доступно
  обновление), подробная сводка из шести карточек, экран «Сеть и источники».
- **4.1.0** — база сигнатур переехала в SQLite (`lib/dbstore.py`): индексы,
  миграция из текста и обратная выгрузка, `shav db migrate|export-text|vacuum`,
  чтение sqlite прямо ядром скана.
- **4.0.0** — сеть и открытые источники сигнатур, новые типы сигнатур (md5,
  байтовые образцы), параллельный и инкрементальный скан, PE/скрипт/zipbomb
  эвристики, `shav net`.
- **3.0.1** — аудит: гонка первого запуска, коллизия имён в карантине,
  восстановление путей с `|`, учёт пропущенных файлов.
