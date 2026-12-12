# Структура проекта shav (6.1)

shav — сигнатурный антивирус для Linux. Ядра разделены по ролям: **Python
сканирует по умолчанию и держит сеть, Rust сканирует быстро, C++ обслуживает
базу, sh связывает всё вместе.** Интерфейсы — TUI (curses) и GUI (GTK4 +
libadwaita; legacy GTK3 в gui/legacy).
С 6.0-alpha появляется **демон shavd** — единая точка доступа клиентов к
истории вердиктов и фоновым операциям (unix-socket, JSON-протокол);
с 6.0-beta скан идёт через serve-ядро Python.

```
shav/
├── shav                  пускач и связка (POSIX sh): CLI-диспетчер, отчёты
│                         (report.awk → JSON/jsonl/порог), карантин, события
│                         плагинов, уведомления, update-check, doctor, gui/tui
├── shav-tui, shav-gui    короткие пускачи интерфейсов
├── lib/
│   ├── quarantine.sh     карантин: QMOV/manifest.db/restore/purge (sh-связка)
│   ├── report.awk        вывод ядра скана → JSON / jsonl / порог --fail-on
│   ├── ed25519.py        подпись и проверка базы (RFC 8032, только stdlib)
│   ├── clamav2shav.py    импорт баз ClamAV (.hsb/.hdb/.ndb/.nsb)
│   ├── dbsources.py      открытые источники: загрузка, парсеры, сборка базы
│   └── dbstore.py        SQLite-хранилище сигнатур: схема, migrate/export, stats
├── core-py/shav-core-py  ядро Python → bin/shav-core-py (скан по умолчанию, сеть)
├── core-rs/src/main.rs   ядро Rust → bin/shav-scan (быстрый скан)
├── core-cpp/core.cpp     ядро базы C++17 → bin/shav-db
├── tui/shav_tui.py       русский TUI (curses, только stdlib)
├── gui/                    GUI GTK4 + libadwaita: main.py (Application),
│                         window.py (NavigationSplitView + Stack), backend.py
│                         (единственный сокет/subprocess), widgets.py
│                         (ColumnView-фабрика), styles.py, pages/ (12 страниц);
│                         legacy/shav_gui.py — старый GTK3-интерфейс
├── tools/coreforge.py    Конструктор ядер (py/rs/cpp, 13 модулей)
├── plugins/              плагины API 2: 62 штуки, shav_on + shav_detect
├── daemon/shavd.py        демон 6.1: unix-socket, JSON, sqlite history,
│                         serve-ядро py (повторный скан ≥2×), actions
│                         (verdicts/events/file_history), подписка, idle-exit
├── db/ conf/ systemd/    база, конфиг, таймеры скана и обновлений
├── assets/               логотип: shav-logo.svg (волк), brand/ — варианты и PNG
├── logs/                 журналы запусков ДДММГГГГ-runN.log (создаётся при работе)
├── tests/ tools/         тест-сьют (25 секций + GUI), mkrelease.sh
├── .github/workflows/    CI: тесты → публикация релиза
└── docs/                 STRUCTURE.md, DEVELOPERS.md, PLUGINS.md
```

## Роли ядер

**bin/shav-core-py (Python 3, stdlib)** — ядро по умолчанию
(`engine_default=py`): обход ФС, sha256, regex по содержимому и имени,
эвристики `entropy/elf/zip/tar/dbl`, sqlite-кэш вердиктов. Единственный
сетевой узел: `net update` (основной URL + зеркала, sha256, Ed25519, дельты,
`.bak`) и `net check` (манифест релиза). Команды: `scan`, `check`, `selftest`,
`version`, `net update|check`. Протокол: `DB / THREAT / SKIP / PROG / DONE / ERR`,
коды 0/1/2, в `DONE` — `core=py`.

**bin/shav-scan (Rust)** — быстрый альтернативный сканер: обход ФС, sha256,
собственная Pike VM для regex, прогресс. Команды: `scan`, `check`, `selftest`,
`version`; протокол тот же, `core=rs`. Включается `SHAV_ENGINE=rs` или
`engine_default=rs`; карантином, сетью и плагинами не занимается.

**bin/shav-db (C++17)** — единственный инструмент базы: `verify` (формат, hex64,
severity, повторы), `stats`, `delta` (+/- строки), `apply`, `dedup`, `selftest`,
`version`. Сканом не занимается; строку базы разбирает справа, чтобы `|` внутри
regex не ломал поля.

**shav (POSIX sh)** — связка: CLI, отчёты, карантин, плагины, уведомления.
Сеть с 2.7.0 не держит — делегирует Python-ядру.

## Демон shavd (6.1)

**daemon/shavd.py** — фоновый демон на asyncio (только stdlib):
- unix-socket `$XDG_RUNTIME_DIR/shav.sock` (по умолчанию `/run/user/<uid>`,
  права 0700), JSON-сообщения по одной строке `\n`-терминатором;
- команды: `ping`, `subscribe` (поток событий), `stats`, `events`,
  `history <sha256>` (паспорт файла), `record`, `scan`, `action`, `shutdown`;
- `scan` через **serve-ядро py** (6.0-beta): демон держит
  `bin/shav-core-py serve` процессом, шлёт JSON по stdin; повторный скан
  быстрее первого (кэш вердиктов), drill EICAR < 5 с; вердикты пишутся в
  историю. `engine=rs` — fallback на CLI-скан;
- sqlite-история `$SHAV_STATE/history.db` (WAL): таблицы `verdicts`,
  `events`, `file_history`;
- самовыход через `--idle` секунд бездействия (по умолчанию 1800).

Управление из CLI: `shav daemon start|status|stop|logs [N]|rpc <json>`,
паспорт файла: `shav history <sha256|md5>`, диагностика: `shav doctor --deep`.
Демон опционален: без него CLI/GUI/TUI работают как раньше (subprocess).

## Версии: связка и ядра

Версия `shav` (например, 4.6.1) — **версия связки**: CLI, карантин, TUI, GUI,
плагины, установка. У ядер своя нумерация, она не повторяет версию связки:

| Ядро | Файл | Версия |
|---|---|---|
| py  | `core-py/shav-core-py` (+ `core-py/pyengine.py`) | 3.0.0 |
| rs  | `core-rs/src/main.rs`  | 0.6.0 |
| cpp | `core-cpp/core.cpp`    | 0.5.1 |

Правило: выпуская релиз связки, версии ядер **не трогаем**. Поднимаем версию
только того ядра, которое действительно менялось, — в его файле (константа и
шапка) и в его выводе `version`. `shav version` печатает связку и каждое ядро
отдельной строкой, чтобы расхождение было видно.

## Интерфейсы

- **TUI** `tui/shav_tui.py` — 19 экранов, реестр 362 действия, 8 тем, палитра
  `^K`, живой скан, экспорт CSV/JSON/TXT/MD. Боковая панель с логотипом,
  `F2` — только значки или значки с названиями (`tui_rail`). Запуск
  `shav-tui` / `shav tui`.
- **GUI** `gui/` — GTK4 + libadwaita (PyGObject), 12 страниц: Сводка, Скан,
  Угрозы, Карантин, База, Журнал, Живой монитор, Лента времени, Паспорт,
  Анатомия, Настройки, О программе. Структура по файлам: `main.py`
  (Application), `window.py` (Adw.NavigationSplitView + Stack), `backend.py`
  (единственный доступ к бэкенду: shavd-socket с fallback на subprocess),
  `widgets.py` (фабрика ColumnView), `protocol.py`, `styles.py`, `pages/*.py`
  (один файл = один экран = один класс с `refresh()`). Ни одна страница не
  вызывает subprocess напрямую. Запуск `shav-gui` / `shav gui`; зависимости:
  `python3-gi`, `gir1.2-gtk-4.0`, `libadwaita` (Debian: `gir1.2-adw-1`).
  Старый GTK3-интерфейс сохранён в `gui/legacy/shav_gui.py` (fallback).
  Smoke: `python3 -m gui.main --smoke` под Xvfb.
- **TUI** (см. выше).

## Потоки данных

- **Скан**: `shav scan` → `scan_core` (py по умолчанию, rs при
  `SHAV_ENGINE=rs`) → `THREAT/PROG/DONE` в буфер → связка: события
  `scan_file`/`on_detect`/`post_scan` плагинам, `--quarantine` →
  `quarantine_add` (QMOV в буфер) → `report.awk` (человек/JSON/jsonl) →
  уведомление → код 0/1/3.
- **База**: `shav db verify|stats|delta|dedup` → `shav-db`; `shav db update`
  (сеть, sha256, Ed25519, зеркала) → Python-ядро → замена файла или
  `shav-db apply` дельты; откат из `.bak` при сбое.
- **Плагины**: связка грузит `plugins/*.sh` и пользовательский каталог
  `${SHAV_PLUGINS:-~/.local/share/shav/plugins}` (или `SHAV_NO_PLUGINS=1`),
  события `init`, `scan_start`, `scan_file`, `on_detect`, `on_quarantine`,
  `post_scan`; каждый обработчик — в подоболочке; находка плагина — через
  `shav_detect` (строка THREAT в отчёт). Управление: `shav plugin ...`.
- **GUI/TUI**: читают `stats --json`, журнал и базу; действия (скан, карантин,
  настройки, обновление) выполняют через пускач.

Собрать: `bash build.sh` (нужны g++ и, для Rust-ядра, rustc).
Установить: `./install.sh --with-timer`. Тесты: `tests/test_all.sh`.
