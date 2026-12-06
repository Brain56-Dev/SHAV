# shav для Windows — бета

Это **портативная бета-сборка** shav для Windows. Она не публикуется в релизах
GitHub: архив собран локально скриптом `tools/mkwin.sh`.

## Что внутри

```
shav-menu.bat       интерактивное меню (двойной щелчок)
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
shav quarantine list
shav quarantine restore all
shav stats --json
shav doctor
```

## Меню для двойного щелчка

`shav-menu.bat` — обёртка над `shav.cmd` для тех, кто не хочет набирать команды:

```
1. Сканировать папку (ввести путь)
2. Сканировать Загрузки
3. Сканировать Рабочий стол
4. Проверить один файл
5. База сигнатур (инфо, целостность, миграция, обновление)
6. Плагины (список, фильтры, диагностика, заготовка)
7. Диагностика и версия
8. Открыть папку карантина
0. Выход
```

Скан пишет JSON-отчёт в `%LOCALAPPDATA%\shav\reports\scan-<дата>-<время>.json`
и показывает путь к нему; код возврата печатается словами (находок нет /
есть находки / сработал порог). Можно перетащить папку на `shav-menu.bat` —
она просканируется сразу, без меню.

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
- карантин: `quarantine list [--json]`, `restore <id|all>`, `purge --yes`
  (файлы кладутся в `state\quarantine\`, исходный путь — в `manifest.db`);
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
