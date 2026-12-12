# shav 6.2.2 — собственный антивирус

Сигнатурный сканер для Linux (Arch и любой systemd-user): три ядра, карантин,
плагины, русский TUI и GUI на GTK4 + libadwaita. Пускач `shav` не зависит от
ядра и интерфейса.

- **bin/shav-core-py** — Python 3 (stdlib), ядро по умолчанию: скан, эвристики,
  кэш вердиктов и вся сеть (обновление базы, зеркала, Ed25519, дельты).
- **bin/shav-scan** — Rust: быстрый альтернативный скан (`SHAV_ENGINE=rs`).
- **bin/shav-db** — C++17: проверка, статистика, дельты и дедуп базы.
- **shav** — POSIX sh-связка: CLI, отчёты, карантин, плагины, уведомления.
- **TUI** — curses, 19 экранов и 362 действия, боковая панель с логотипом
  (`F2` — только значки или значки с названиями); **GUI** — GTK4 + libadwaita,
  12 страниц (сводка, скан, угрозы, карантин, база, журнал, живой монитор,
  лента времени, паспорт, анатомия, настройки, о программе), тёмная тема.
- **Логотип** — пиксельная морда волка в бейдже: `assets/shav-logo.svg`;
  варианты — `assets/brand/` (`wolf-a` графит, `wolf-b` бейдж, `wolf-c`
  ледяной). Ставится в меню и на рабочий стол.
- **Версии ядер — свои:** связка 6.2.2, `shav-core-py` 2.2.0, `shav-scan`
  0.5.1, `shav-db` 0.5.1. Релиз связки версии ядер не поднимает — только то
  ядро, которое менялось. `shav version` печатает все четыре.

## Быстрый старт
```bash
./build.sh                  # bin/shav-core-py, bin/shav-db, bin/shav-scan
./install.sh --with-timer   # ~/.local без root + таймер по пятницам
./install.sh --with-deps    # (опционально) установить зависимости GUI через sudo
shav doctor                 # проверка окружения
shav-tui                    # консольный интерфейс
shav-gui                    # графический интерфейс (GTK4 + libadwaita)
```

Для GUI нужны GTK4, libadwaita и PyGObject: в Arch — `python-gobject gtk4
libadwaita`, в Debian/Ubuntu — `python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`,
в Fedora — `python3-gobject gtk4 libadwaita`. Либо один раз
`./install.sh --with-deps` — установит их сам через sudo. Без них остальные
режимы работают как обычно.

## Готовые пакеты

В GitHub Releases рядом с архивом исходников публикуются установочные пакеты,
собранные из архива того же релиза. Контрольные суммы — в `SHA256SUMS`.

```bash
# Arch Linux x86_64
sudo pacman -U ./shav-<версия>-1-x86_64.pkg.tar.zst

# Debian / Ubuntu amd64 (зависимости GTK4 — в Recommends)
sudo apt install ./shav_<версия>-1_amd64.deb
```

Пакет ставит `shav` в `/usr/bin`, ядра и данные — в `/usr/lib/shav` и
`/usr/share/shav`; конфиг, база и карантин создаются при первом запуске в
`~/.config/shav`, `~/.local/share/shav` и `~/.local/state/shav`.
Перед публикацией пакеты проверяются установкой в чистых системах
(Arch Linux, Debian stable, Ubuntu 24.04): `shav version`, `shav selftest`,
`shavd`, TUI и GTK4 GUI.

Собрать пакет самому: `sh tools/mkarch.sh` (в Arch) и `sh tools/mkdeb.sh`
(в Debian/Ubuntu, после `bash build.sh`).

## Удаление

Ручная установка:

```bash
./install.sh --uninstall --dry-run   # показать план, ничего не менять
./install.sh --uninstall             # удалить программу, данные остаются
```

Из установленной копии:

```bash
shav uninstall --dry-run             # путь, версия, префикс и затрагиваемые файлы
shav uninstall                       # удалить только эту копию в её префиксе
shav uninstall --purge-data          # вместе с конфигом, базой и карантином
```

Пакетную установку удаляет менеджер пакетов — `sudo apt remove shav` или
`sudo pacman -R shav`; `shav uninstall` в этом случае только подскажет команду
и ничего не тронет. Если копий несколько, `shav version` и `shav doctor`
показывают, какая запущена и что ещё есть в `PATH`.

## CLI
```
shav scan <путь> [--quarantine] [--progress]     сканировать
shav scan <путь> --profile fast|deep             fast: хэши и имена, deep: полный разбор
shav scan <путь> --jobs 4 --incremental FILE     параллельно и по изменениям
shav check <файл>                                один файл
shav db info | add-hash | add-sig | add-name | update
shav db build --src DIR | verify | stats | delta | dedup | rollback | keygen | sign
shav net sources | doctor [URL] | update | fetch | build
shav quarantine list | restore <id> | purge
shav stats [--json] · conf list|get|set · update-check [--json]
shav logs path | list | tail | open | clean          журналы запусков
shav daemon start | status | stop | logs [N]        демон shavd (6.1)
shav history <sha256|md5>                           паспорт файла (демон)
shav selftest | doctor [--deep] | tui | gui | forge | engine | version
```

## Профили скана и сравнение движков

`--profile fast` проверяет только дешёвые признаки (sha256, md5, байтовые
образцы, имена файлов), `--profile deep` (по умолчанию) добавляет regex по
содержимому, эвристики и скан архивов. Профиль по умолчанию задаётся ключом
`scan_profile` в конфиге; ядро и профиль печатаются в строке `DONE`.

Сравнить движки на одном корпусе:

```bash
python3 tools/compare_engines.py --json compare.json
```

Инструмент строит детерминированный корпус (чистые файлы, EICAR, архив с
EICAR, высокоэнтропийный и пустой файлы, файл без прав чтения), прогоняет
py/rs в профилях fast/deep и сравнивает находки по паре «файл + правило».
Известные различия (архивы, эвристики, fast-профиль) объясняются в отчёте;
необъяснённые расхождения дают код возврата 1.

## Демон shavd (6.1)

`shav daemon start` поднимает фоновый демон `daemon/shavd.py` (unix-socket,
JSON-протокол, sqlite-история вердиктов). Сканирование идёт через
**serve-ядро Python** (6.1): демон держит `bin/shav-core-py serve`
процессом, повторный скан быстрее первого, drill EICAR < 5 с.
`shav history <sha256>` показывает паспорт файла (первый/последний раз,
изменения, доверие), `shav doctor --deep` проверяет демон. Демон опционален:
без него всё работает как раньше.
Подробности — `docs/architecture-6.0.md` и `docs/roadmap-6.0.md`.

## Журналы запусков
Каждый запуск пишет `logs/ДДММГГГГ-runN.log` (дата и номер запуска за день):
шапка, строки `cmd`, `scan`, `err`, `exit`. Каталог — `logs/` рядом с
комплектом, иначе `~/.local/state/shav/logs`; переопределяется `log_dir` в
конфиге и `SHAV_LOGDIR`. Ключи: `log_enabled` (1/0), `log_level` (info/debug),
`log_keep` (сколько файлов хранить). Смотреть: `shav logs list` и
`shav logs tail 50`; открыть: `shav logs open`.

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
db/signatures.db           база: ~2.6 тыс. сигнатур из открытых IOC (4.6.4-signatures)
conf/shav.conf             настройки (engine_default=py)
plugins/*.sh               плагины API 2: 62 штуки, события и хелперы
systemd/                   юниты таймеров скана и обновления базы
tui/shav_tui.py            TUI (curses, stdlib)
gui/main.py               GUI (GTK4/libadwaita, 12 страниц, backend + shavd)
assets/shav-logo.svg       логотип: пиксельный волк в бейдже (варианты — assets/brand/)
tools/coreforge.py         Конструктор ядер (py/rs/cpp)
docs/                      документация: разработчику, плагины, структура
obsidian/shav-vault        база знаний проекта (Obsidian)
```

Подробности — `docs/STRUCTURE.md`, `docs/DEVELOPERS.md`, `docs/PLUGINS.md`;
wiki проекта: <https://github.com/Brain56-Dev/SHAV/wiki>.

## Плагины (4.5.0)

62 плагина в каталоге `plugins/`: журналы JSONL/CSV, аудит и метрики,
уведомления (рабочий стол, терминал, Telegram, Slack, вебхук, почта), отчёты
Markdown/HTML, политики (авто-карантин, бэкап, блокировка, лимит уведомлений),
интеграции (Prometheus, Nagios, journald, syslog).

```sh
shav plugin list             # каталог с версиями и состоянием
shav plugin off mail_alert   # выключить без удаления файла
shav plugin doctor           # проверка каталогов и метаданных
```

Свой плагин — файл `*.sh` с шапкой `# shav-plugin:` и функцией-обработчиком:

```sh
#!/bin/sh
# shav-plugin: name=my_hook
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Мой хук
shav_plugin_my_on_detect() {
  shav_log my_hook "находка: $2 в $1 ($3)"
}
shav_on on_detect shav_plugin_my_on_detect
```

Полное руководство — [`docs/PLUGINS.md`](docs/PLUGINS.md) и wiki «Plugin-API».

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
`shav-gui` или `shav gui` — графический интерфейс на **GTK4 + libadwaita**
(тёмная тема по умолчанию): 12 страниц — Сводка, Скан, Угрозы, Карантин,
База, Журнал, Живой монитор, Лента времени, Паспорт, Анатомия, Настройки,
О программе. Данные GUI получает через единый бэкенд (`gui/backend.py`):
сначала `shavd` по unix-socket (JSON-протокол), при его отсутствии —
запасной путь через CLI `shav`. GUI не дублирует логику ядер.

Нужны GTK4, libadwaita и PyGObject (`python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`
в Debian/Ubuntu, `python-gobject gtk4 libadwaita` в Arch). Проще всего:
один раз `./install.sh --with-deps`.

Проверка реального окна (разработка):
```sh
GDK_BACKEND=x11 xvfb-run -a python3 -m gui.main --smoke
```
`--smoke` строит настоящее главное окно со всеми 12 страницами и завершается
по таймеру; исключение при активации — ошибка, а не успешный пропуск.

### GTK3 legacy
Старый интерфейс на GTK3 сохранён в `gui/legacy/shav_gui.py` как запасной
вариант: он запускается, только когда GTK4 недоступен. В нём восемь экранов
(Сводка, Скан, Угрозы, Карантин, База, Журнал, Настройки, О программе),
светлая тема, скан с живым прогрессом и таблицей находок. Новый функционал
(демон, паспорт, анатомия) в legacy-версии отсутствует.

## AUR
PKGBUILD в корне готов к отправке:
```bash
git clone https://aur.archlinux.org/shav.git && cp PKGBUILD shav/ && cd shav \
  && makepkg --printsrcinfo > .SRCINFO && git add -A \
  && git commit -m "6.2.2" && git push
```

## История изменений
Полный список — в [CHANGELOG.md](CHANGELOG.md).
- **4.5.0** — мини-глобальное обновление: `shav plugin new` (заготовка
  плагина), фильтры каталога (`--tags`, `--enabled`, `--user`), TUI-экран
  плагинов с пользовательским каталогом и переключателем `t`.
- **4.3.1** — ещё 30 плагинов (всего 62): детект поверх ядра (упакованный и
  скрытый ELF, shebang, «скачал-и-запустил», setuid, автозапуск), отчёты SARIF
  и JUnit для CI, JSON-отчёт и HTML-дашборд, интеграции Discord/Matrix/ntfy/
  Gotify/GitHub, метрики StatsD/InfluxDB/Zabbix, проверка карантина.
- **4.3.0** — плагины API 2 (метаданные, события `scan_start`/`on_quarantine`,
  хелперы, изоляция обработчиков), команда `shav plugin list|info|on|off|doctor`,
  каталог из 32 плагинов, документация `docs/DEVELOPERS.md` и `docs/PLUGINS.md`,
  wiki проекта.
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
