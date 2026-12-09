# Архитектура shav 6.0 — «Обитель»

Документ описывает целевую архитектуру: клиенты общаются с антивирусом
только через демон shavd по JSON-протоколу над unix-socket. Состояние на
6.0-alpha — демон и CLI-обвязка; serve-ядра и перевод GUI/TUI — следующие
этапы (см. `docs/roadmap-6.0.md`).

## Слои

```
┌───────────────────────────────────────────────────────────────┐
│ Клиенты                                                       │
│   CLI (shav) · TUI (shav_tui.py) · GUI (shav_gui.py) · бот    │
└──────────────────────────┬────────────────────────────────────┘
                           │ shavd-protocol (jsonl, unix-socket)
┌──────────────────────────▼────────────────────────────────────┐
│ shavd (daemon/shavd.py)                                       │
│   приём запросов · подписки · история · действия · сервер ядер │
├───────────────────────────────────────────────────────────────┤
│ sqlite history.db          ядра (serve-режим с 6.0-beta)      │
│ verdicts · events           py-core · rs-scan · db-tool        │
│ file_history                                                    │
└───────────────────────────────────────────────────────────────┘
```

С 6.0-beta строки «субпроцесс на каждый скан» не остаётся: ядра поднимаются
демоном и обслуживают запросы.

## Компоненты 6.0-alpha

### daemon/shavd.py

- asyncio-сервер на unix-socket: `$XDG_RUNTIME_DIR/shav.sock` по умолчанию,
  при старте создаёт каталог с правами 0700, сокет удаляет при выходе.
- Протокол — JSON в одну строку, `\n`-терминатор. Ответ — одна JSON-строка;
  после `subscribe` демон дополнительно шлёт события `{"ev": ...}`.
- Хранилище: `$SHAV_STATE/history.db` (или `--db`), sqlite3, WAL
  (`PRAGMA journal_mode=WAL`), таблицы:
  - `verdicts` — вердикт файла (path, sha256, engine, verdict, score, ts);
  - `events` — журнал событий (kind, payload, ts) для подписчиков;
  - `file_history` — паспорт файла (first_seen, last_seen, changes, trust).
- Самостоятельный выход: `--idle N` секунд без активности (по умолчанию 1800).
- Зависимости: только stdlib (asyncio, sqlite3, json, socket).

### Команды протокола

| Команда | Параметры | Ответ |
|---|---|---|
| `ping` | — | version, pid, started |
| `subscribe` | — | ok; далее события `ev` |
| `stats` | — | stats {verdicts, events, files, threats, uptime_s} |
| `events` | limit | список событий |
| `history` | sha256 | паспорт файла |
| `record` | kind, payload | ok (событие подписчикам) |
| `scan` | path, opts | ok + report (alpha: `shav scan --json`) |
| `action` | act, id | ok (quarantine/trust/undo — alpha: заглушка) |
| `shutdown` | — | ok, bye; демон завершается |

### CLI (shav)

- `shav daemon start` — nohup-запуск shavd (`$SHAV_STATE/history.db`,
  `$SHAV_STATE/logs/shavd.log`, pid-файл), повторный старт — no-op.
- `shav daemon status` — ping через сокет; rc=1, если демон не запущен.
- `shav daemon stop` — `shutdown` по протоколу, чистка pid-файла.
- `shav daemon logs [N]` — хвост лога; `shav daemon rpc '<json>'` — сырой
  запрос.
- `shav history <sha256|md5>` — паспорт файла, человекочитаемый вывод.
- `shav doctor --deep` — обычный doctor + проверка демона.

### Тесты

`tests/test_all.sh`, секция 28: без демона `daemon status` падает (rc=1),
`start` поднимает, `status` видит `shavd 6.0-alpha`, rpc ping/stats/history
отвечают, `shav history` печатает sha256, `stop` убирает pid-файл.

## Решения и расхождения

- **Alpha-ограничение**: `scan` и `action` в протоколе — тонкие заглушки над
  существующим CLI (subprocess `shav scan --json`) и пустыми записями.
  Настоящие serve-ядра и undo — 6.0-beta/6.0-rc.
- **Демон опционален**: отсутствие демона не ломает CLI/GUI/TUI —
  обратная совместимость сохранена (subprocess-путь остаётся рабочим).
- **Версии ядер независимы** от версии связки (правило из 4.x сохраняется):
  6.0-alpha — версия связки; ядра остаются на своих версиях до реальных
  изменений.
- **Текстовые базы не трогаем**: `signatures.db` остаётся читаемой
  текстовой/мигрированной базой; история вердиктов — отдельная база демона,
  а не замена сигнатурной.
- **Windows в исходники не возвращается** (удалено в 4.6.2).

## Связанное

- `docs/roadmap-6.0.md` — этапы и метрики.
- `docs/STRUCTURE.md` — дерево проекта, роли ядер, потоки данных.
- `daemon/shavd.py` — реализация демона.