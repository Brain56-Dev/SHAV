# shav для Windows — бета

Это **портативная бета-сборка** shav для Windows. Она не публикуется в релизах
GitHub: архив собран локально скриптом `tools/mkwin.sh`.

## Что внутри

```
shav.cmd            запуск (находит runtime\python.exe или системный Python)
shav.py             CLI: scan, check, db, plugin, stats, doctor, net, selftest
runtime\            Python 3.12 embeddable — ничего устанавливать не нужно
core-py\            ядро скана (то же, что на Linux)
lib\                dbstore (SQLite), dbsources, ed25519, clamav2shav
db\                 база сигнатур
conf\               настройки по умолчанию
plugins\            62 плагина: каталог и метаданные, sh-хуки не исполняются
docs\               документация
```

## Быстрый старт

Откройте `cmd.exe` в каталоге сборки:

```bat
shav version
shav scan C:\Users
shav scan C:\Users --json
shav scan C:\Users --quarantine --fail-on high
shav db info
shav plugin list --tags log
shav stats --json
shav doctor
```

Пути по умолчанию (переопределяются `SHAV_CONF`, `SHAV_DB`, `SHAV_STATE`):

| Что | Где |
|---|---|
| конфиг | `%APPDATA%\shav\shav.conf` |
| база | `%LOCALAPPDATA%\shav\db\signatures.db` |
| состояние, карантин, журналы | `%LOCALAPPDATA%\shav\state\` |

База и конфиг копируются из комплекта при первом запуске.

## Что работает в бете

- скан файлов и каталогов: sha256, md5, байтовые образцы, regex содержимого
  и имени, эвристики ядра (entropy, ELF, ZIP, PE), кэш вердиктов, `--json`,
  `--fail-on`, `--progress`, `--quarantine`;
- SQLite-база: `db info|stats|verify|migrate|export-text|dedup|delta|vacuum|count`;
- плагины: список, метаданные, включение и выключение (`plugin on/off`);
- журнал сканов `state\logs\scan.jsonl`, сводка `stats`, диагностика `doctor`;
- сеть: `net sources`, `doctor`, `update` (если задан `db_update_url`).

## Чего нет в бете

- **sh-хуки плагинов не исполняются** — на Windows нет `sh`. Каталог и
  метаданные читаются, поэтому `plugin list` показывает все 62 плагина;
  включение/выключение сохраняется, но до появления `sh` (Git Bash/MSYS2)
  эффекта не даёт.
- **TUI и GTK3 GUI недоступны** (curses и PyGObject).
- Нет C++/Rust ядер: база обслуживается через `lib/dbstore.py` (SQLite).
- Карантин — обычное перемещение в `state\quarantine\` с манифестом;
  бита `chmod 000` на NTFS нет.
- Форж (Конструктор ядер) и systemd-таймеры не поддерживаются.

## Как собрать архив

В Linux/WSL, из корня репозитория:

```sh
sh tools/mkwin.sh
# → dist-win/shav-<версия>-win64.zip
```

Каталог `dist-win/` в `.gitignore`: архив и распакованный runtime в
репозиторий не попадают.
