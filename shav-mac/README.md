# shav-mac — порт SHAV на macOS Monterey (этапы M1–M2)

Каталог `shav-mac/` содержит только macOS-обвязку и сборку. Общие ядра, база,
CLI-контракт и файлы Linux не изменяются и не копируются в отдельные движки.
Дорожная карта: #187, этапы M1 (#181), M2 (#182), M3 (#183), M3.5 (#184),
M4 (#185), M5 (#186); приоритеты — #188. Смежная дорожная карта Linux — #174.

## Что уже реализовано (M1 + основа M2)

- `shav-mac/shav` — тонкая POSIX-обвязка: находит общий каталог SHAV
  (`$SHAV_HOME`, установленный `$PREFIX/lib/shav` или корень репозитория),
  задаёт macOS-пути, экспортирует `SHAV_CONF`, `SHAV_DB`, `SHAV_STATE`,
  `SHAV_HOME`, `SHAV_PLUGINS`, `XDG_RUNTIME_DIR` (сокет демона) и запускает
  общий `shav`.
- `shav-mac/install.sh` — установка из `shav-mac/` в `~/.local` (или `--prefix`):
  `$PREFIX/bin/shav` + `$PREFIX/lib/shav` (скрипт `shav`, `lib/`, `conf/`,
  `db/`, `plugins/`, `daemon/shavd.py`, `compat/`, собранные ядра в `bin/`).
  Есть `--no-build`, `--uninstall`, `--purge-data`.
- `shav-mac/build.sh` — сборка ядер из общих исходников (`core-cpp/core.cpp`,
  `core-rs/src/main.rs`, `core-py/shav-core-py` + `pyengine.py`) в `--dest`.
- `shav-mac/compat/sha256sum` и `shav-mac/compat/timeout` — минимальные замены
  GNU-утилит, которых нет в macOS. Подключаются к `PATH` только если нужной
  команды нет в системе.
- `shav-mac/tests/test_m1_cli.sh` — локальная проверка обвязки на доступной
  UNIX-среде (Linux/WSL); приёмка на Monterey этим прогоном не заменяется.

## Канонические пути и приоритет

Канонический каталог данных: `~/Library/Application Support/shav`.

| Назначение | Канонический путь | Прежний путь (только чтение/копирование) |
|---|---|---|
| Конфиг | `~/Library/Application Support/shav/shav.conf` | `~/.config/shav/shav.conf` |
| База | `~/Library/Application Support/shav/db/signatures.db` | `~/.local/share/shav/db/signatures.db` |
| Состояние (карантин, журналы, история, сокет) | `~/Library/Application Support/shav/state/` | `~/.local/state/shav/` |

Приоритет: явные `SHAV_CONF` / `SHAV_DB` / `SHAV_STATE` > канонический путь.
Если канонического конфига или базы ещё нет, а прежний файл есть, обвязка
копирует его (`cp -n`, без перезаписи) и печатает сообщение; оригиналы не
изменяются. Если существуют оба варианта, используется канонический. Прежний
каталог состояния автоматически не переносится: обвязка предупреждает о нём
и использует `state/` (карантин и журнал не смешиваются). Все пути заключены в
кавычки и работают с пробелами и кириллицей (например, `/Users/Имя Фамилия`).

## CLI-контракт

Отдельного macOS-контракта нет: используется действующий CLI SHAV 6.4.2 из
`docs/cli-contract.md` (`shav scan --json`, `shav db update`, `shav history`,
коды возврата 0/1/2/4). Отличия обвязки, не меняющие Linux-контракт:

- пути по умолчанию — macOS (`~/Library/Application Support/shav`);
- `shav gui` (GTK4) на macOS не является целью M1; GUI будет на SwiftUI (M4);
- для `shav history` нужен запущенный `shavd` (сокет в `state/run/shav.sock`);
  запуск службы через launchd — этап M3;
- `shav db update` использует существующий ключ `db_update_url`; тестовый
  источник проверяется в `shav-mac/tests/test_m1_cli.sh`.

## Сборка ядер (M2)

```sh
shav-mac/build.sh --dest /tmp/shav-bin --arch x86_64   # или arm64
```

На Darwin C++ собирается `clang++` из Xcode Command Line Tools, Rust — прямым
вызовом `rustc` (в дереве нет `Cargo.toml`; корневой `build.sh` тоже вызывает
`rustc` напрямую, поэтому отдельный Cargo-манифест не добавляется). Для
хост-архитектуры дополнительные флаги не нужны; для перекрёстной сборки
передаются `-arch x86_64|arm64` (Clang) и `--target x86_64-apple-darwin` /
`aarch64-apple-darwin` (Rust); перекрёстная сборка требует установленного
соответствующего Rust target и не проверялась.

Явный `SHAV_ENGINE=rs` при отсутствии `bin/shav-scan` завершается кодом 2 с
сообщением «отказ без подмены на Python»: тихий откат на Python в обвязке
исключён. Без явного `SHAV_ENGINE` действует прежнее поведение `shav`
(`engine_default`, при отсутствии Rust — Python-ядро).

## Проверки

```sh
shav-mac/tests/test_m1_cli.sh
```

Скрипт проверяет установку в чистый HOME с пробелом, канонические пути,
копирование прежних конфига/базы без перезаписи и приоритет явного `SHAV_CONF`,
`shav db update` из локального HTTP-источника, скан EICAR на контролируемом
профиле (2 файла, замер времени), запись вердикта через `shavd` и вывод
`shav history`, отказ `SHAV_ENGINE=rs` без Rust-ядра, `compat/sha256sum` и
`compat/timeout`.

**Проверено на macOS Monterey 12.7.6 / Xcode 13.4.1, x86_64 (2026-12-31).**
`shav-mac/tests/test_m1_cli.sh` — 43 проверки, 0 провалов: установка в чистый
HOME с пробелом, канонические пути и приоритет прежних, `shav db update` из
локального тестового источника, скан EICAR (2 файла) < 5 с, `shavd` через
обвязку, `shav history` с записанным вердиктом, `compat/sha256sum` и
`compat/timeout`. Собран C++-ядро `shav-db` через `clang++`.

Найдено и исправлено на Monterey: путь сокета в
`~/Library/Application Support/shav/state/run/shavd.sock` может превысить
предел `sockaddr_un.sun_path` (104 байта) при длинном HOME — ядро отвечало
`OSError: AF_UNIX path too long`. Теперь обвязка при длине пути > 100 байт
берёт короткий приватный каталог `${TMPDIR:-/tmp}/shav-<uid>` (0700) и
передаёт `SHAVD_SOCKET`.

**Остаётся непроверенным:** Rust-ядро (`rustc` в этом окружении нет — `src/` не
собран, `SHAV_ENGINE=rs` проверен только на явный отказ без подмены); arm64
(хост x86_64); `shav scan ~` на реальном профиле (в тесте контролируемый
профиль из 2 файлов).

## M3 — launchd-агент shavd (сделано)

- `shav-mac/launchd/shavctl.sh` — LaunchAgent `dev.shav.shavd`:
  `install | uninstall | start | stop | restart | status | logs | print-plist`
  (plist через plistlib, `KeepAlive.SuccessfulExit=false`, журнал
  `state/logs/shavd.log`, `--data/--label/--launch-agents` для проверок).
- `shav-mac/launchd/shavd-fg.sh` — запуск `shavd` в переднем плане для launchd:
  повторяет пути обвязки (сокет в TMPDIR при длине пути > 100 байт), без
  автовыхода по простою (`--idle 31536000`; `SHAVD_IDLE` переопределяет).
- `shav-mac/install.sh` копирует `launchd/` в `$APP/launchd` и ставит `$PREFIX/bin/shavctl`.
- `shav-mac/tests/test_m3_launchd.sh` — 18 проверок, 0 провалов на Monterey 12.7.6
  (изолированные HOME/данные/LaunchAgents, метка `dev.shav.shavd.test`):
  install → status/ping → rpc stats → stop → start → restart → uninstall,
  длинный путь данных (сокет в TMPDIR), отсутствие утечек процесса.
- XPC-интерфейс `ShavHelperProtocol` и наблюдение FSEvents в этом этапе не
  реализованы — остаются в #183.

## M3.5/M4 — приложение SwiftUI (исходники и сборка)

- `shav-mac/app/SHAV.xcodeproj` (macOS 12.3, Swift 5, Xcode 13.4.1):
  `SHAVApp.swift` (`ShavApp`: `WindowGroup` + `Settings`, `AppDelegate`),
  `ShavStore.swift`, `ShavBridge.swift`, `SocketClient.swift` (async Unix-сокет
  по протоколу shavd), `Models.swift`, `MenuBarController.swift`
  (`NSStatusItem` + `NSPopover`), `Notifications.swift`
  (`UNUserNotificationCenter`, действия «Карантин», «Доверять», «Открыть
  анатомию»), `QuarantineMeta.swift` (`URLResourceValues.quarantineProperties`,
  `setxattr/removexattr`, sha256), `Format.swift` и 13 страниц в `Views/`:
  Dashboard, Scan, Camera, Passport, Anatomy, Quarantine, Reaction, Engines,
  Plugins, History, Settings, About, Trap.
- Сборка: `xcodebuild -project shav-mac/app/SHAV.xcodeproj -scheme SHAV
  -configuration Debug -destination 'platform=macOS,arch=x86_64' build` — успешно.
- Проверено на Monterey: приложение запускается, сайдбар из 12 страниц и дашборд
  видны на скриншоте; каждая из 12 стартовых страниц (`SHAV_START_PAGE`) держит
  процесс живым (12/12); канал Unix-сокета проверен отдельным харнессом из тех
  же Swift-файлов: ping ok, stats, скан EICAR через демон (2 находки), events,
  history.
- Найдено и исправлено: App Sandbox из шаблона Xcode давал `Operation not
  permitted` на сокет демона — в `SHAV.entitlements` отключён
  (`com.apple.security.app-sandbox=false`). Установленный `~/Applications/SHAV.app`
  (Release, ad-hoc, entitlements пусты — песочницы нет) подключается к демону
  launchd `dev.shav.shavd` по сокету `<data>/state/run/shav.sock`; дашборд
  показывает статус и pid.
- Каталоги плагинов и движков и управление ими:
  - «Плагины»: каталог (62 системных/пользовательских) читается напрямую из
    каталогов — шапки `# shav-plugin:` без запуска медленной sh-обвязки;
    поиск, фильтры по состоянию и источнику, переключатель вкл/выкл (файл
    `$SHAV_STATE/plugins/disabled`, как `shav plugin on|off`), карточка
    выбранного плагина с путём и показом в Finder, создание заготовки
    (`shav plugin new`), диагностика (аналог `shav plugin doctor`).
  - «Движки»: каталог py/rs/cpp с версиями ядер (опрос `bin/* version`),
    выбор движка по умолчанию (ключ `engine_default` в shav.conf, копия .bak),
    самопроверка ядер (`shav-core-py selftest --db`, `shav-db selftest --db`),
    карточка файлов ядер и открытие каталога.
  - `shavctl install` создаёт пользовательский каталог плагинов `<data>/plugins`.
  - Проверено харнессом (23 проверки) и снимками страниц на Monterey: каталог
    62/62, выключение/включение, создание/удаление пользовательского плагина,
    диагностика, selftest py/cpp OK, rs «не собрано», запись engine_default
    (замена строки, .bak, запрет перевода строки).
- Канал данных по умолчанию — **PythonKit** (SPM-пакет pvieito/PythonKit 0.5.0,
  закреплён точно: 0.5.1 не собирается Swift 5.6 / Xcode 13.4.1 из-за
  `UnsafeMutablePointer.update`). `ShavBridge` загружает libpython
  (`SHAV_PYTHON_LIBRARY` → Xcode/CLT Python3.framework → Python.framework),
  выполняет встроенный помощник `shavkit_*` и поднимает общий Python-компонент
  `daemon/shavd.py` (класс `Shavd`) в процессе приложения: ping, stats, events,
  history, scan, action, задачи — без демона и сокета. Все вызовы PythonKit идут
  из одного потока (GIL), цикл asyncio один, `run_until_complete`.
  Резерв — Unix-сокет shavd: если PythonKit не инициализировался (нет каталога
  SHAV, libpython, daemon/shavd.py), канал один раз переключается на сокет.
  Проверено харнессом и приложением: ping 6.1 (pid процесса), stats/events/
  history, скан EICAR 2 находки (engine py, ~4 с), task_submit/list/get,
  trust/undo; отказ PythonKit → переключение на сокет и рабочий скан (0.1 с).
- «Сканирование» (`ScanView`, 13-я страница): поле пути и выбор «Файл…»/
  «Каталог…» (NSOpenPanel), движок py/rs (rs недоступен без сборки), профиль
  deep/fast, переключатель эвристик (выкл → heur=none), предел размера файла
  (max_mb); результат — статус, счётчики, движок, ревизия базы, находки
  (серьёзность, имя, путь, тип/группа/правило) с кнопками «В карантин»,
  «Показать в Finder», «Доверять» (для sha256-находок).
  Проверено харнессом: deep 2 находки, fast 1, heur/max_mb передаются в serve.
- Исправлено: `shavd-fg.sh` задавал `SHAV_DB=$DATA/db/signatures.db` (файл), а
  `shavd.py` добавляет `/signatures.db` — serve-ядро демона получало
  `…/signatures.db/signatures.db` и скан через сокет падал; теперь `SHAV_DB`
  — каталог `$DATA/db`, как в обвязке `shav-mac/shav`.
- Визуально проверены страницы на Monterey (снимки): дашборд с каналом
  PythonKit, «Движки», «Плагины», «Сканирование».

## M5 — бандл и установка одной командой (сделано)

- `shav-mac/install.sh --all` — одна команда на чистом Monterey: CLI в `~/.local`,
  сборка `SHAV.app` через `xcodebuild -configuration Release` (universal
  x86_64+arm64, в `~/Applications` или `--app-dest DIR`, ad-hoc подпись
  `codesign --sign -`), регистрация LaunchAgent `dev.shav.shavd`.
  `--app` и `--launchd` — по отдельности.
- Повторный запуск не дублирует задание launchd и не перезаписывает данные;
  `--uninstall` снимает агент, удаляет CLI и приложение, данные сохраняет
  (`--purge-data` — удаляет данные).
- `shav-mac/tests/test_m5_install.sh` — 17 проверок, 0 провалов на Monterey 12.7.6
  (изолированный HOME, метка `dev.shav.shavd.m5test`): установка, бандл,
  ad-hoc подпись, архитектура, агент, идемпотентность, удаление.
- Подпись локальная ad-hoc; публичный пакет и нотаризация не выполнялись.
  Бандл universal (x86_64 arm64); хост проверен только x86_64.

## Проход по отложенным issue 6.4.1 (Swift/SwiftUI, G01–G30)

Реализована применимая к SwiftUI часть предложений #144–#173 (закрыты как
not planned; полный разбор — `shav-mac/COVERAGE-641.md`, 21 предложение):

- «Дашборд»: срез смены с часовым поясом (G01-01), избранные каталоги с
  последним заданием (G01-03), расписание с прогнозом и фактической датой
  (G01-04), сводка первого запуска (G01-06), заметка к смене (G01-10),
  локальные очереди без нулей при офлайне (G01-14).
- «Сканирование»: мультивыбор файлов с отдельным статусом каждого (G02-02);
  экспорт отчёта HTML / JSON / CSV — пресеты «личный архив» и «сводка для
  передачи» со скрытием путей, стабильный ID `shav-export/1#…`, предпросмотр
  объёма, защита CSV от формул (G15-01, G15-04, G15-05, G15-07, G15-14);
  копирование полного пути/sha256 и ⌘⇧C (G24-05), доступные имена кнопок
  (G24-02).
- «История»: переключатель локальное/UTC (G14-04), поиск по ID и диапазону
  «A-B» с подсказкой ближайшего диапазона (G14-05), фильтр по типу источника
  (G14-06).
- «Настройки»: источник значений — что победило (G17-01); экспорт настроек
  JSON без секретов (G17-04).
- «О программе»: карта расположения программы и данных (G25-06), таблица
  границ поддержки (G30-03).

Остальные 429 предложений G01–G30 относятся к общему Linux-ядру, GTK4/TUI/CLI,
runit/systemd, упаковке и CI — они не менялись; #175–#180 (runit/Void), #17,
#18 — вне macOS-порта, #174 — оглавление дорожной карты.

## Не входит в этот этап

XPC и FSEvents (часть M3), M6 (Endpoint Security/System Extension) не
планируется. См. #183–#187.
