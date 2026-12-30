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

**Границы проверки.** В текущем окружении (Windows + WSL Debian) нет macOS:
пути и обвязка проверены на UNIX-совместимой среде, собственные ядра собраны
и проверены на Linux-архитектуре. Приёмка M1/M2 на macOS Monterey (чистая
установка, `shav scan ~`, замер < 5 с, `history`, x86_64/arm64) остаётся
невыполненной до запуска на хосте Monterey и не считается подтверждённой.

## Не входит в этот этап

M3 (launchd, XPC, FSEvents), M3.5 (строка меню, уведомления, карантинные
метки), M4 (SwiftUI 12 страниц, PythonKit/Unix-сокет), M5 (Xcode-проект,
бандл, установка одной командой). M6 (Endpoint Security/System Extension) не
планируется. См. #183–#187.
