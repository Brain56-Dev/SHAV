# Разработчику shav

Документ для тех, кто меняет сам shav: архитектура, протоколы, форматы,
сборка, тесты и релизы. Плагины описаны отдельно — [`docs/PLUGINS.md`](PLUGINS.md).

## 1. Что такое shav

Сигнатурный антивирус для Linux: обход файловой системы, поиск по sha256/md5,
байтовым и regex-сигнатурам, эвристики, карантин, журналы, отчёты, сеть для
обновления базы и работы с открытыми источниками. Интерфейсы — CLI, TUI
(curses), GUI (GTK4 + libadwaita) и legacy-GUI (GTK3). Всё написано на POSIX sh
+ Python 3 (stdlib) + Rust + C++17; ни одна часть не требует демона (демон
shavd — опциональный слой для истории вердиктов и фоновых операций).

Принципы, которые стоит сохранять при изменениях:

1. **Связка ничего не сканирует.** `shav` разбирает аргументы, вызывает ядро,
   собирает `THREAT`/`DONE`, применяет карантин, плагины и отчёты.
2. **Ядра не знают друг о друге.** Они общаются с связкой одним текстовым
   протоколом и ничего не пишут в stdout, кроме него.
3. **Всё работает без сети.** Сеть — отдельный слой (`net`, `update-check`),
   любая операция имеет офлайн-ветку.
4. **Формат базы — текст.** SQLite (`lib/dbstore.py`) — опция: C++-ядро и ядра
   Конструктора получают текстовую выгрузку `$DBFILE.txt`.
5. **Никаких зависимостей сверх stdlib**, кроме rustc/g++ для пересборки ядер
   и PyGObject + GTK4 + libadwaita для GUI (`install.sh --with-deps` ставит их
   сам; без них работают CLI/TUI/ядра).

## 2. Структура репозитория

```
shav                     пускач и связка (POSIX sh)
shav-tui, shav-gui       короткие пускачи интерфейсов
lib/                     sh-библиотеки и python-модули:
  quarantine.sh          карантин: QMOV, manifest.db, restore, purge
  report.awk             вывод ядра → человек / JSON / jsonl / порог --fail-on
  ed25519.py             подпись и проверка базы (RFC 8032, stdlib)
  clamav2shav.py         импорт баз ClamAV
  dbsources.py           открытые источники: загрузка, парсеры, сборка
  dbstore.py             SQLite-хранилище сигнатур
core-py/shav-core-py     ядро Python (скан по умолчанию, сеть)
core-rs/src/main.rs      ядро Rust (быстрый скан)
core-cpp/core.cpp        ядро базы C++17
tui/shav_tui.py          TUI на curses (только stdlib)
gui/                     GUI GTK4 + libadwaita:
  gui/main.py            точка входа (Adw.Application, --smoke)
  gui/window.py          ShavWindow: NavigationSplitView + Stack, 12 страниц
  gui/backend.py         единственная связь с бэкендом (unix-socket shavd → CLI)
  gui/widgets.py         фабрики виджетов (карточки, ColumnView, бейджи)
  gui/styles.py          тёмная тема по умолчанию, CSS поверх libadwaita
  gui/pages/             12 страниц (dashboard, scan, threats, ...)
  gui/legacy/shav_gui.py старый GTK3 GUI (fallback при отсутствии GTK4)
tools/coreforge.py       Конструктор ядер (py/rs/cpp, модули)
tools/mkrelease.sh       каталог релиза (tar.gz, база, SHA256SUMS)
tools/release_notes.sh   текст GitHub-релиза с инструкцией по запуску
plugins/                 плагины API 2 (см. docs/PLUGINS.md)
db/ conf/ systemd/       база, конфиг, юниты и таймеры
tests/                   тест-сьют (19 секций + GUI-смоук)
docs/                    документация
.github/workflows/       CI: сборка, тесты, публикация релиза
```

## 3. Точки входа

| Команда | Что происходит |
|---|---|
| `shav scan <путь>...` | `scan_core` → буфер `THREAT/DONE` → плагины → `report.awk` → журнал, уведомление, код |
| `shav check <файл>` | `scan_core check` для одного файла, без обхода каталога |
| `shav db ...` | C++-ядро (`info/add/verify/stats/delta/dedup`) или SQLite (`lib/dbstore.py`) по формату файла |
| `shav net ...` | Python-ядро: `doctor`, `sources`, `update`, `fetch`, `build` |
| `shav plugin ...` | связка: каталог, включение/выключение, доктор |
| `shav tui` / `shav gui` | `exec python3 tui/shav_tui.py`; GUI: `python3 -m gui.main` (GTK4) или legacy `gui/legacy/shav_gui.py` (GTK3) |
| `shav selftest` | self-тесты всех трёх ядер |
| `shav doctor` | диагностика окружения |
| `shav stats [--json]` | сводка: база, карантин, журнал |

Диспетчер — цепочка `if [ "$cmd" = ... ]` в конце `shav`; новые команды
добавляются туда же и в `usage()`.

## 4. Протокол ядер

Ядро скана печатает строки с табуляцией, по одной на событие:

```
DB     <путь к базе> <сигнатур>
PROG   <файл>                 прогресс (только при --progress)
THREAT <файл> <имя> <опасность> <тип> <детали>
SKIP   <файл> <причина>
ERR    <сообщение>
DONE   scanned=N skipped=N threats=N seconds=S core=py|rs
```

- `THREAT` — шесть полей; `тип` ∈ `hash|content|heuristic|plugin`.
- `DONE` — всегда последняя строка; по ней связка считает итоги.
- Коды выхода: `0` — чисто, `1` — находки, `2` — ошибка, `3` — сработал
  `--fail-on` (ставит связка, не ядро).
- Любая строка, кроме перечисленных, считается мусором и игнорируется
  отчётом; плагины не должны писать в stdout.

Ядро базы (`shav-db`) отвечает на `verify|stats|delta|dedup|selftest`
текстовыми отчётами; формат `verify` — строки `E|…`/`total=…`, его разбирает
`sh_db_verify`.

## 5. База сигнатур

### 5.1. Текстовый формат

```
# комментарий
H|sha256-hex64|Имя|severity
M|md5-hex32|Имя|severity
B|hex-образец с ??|Имя|severity
R|регулярное выражение|Имя|severity
F|подстрока имени|Имя|severity
```

`severity` ∈ `low|medium|high|critical`. Поле `value` может содержать `|`
(regex) — все парсеры обязаны разбирать строку справа, отрезая `severity`,
`name`, `type`.

### 5.2. SQLite

`lib/dbstore.py` — стандартная библиотека `sqlite3`, режим WAL:

```sql
meta(key TEXT PRIMARY KEY, value TEXT);
sigs(kind TEXT, value TEXT, name TEXT, severity TEXT,
     source TEXT, added TEXT, UNIQUE(kind, value));
```

Команды: `migrate`, `export-text`, `text-view`, `build`, `info`, `stats`,
`verify`, `dedup`, `add`, `delta`, `apply`, `vacuum`, `count`.
Связка выбирает реализацию по первым 16 байтам файла (`SQLite format 3`).

При миграции старая база остаётся `.bak`, текстовая выгрузка — `.txt`;
C++-ядро и ядра Конструктора получают `.txt` через `db_text_view`.

## 6. Сеть и источники

- `lib/dbsources.py` — восемь источников: ClamAV `main/daily/bytecode`
  (`.cvd/.cld/.hdb/.hsb/.ndb/.mdb`), MalwareBazaar, ThreatFox, URLhaus,
  Feodo, OpenPhish. Зеркала, повторы, докачка `Range`, gzip, ETag-кэш,
  офлайн-режим, лимиты на источник и всего, манифест, подпись Ed25519.
- `net doctor` проверяет HEAD-запросами адреса зеркал.
- `net fetch` качает сырьё в `$SHAV_STATE/dbsrc`, `net build` собирает базу
  с дедупликацией и манифестом.
- Обновление готовой базы (`net update`) делает Python-ядро: основной URL,
  зеркала, sha256, `.sig` (если задан `db_update_pubkey`), режим `--delta`.

## 7. Конфигурация и состояние

| Путь | Что |
|---|---|
| `~/.config/shav/shav.conf` | настройки `key=value` (см. `conf/shav.conf`) |
| `~/.local/share/shav/db/signatures.db` | база сигнатур |
| `~/.local/state/shav/quarantine/` | карантин: файлы + `manifest.db` |
| `~/.local/state/shav/logs/` | `scan.jsonl`, `plugins.log`, `threats.*`, `audit.log` |
| `~/.local/state/shav/verdicts.cache` | кэш вердиктов Python-ядра |
| `~/.local/state/shav/plugins/` | состояние плагинов: `index`, `disabled` |

Переопределяются переменными `SHAV_CONF`, `SHAV_DB`, `SHAV_STATE`; каталог
комплекта — `SHAV_HOME`. Тесты используют временные каталоги, чтобы не
трогать пользовательские данные.

## 8. Карантин

`lib/quarantine.sh`: `quarantine_add <файл> <имя>` печатает `QMOV <файл> <id>`
в stdout (попадает в отчёт) и сообщение в stderr; манифест — `id|оригинал|имя|время`,
разбор справа, потому что оригинал может содержать `|`. `restore` возвращает
файл (`<имя>.restoredN`, если путь занят), `purge` удаляет каталог.
Идентификатор — `<unix-time>-<безопасное имя>`; коллизии разрешаются суффиксом `x`.

## 9. Плагины

API 2 — `shav_on <событие> <функция>`, события `init`, `scan_start`,
`scan_file`, `on_detect`, `on_quarantine`, `post_scan`; хелперы `shav_log`,
`shav_cfg`, `shav_have`, `shav_notify`, `shav_json_str`, `shav_detect`.
Каждый обработчик выполняется в подоболочке; состояние — только через файлы.
Полное руководство — [`docs/PLUGINS.md`](PLUGINS.md).

## 10. Интерфейсы

- **TUI** (`tui/shav_tui.py`): 19 экранов, 359 действий, 8 тем, палитра `^K`,
  статус-бар (ok/warn/err, формат базы, доступное обновление), живой скан,
  экспорт CSV/JSON/TXT/MD. Только stdlib + curses.
- **GUI** (`gui/`): GTK4 + libadwaita, 12 страниц, тёмная тема; данные — только
  через `gui/backend.py` (unix-socket shavd, fallback на CLI). legacy
  `gui/legacy/shav_gui.py` — GTK3, 8 экранов, работает через CLI. Смоук:
  `python3 -m gui.main --smoke` (или под Xvfb).

Оба интерфейса читают `shav stats --json`, журнал и базу; действия выполняют
через пускач, чтобы правила (карантин, плагины, отчёты) были едиными.

## 11. Конструктор ядер

`tools/coreforge.py` собирает своё ядро из модулей (py/rs/cpp): скан,
эвристики, отчёты, кэш и т. п. Результат — исполняемый файл, который связка
запускает как `engine_default=custom:<путь>` или `SHAV_ENGINE=custom:<путь>`.
Контракт тот же: протокол `THREAT/DONE`.

## 12. Сборка

```sh
bash build.sh                 # bin/shav-db (C++), bin/shav-scan (Rust), bin/shav-core-py
./install.sh                  # в ~/.local/bin
./install.sh --system         # в /usr/local (root)
./install.sh --with-timer     # плюс systemd-таймер еженедельного скана
```

Python-ядро — единственное обязательное: без него нет ни скана по умолчанию,
ни сети. Rust и C++ нужны для быстрого скана и работы с базой; при отсутствии
бинарника связка деградирует с понятным сообщением.

## 13. Тесты

```sh
bash tests/test_all.sh
```

19 секций: ed25519, импорт ClamAV, ядро базы (дельты, dedup), selftest ядер,
связка (скан `--json`, карантин), Python-ядро и эвристики, выбор ядра, TUI
smoke, GUI-смоук (если есть GTK), регрессии первого запуска и путей с `|`,
открытые источники и потоки, SQLite, статус-бар TUI, плагины.

Правила для новых тестов:

- временные каталоги в `$TMPDIR`, никаких записей в `$HOME`;
- проверять поведение, а не реализацию: код выхода, строки протокола, файлы;
- новая функциональность → новая секция с комментарием версии.

## 14. Релиз

1. Поднять версию связки: `shav`, TUI, GUI, `CHANGELOG.md`, `README.md`,
   `docs/STRUCTURE.md`. **Версии ядер (`core-py`, `core-rs`, `core-cpp`) не
   поднимаем вместе со связкой** — у них своя нумерация (см. STRUCTURE,
   «Версии: связка и ядра»). Версию ядра меняем только если менялось само
   ядро.
2. Записать раздел в `CHANGELOG.md` (`## 4.6.1 — …`).
3. Коммит, PR, merge в `main`.
4. Тег `v4.6.1` и push тега — GitHub Actions соберёт ядра, прогонит сьют,
   соберёт `dist/`, сгенерирует текст релиза (`tools/release_notes.sh`) и
   опубликует Release с архивом `shav-4.6.1.tar.gz`, базой и `SHA256SUMS`.
5. Обновить wiki (`docs/` → wiki-страницы) и граф Obsidian.

## 15. Стиль кода

- `shav` и `lib/*.sh` — POSIX sh: без `[[ ]]`, массивов и `local`; проверка
  `shellcheck` приветствуется; все внешние вызовы — с `--` и `2>/dev/null`.
- Python — stdlib, без сторонних пакетов; функции короткие, ошибки — через
  `die()`/исключения с понятным текстом.
- Сообщения пользователю — по-русски, ключи конфига и протокол — латиницей.
- Никаких секретов в коде и логах.

## 16. Отладка

```sh
sh -x ./shav scan ~/Downloads      # трассировка связки
SHAV_ENGINE=py ./shav scan . --json
SHAV_NO_PLUGINS=1 ./shav scan .    # исключить плагины
SHAV_PLUGIN_TIMING=1 ./shav scan . # время хуков → logs/hook_times.log
SHAV_PLUGIN_DEBUG=1 ./shav scan .  # события плагинов → logs/event_trace.log
./shav doctor                      # что доступно в окружении
./shav db info && ./shav db verify # состояние базы
```

Если ядро ведёт себя странно, сравните с Python-ядром:
`SHAV_ENGINE=rs ./shav scan . --json` против `SHAV_ENGINE=py`. Расхождение —
баг в ядре или в парсере связки; в обоих случаях нужен тест.
