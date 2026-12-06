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
shav plugin new my_hook     # заготовка в пользовательском каталоге
shav plugin list            # список, состояние и версии
shav plugin list --json     # машинный формат
shav plugin list --tags log # фильтр по тегу, --enabled/--disabled, --user/--system
shav plugin info jsonl_log  # метаданные, файл, события
shav plugin off scanlog     # выключить (до `shav plugin on scanlog`)
shav plugin doctor          # проверка каталогов, API, дублей, прав
shav plugin path            # системный и пользовательский каталоги
```

Системные плагины лежат в `plugins/` рядом со `shav`; пользовательские — в
`${SHAV_PLUGINS:-~/.local/share/shav/plugins}` и перекрывают одноимённые системные.

## Каталог (62 плагина)

### Журналы и аудит

| Плагин | Что делает | Теги |
|---|---|---|
| `jsonl_log` | JSONL-журнал находок | log,json |
| `csv_report` | CSV-журнал находок для таблиц | log,csv |
| `audit_trail` | Аудит запусков: начало и конец скана | audit,log |
| `scanlog` | История сканирований | log,history |
| `severity_counter` | Накопительные счётчики по опасности | stats,counter |
| `session_timer` | Длительность каждого скана | stats,time |
| `event_trace` | Трассировка событий для разработки | debug,dev |

### Уведомления

| Плагин | Что делает | Теги |
|---|---|---|
| `notify_desktop` | Уведомление рабочего стола на high/critical | notify,desktop |
| `terminal_bell` | Звонок и строка в терминале | notify,tty |
| `telegram_alert` | Оповещение в Telegram | notify,network |
| `slack_alert` | Оповещение в Slack | notify,network,slack |
| `discord_alert` | Оповещение в Discord | notify,network,discord |
| `matrix_alert` | Оповещение в Matrix | notify,network,matrix |
| `ntfy_alert` | Push через ntfy | notify,network,ntfy |
| `gotify_alert` | Push через Gotify | notify,network,gotify |
| `webhook_post` | POST JSON на свой вебхук | notify,network,webhook |
| `mail_alert` | Письмо о критической находке | notify,mail |
| `dedupe_alert` | Одно уведомление на имя за скан | notify,policy |
| `alert_dedup_window` | Окно дедупликации уведомлений | notify,policy |
| `rate_limit` | Не больше N уведомлений за скан | notify,policy |

### Отчёты и сводки

| Плагин | Что делает | Теги |
|---|---|---|
| `report_md` | Markdown-отчёт после скана | report,markdown |
| `report_html` | HTML-отчёт после скана | report,html |
| `report_json` | Структурированный JSON-отчёт скана | report,json |
| `sarif_export` | SARIF 2.1.0 для GitHub Code Scanning | report,sarif,ci |
| `junit_export` | JUnit XML для CI | report,junit,ci |
| `html_dashboard` | HTML-дашборд с диаграммой | report,html,dashboard |
| `summary_file` | Последняя сводка в одном файле | report,summary |
| `summary_stderr` | Итоговая строка для терминала | ux,tty |
| `top_threats` | Топ-10 имён угроз | stats,report |
| `per_dir_stats` | Статистика по каталогам | stats,report |
| `trend_weekly` | Недельная динамика находок | stats,trend |
| `severity_timeline` | Таймлайн по опасности | stats,timeline |
| `quarantine_csv` | Реестр карантина в CSV | quarantine,report |

### Детект и эвристики (+ к ядру)

| Плагин | Что делает | Теги |
|---|---|---|
| `elf_packed_sections` | ELF с признаками упаковщика | heuristic,elf |
| `elf_tmp_heuristic` | ELF крупнее 10 МБ во временном каталоге | heuristic,elf |
| `hidden_elf` | Скрытый ELF (имя с точки) | heuristic,elf |
| `dangerous_shebang` | Интерпретатор вне стандартных каталогов | heuristic,script |
| `script_obfuscation` | Скрипт, качающий и запускающий код | heuristic,script |
| `new_binary_watch` | Новый исполняемый файл в системе | policy,detect,hash |
| `repeat_offender` | Повторная находка по тому же адресу | policy,detect |
| `severity_escalation` | Вспышка критических находок | policy,detect |

### Политики и защита

| Плагин | Что делает | Теги |
|---|---|---|
| `auto_quarantine` | Авто-карантин critical (по умолчанию выкл.) | policy,quarantine |
| `backup_quarantine` | Резервная копия перед карантином (по умолчанию выкл.) | policy,backup |
| `quarantine_integrity` | Проверка целостности карантина | quarantine,audit |
| `scan_lock` | Защита от параллельных сканов | policy,concurrency |
| `alert_marker` | Маркер тревоги для мониторинга | notify,monitoring |
| `disk_space_guard` | Контроль свободного места | policy,disk |
| `downloads_policy` | Исполняемое в каталоге загрузок | policy,downloads |
| `setuid_unusual_path` | Setuid вне стандартных каталогов | policy,permissions |
| `world_writable_etc` | Конфиг в /etc доступен на запись всем | policy,permissions |
| `autostart_persistence` | Исполняемый файл автозапуска | policy,persistence |
| `stale_scan_warn` | Напоминание о давно не бывшем скане | policy,monitoring |

### Интеграции и мониторинг

| Плагин | Что делает | Теги |
|---|---|---|
| `prometheus_metrics` | Метрики Prometheus (textfile collector) | metrics,prometheus |
| `influx_line` | InfluxDB line protocol | metrics,influxdb |
| `statsd_metric` | Метрики в StatsD по UDP | metrics,statsd |
| `nagios_status` | Статус-файл для Nagios/Zabbix | monitoring,nagios |
| `zabbix_sender` | Данные в Zabbix | monitoring,zabbix |
| `healthcheck_ping` | Пинг healthchecks.io после скана | monitoring,healthcheck |
| `systemd_journal` | Находки в systemd-journal (по умолч. выкл.) | log,journal |
| `syslog_forward` | Находки в syslog (по умолч. выкл.) | log,syslog |
| `github_issue` | Issue в GitHub на critical (по умолч. выкл.) | integration,github |
| `plugin_selfcheck` | Самопроверка API при загрузке | dev,diagnostics |

## Настройки по умолчанию

Все плагины читают настройки из окружения (`SHAV_PLUGIN_*`, `SHAV_<СЕРВИС>_*`)
и, где указано, из `conf/shav.conf`. Плагины, которым нужен внешний сервис,
молчат, пока не заданы адрес/токен или не включены явно, — установка работает
«из коробки» без сети и без зависаний.

| Переменная | Плагин | Смысл |
|---|---|---|
| `SHAV_PLUGIN_JSONL=0` | jsonl_log | выключить журнал находок |
| `SHAV_PLUGIN_CSV_PATH` | csv_report | путь CSV-журнала |
| `SHAV_PLUGIN_BELL=0` | terminal_bell | не звонить в терминале |
| `SHAV_PLUGIN_DESKTOP=0` | notify_desktop | не показывать уведомления |
| `SHAV_TELEGRAM_TOKEN`, `SHAV_TELEGRAM_CHAT` | telegram_alert | бот и чат |
| `SHAV_SLACK_WEBHOOK` | slack_alert | вебхук Slack |
| `SHAV_DISCORD_WEBHOOK` | discord_alert | вебхук Discord |
| `SHAV_MATRIX_HS`, `SHAV_MATRIX_ROOM`, `SHAV_MATRIX_TOKEN` | matrix_alert | Matrix |
| `SHAV_NTFY_URL` или `SHAV_NTFY_TOPIC` | ntfy_alert | ntfy |
| `SHAV_GOTIFY_URL`, `SHAV_GOTIFY_TOKEN` | gotify_alert | Gotify |
| `SHAV_WEBHOOK_URL` | webhook_post | произвольный вебхук |
| `SHAV_MAIL_TO` | mail_alert | получатель писем |
| `SHAV_PLUGIN_RATE_MAX` | rate_limit | лимит уведомлений за скан (5) |
| `SHAV_PLUGIN_DEDUP_MIN` | alert_dedup_window | окно дедупликации, мин (30) |
| `SHAV_PLUGIN_AUTOQUAR=1` | auto_quarantine | включить авто-карантин |
| `SHAV_PLUGIN_BACKUP=1` | backup_quarantine | включить резервные копии |
| `SHAV_PLUGIN_ESCALATE` | severity_escalation | порог вспышки (3) |
| `SHAV_PLUGIN_NEWBIN=0` | new_binary_watch | не следить за новыми ELF |
| `SHAV_PLUGIN_SHEBANG=0` | dangerous_shebang | не проверять shebang |
| `SHAV_PLUGIN_DOWNLOADS=0` | downloads_policy | не проверять загрузки |
| `SHAV_PLUGIN_QINT=0` | quarantine_integrity | не сверять карантин |
| `SHAV_PLUGIN_STALE_DAYS` | stale_scan_warn | порог «давно не сканировали», дн (7) |
| `SHAV_PLUGIN_JOURNAL=1` | systemd_journal | включить journald |
| `SHAV_PLUGIN_SYSLOG=1` | syslog_forward | включить syslog |
| `SHAV_GITHUB_ISSUES=1` | github_issue | создать issue на critical |
| `SHAV_GITHUB_TOKEN`, `SHAV_GITHUB_REPO` | github_issue | доступ и репозиторий |
| `SHAV_PLUGIN_PROM_PATH` | prometheus_metrics | файл метрик (.prom) |
| `SHAV_INFLUX_URL` | influx_line | URL InfluxDB (иначе файл) |
| `SHAV_STATSD=1`, `SHAV_STATSD_HOST/PORT` | statsd_metric | StatsD по UDP |
| `SHAV_ZABBIX_SERVER`, `SHAV_ZABBIX_HOSTNAME` | zabbix_sender | Zabbix |
| `SHAV_HC_URL` | healthcheck_ping | адрес проверки |
| `SHAV_PLUGIN_DISK_MIN_MB` | disk_space_guard | порог свободного места (200) |
| `SHAV_PLUGIN_DEBUG=1` | event_trace | трассировка событий |
| `SHAV_PLUGIN_TIMING=1` | (связка) | время каждого хука в `logs/hook_times.log` |

## Ограничения

- `scan_file` приходит только при сканировании с `--progress`: ядро сообщает о
  файлах в потоке прогресса. Все остальные события работают всегда.
- Плагины детекта смотрят только сам файл: они не заменяют ядро, а дополняют
  его проверками, которых в ядре нет (setuid, автозапуск, shebang и т. п.).
- Один плагин не должен блокироваться: сетевые вызовы — с `-m`/`timeout`,
  иначе зависший плагин замедлит каждый детект (связка ждёт обработчик).
- Плагины не запускаются, когда ядро скана не собрано: скана нет — нет событий.
