# Плагины shav

Плагин — обычный POSIX-sh файл в каталоге `plugins/`. Его загружает связка
`shav` (не ядра) и вызывает функции-обработчики на события сканирования.
Плагины могут добавлять находки, писать журналы и отчёты, отправлять
уведомления, вести метрики и менять политику обработки угроз.

Полное руководство: [`docs/PLUGINS.md`](../docs/PLUGINS.md), wiki — «Plugin-API»
и «Plugin-Catalog». Здесь — краткая справка и каталог.

## API 2 в двух словах

```sh
#!/bin/sh
# shav-plugin: name=my_plugin
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Что делает плагин
# shav-plugin: tags=log,example

shav_plugin_my_on_detect() {
  shav_log my_plugin "находка: $2 в $1 ($3)"
}
shav_on on_detect shav_plugin_my_on_detect
```

- `shav_on <событие> <функция>` — подписка; одно событие — сколько угодно подписчиков.
- События: `init`, `scan_start <путь>`, `scan_file <файл>`, `on_detect <файл> <имя> <опасность> <тип> <детали>`,
  `on_quarantine <файл> <id> <имя> <опасность>`, `post_scan <проверено> <находок>`.
- `shav_detect <файл> <Имя> <опасность> <тип> <детали>` — добавить находку из плагина.
- Хелперы: `shav_log`, `shav_cfg`, `shav_have`, `shav_notify`, `shav_json_str`.
- Каждый обработчик выполняется в отдельном подоболочном процессе: падение или
  зависание плагина не ломает сканирование и не портит переменные связки.
- Отключение всех сразу: `SHAV_NO_PLUGINS=1`. Поштучно: `shav plugin off <id>`.

## Управление

```sh
shav plugin list            # список, состояние и версии
shav plugin list --json     # машинный формат
shav plugin info jsonl_log  # метаданные, файл, события
shav plugin off scanlog     # выключить (до `shav plugin on scanlog`)
shav plugin doctor          # проверка каталогов, API, дублей, прав
shav plugin path            # системный и пользовательский каталоги
```

Системные плагины лежат в `plugins/` рядом со `shav`; пользовательские — в
`${SHAV_PLUGINS:-~/.local/share/shav/plugins}` и перекрывают одноимённые системные.

## Каталог (32 плагина)

### Журналы и аудит

| Плагин | Что делает | Теги | Версия |
|---|---|---|---|
| `jsonl_log` | JSONL-журнал находок | log,json | 1.0 |
| `csv_report` | CSV-журнал находок для таблиц | log,csv | 1.0 |
| `audit_trail` | Аудит запусков: начало и конец скана | audit,log | 1.0 |
| `scanlog` | История сканирований | log,history | 1.1 |
| `severity_counter` | Накопительные счётчики по опасности | stats,counter | 1.0 |
| `session_timer` | Длительность каждого скана | stats,time | 1.0 |
| `event_trace` | Трассировка событий для разработки | debug,dev | 1.0 |

### Уведомления

| Плагин | Что делает | Теги | Версия |
|---|---|---|---|
| `notify_desktop` | Уведомление рабочего стола на high/critical | notify,desktop | 1.2 |
| `terminal_bell` | Звонок и строка в терминале | notify,tty | 1.0 |
| `telegram_alert` | Оповещение в Telegram | notify,network | 1.0 |
| `slack_alert` | Оповещение в Slack | notify,network,slack | 1.0 |
| `webhook_post` | POST JSON на свой вебхук | notify,network,webhook | 1.0 |
| `mail_alert` | Письмо о критической находке | notify,mail | 1.0 |
| `dedupe_alert` | Одно уведомление на имя за скан | notify,policy | 1.0 |
| `rate_limit` | Не больше N уведомлений за скан | notify,policy | 1.0 |

### Отчёты и сводки

| Плагин | Что делает | Теги | Версия |
|---|---|---|---|
| `report_md` | Markdown-отчёт после скана | report,markdown | 1.0 |
| `report_html` | HTML-отчёт после скана | report,html | 1.0 |
| `summary_file` | Последняя сводка в одном файле | report,summary | 1.0 |
| `top_threats` | Топ-10 имён угроз | stats,report | 1.0 |
| `per_dir_stats` | Статистика по каталогам | stats,report | 1.0 |
| `summary_stderr` | Итоговая строка для терминала | ux,tty | 1.0 |

### Политики и защита

| Плагин | Что делает | Теги | Версия |
|---|---|---|---|
| `auto_quarantine` | Авто-карантин critical (по умолчанию выкл.) | policy,quarantine | 1.0 |
| `backup_quarantine` | Резервная копия перед карантином (по умолчанию выкл.) | policy,backup | 1.0 |
| `scan_lock` | Защита от параллельных сканов | policy,concurrency | 1.0 |
| `alert_marker` | Маркер тревоги для мониторинга | notify,monitoring | 1.0 |
| `disk_space_guard` | Контроль свободного места | policy,disk | 1.0 |
| `elf_tmp_heuristic` | ELF крупнее 10 МБ во временном каталоге | heuristic,elf | 1.1 |

### Интеграции и мониторинг

| Плагин | Что делает | Теги | Версия |
|---|---|---|---|
| `prometheus_metrics` | Метрики Prometheus (textfile collector) | metrics,prometheus | 1.0 |
| `nagios_status` | Статус-файл для Nagios/Zabbix | monitoring,nagios | 1.0 |
| `systemd_journal` | Находки в systemd-journal (по умолчанию выкл.) | log,journal | 1.1 |
| `syslog_forward` | Находки в syslog (по умолчанию выкл.) | log,syslog | 1.1 |
| `plugin_selfcheck` | Самопроверка API при загрузке | dev,diagnostics | 1.0 |

## Настройки по умолчанию

Все плагины читают настройки из окружения (`SHAV_PLUGIN_*`) и, где указано, из
`conf/shav.conf`. Плагины, которым нужен внешний сервис (Telegram, Slack,
вебхук, почта, journald, syslog), молчат, пока не заданы адрес/токен или не
включены явно, — установка работает «из коробки» без сети и без зависаний.

| Переменная | Плагин | Смысл |
|---|---|---|
| `SHAV_PLUGIN_JSONL=0` | jsonl_log | выключить журнал находок |
| `SHAV_PLUGIN_CSV_PATH` | csv_report | путь CSV-журнала |
| `SHAV_PLUGIN_BELL=0` | terminal_bell | не звонить в терминале |
| `SHAV_PLUGIN_DESKTOP=0` | notify_desktop | не показывать уведомления |
| `SHAV_TELEGRAM_TOKEN`, `SHAV_TELEGRAM_CHAT` | telegram_alert | бот и чат |
| `SHAV_SLACK_WEBHOOK` | slack_alert | адрес вебхука Slack |
| `SHAV_WEBHOOK_URL` | webhook_post | произвольный вебхук |
| `SHAV_MAIL_TO` | mail_alert | адрес получателя писем |
| `SHAV_PLUGIN_RATE_MAX` | rate_limit | лимит уведомлений за скан (5) |
| `SHAV_PLUGIN_AUTOQUAR=1` | auto_quarantine | включить авто-карантин |
| `SHAV_PLUGIN_BACKUP=1` | backup_quarantine | включить резервные копии |
| `SHAV_PLUGIN_JOURNAL=1` | systemd_journal | включить journald |
| `SHAV_PLUGIN_SYSLOG=1` | syslog_forward | включить syslog |
| `SHAV_PLUGIN_DISK_MIN_MB` | disk_space_guard | порог свободного места (200) |
| `SHAV_PLUGIN_DEBUG=1` | event_trace | писать трассировку событий |
| `SHAV_PLUGIN_TIMING=1` | (связка) | писать время каждого хука в `logs/hook_times.log` |

## Ограничения

- `scan_file` приходит только при сканировании с `--progress`: ядро сообщает о
  файлах в потоке прогресса. Все остальные события работают всегда.
- Один плагин не должен блокироваться: сетевые вызовы — с `-m`/`timeout`,
  иначе зависший плагин замедлит каждый детект (связка ждёт обработчик).
- Плагины не запускаются, когда ядро скана не собрано: скана нет — нет событий.
