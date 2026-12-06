# Плагины shav: руководство разработчика

Документ описывает API 2 (shav 4.3.0 и новее): как устроены плагины, какие
события они получают, что можно делать из обработчика и как отлаживать.
Каталог готовых плагинов — [`plugins/README.md`](../plugins/README.md) и wiki
«Plugin-Catalog». Архитектура самого shav — [`docs/DEVELOPERS.md`](DEVELOPERS.md).

## 1. Что такое плагин

Плагин — файл `*.sh` с функциями на POSIX sh. Каталоги:

| Каталог | Назначение |
|---|---|
| `plugins/` рядом со `shav` | системные плагины, ставятся с пакетом |
| `${SHAV_PLUGINS:-~/.local/share/shav/plugins}` | пользовательские, перекрывают системные по `name` |

Связка `shav` при старте обходит оба каталога, сортирует файлы по алфавиту,
читает метаданные из шапки и подключает файл через `.` (source). Ядра
(Python, Rust, C++) о плагинах не знают: они отдают находки протоколом
`THREAT`, а связка вызывает обработчики поверх результата.

```
ядро скана ──THREAT/DONE──▶ связка shav ──события──▶ плагины
                                │                       │
                                ├── карантин ◀──────────┤ shav_detect
                                ├── отчёт/JSON ◀────────┘ файлы в $SHAV_STATE
                                └── журнал scan.jsonl
```

## 2. Быстрый старт

```sh
mkdir -p "${SHAV_PLUGINS:-$HOME/.local/share/shav/plugins}"
cat > "${SHAV_PLUGINS:-$HOME/.local/share/shav/plugins}/hello.sh" <<'EOF'
#!/bin/sh
# shav-plugin: name=hello
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=Первый плагин: считает находки
# shav-plugin: tags=example

hello_count=0

shav_plugin_hello_on_detect() {
  shav_log hello "находка: ${2:-?} в $1 ($3)"
}
shav_on on_detect shav_plugin_hello_on_detect
EOF
shav plugin list | grep hello
shav scan ~/Downloads
```

Вывод плагина не попадает в отчёт: обработчики пишут в файлы, в stderr или
через `shav_detect`. `echo` в обработчике уйдёт в stdout скана и испортит
машинный вывод — не делайте так.

## 3. Метаданные

Шапка читается без запуска кода, по одной строке на поле:

```sh
# shav-plugin: name=jsonl_log
# shav-plugin: version=1.0
# shav-plugin: api=2
# shav-plugin: description=JSONL-журнал находок
# shav-plugin: tags=log,json
```

| Поле | Обязательное | Смысл |
|---|---|---|
| `name` | да | идентификатор для `shav plugin info/on/off`; без него берётся имя файла |
| `version` | желательно | версия плагина для каталога и диагностики |
| `api` | да для API 2 | `2`; отсутствие означает старый API 1 |
| `description` | да | одна строка для `shav plugin list` |
| `tags` | нет | через запятую: `log`, `notify`, `network`… |

`shav plugin doctor` ругается на плагины без `api=2` и на одинаковые `name`.

## 4. События

| Событие | Аргументы | Когда |
|---|---|---|
| `init` | — | сразу после загрузки плагинов, до разбора командной строки |
| `scan_start` | `<путь>` | перед сканированием каждого корневого пути |
| `scan_file` | `<файл>` | ядро сообщило о файле (только при `--progress`) |
| `on_detect` | `<файл> <имя> <опасность> <тип> <детали>` | на каждую находку, до карантина |
| `on_quarantine` | `<файл> <id> <имя> <опасность>` | после успешного помещения в карантин (`--quarantine`) |
| `post_scan` | `<проверено> <находок>` | после скана, до печати отчёта |

Подписка:

```sh
shav_on on_detect моя_функция
```

Одно и то же событие может обслуживать несколько функций и плагинов: они
вызываются в порядке загрузки (алфавит по файлам). Порядок между плагинами не
гарантируется как контракт — не полагайтесь на него в логике.

Обработчик вызывается **в отдельной подоболочке**. Поэтому:

- переменные, изменённые в обработчике, не видны связке и другим обработчикам;
- состояние между событиями храните в файлах (`$SHAV_STATE/...`), а не в
  shell-переменных;
- падение или `exit` внутри плагина не останавливает скан;
- `cd`, `umask`, `trap` внутри плагина не влияют на shav.

### 4.1. Семантика `on_detect`

- Срабатывает **один раз на файл** для первой находки: связка дедуплицирует
  `THREAT` по пути (`awk '!seen[$2]++'`). Если у файла две сигнатуры, хуку
  придёт только первая. Полный список — в журнале `$SHAV_STATE/logs/scan.jsonl`.
- `severity` — `low | medium | high | critical` (как в базе).
- `тип` — `hash`, `content`, `heuristic`, `plugin` и т. п.
- `детали` — хеш, имя regex или пояснение эвристики.

### 4.2. Добавление своей находки

```sh
shav_detect <файл> <Имя> <опасность> <тип> <детали>
```

Строка `THREAT` добавляется к результату скана: попадёт в человекочитаемый
вывод, `--json` и журнал. Код выхода скана от этого не меняется — используйте
`--fail-on`, если нужен код 3 в CI.

```sh
shav_plugin_elf_tmp_check() {
  case $1 in /tmp/*) ;; *) return 0 ;; esac
  [ "$(head -c 4 -- "$1" 2>/dev/null | od -An -tx1 | tr -d ' \n')" = 7f454c46 ] || return 0
  shav_detect "$1" "Heuristic.ELF-in-TMP" "low" "plugin" "ELF во временном каталоге"
}
shav_on scan_file shav_plugin_elf_tmp_check
```

## 5. Хелперы

| Функция | Назначение |
|---|---|
| `shav_have <команда>` | есть ли утилита в `PATH` (обёртка над `command -v`) |
| `shav_cfg <ключ> [умолчание]` | значение из `conf/shav.conf` |
| `shav_log <метка> <текст>` | строка в `$SHAV_STATE/logs/plugins.log` с UTC-временем |
| `shav_notify <угроз> <текст>` | уведомление штатным способом (`notify_cmd` из conf) |
| `shav_json_str <строка>` | экранирование `\` и `"` для ручной сборки JSON |

Переменные, доступные плагину:

| Переменная | Значение |
|---|---|
| `SHAV_STATE` | `~/.local/state/shav` — карантин, журналы, состояние плагинов |
| `SHAV_DB` | `~/.local/share/shav/db` |
| `SHAV_CONF` | `~/.config/shav/shav.conf` |
| `APP` | каталог комплекта (`shav`, `plugins/`, `lib/`) |
| `VERSION` | версия связки |
| `SHAV_API` | версия API плагинов (`2`) |
| `SHAV_PLUGIN_COUNT` | сколько плагинов загружено |

Карантин доступен функцией `quarantine_add <файл> <имя>` из
`lib/quarantine.sh` — она возвращает id в stdout. Пользуйтесь ею только в
плагинах политики и только осознанно: файл физически перемещается.

## 6. Настройки

Плагин должен работать «из коробки» и молчать, если ему не хватает внешнего
сервиса. Соглашения:

- переменные окружения `SHAV_PLUGIN_<ИМЯ>` включают/выключают поведение
  (`0`/`1`), `SHAV_<СЕРВИС>_*` задают адреса и токены;
- секреты не пишите в код: берите из окружения или `shav_cfg`;
- значения по умолчанию — в фигурных скобках `"${SHAV_PLUGIN_X:-1}"`.

## 7. Управление

```sh
shav plugin new <id>           # заготовка в пользовательском каталоге
shav plugin list [--json]      # таблица или JSON
shav plugin list --tags log    # фильтр по тегу (можно с --json)
shav plugin list --enabled     # только включённые (--disabled — выключенные)
shav plugin list --user        # только пользовательские (--system — системные)
shav plugin info <id>          # метаданные, файл, события, размер
shav plugin off <id>           # выключить (файл остаётся)
shav plugin on <id>            # включить
shav plugin doctor             # каталоги, API, дубли, права на state
shav plugin path               # системный и пользовательский каталоги
```

`shav plugin new` создаёт файл `<id>.sh` в `${SHAV_PLUGINS}` с шапкой,
функцией `on_detect` и подпиской — дальше остаётся наполнить логику.
Существующий плагин команда не перезаписывает.

Состояние «выключен» хранится в `$SHAV_STATE/plugins/disabled` — по одному
идентификатору на строку; его можно править руками. `SHAV_NO_PLUGINS=1`
отключает всё сразу, не меняя конфигурацию.

## 8. Рецепты

**Только критичное в Telegram.**

```sh
shav_plugin_tg_on_detect() {
  [ "${3:-low}" = critical ] || return 0
  _tok=${SHAV_TELEGRAM_TOKEN:-}; _chat=${SHAV_TELEGRAM_CHAT:-}
  [ -n "$_tok" ] && [ -n "$_chat" ] || return 0
  curl -fsS -m 10 -o /dev/null \
    --data-urlencode "chat_id=$_chat" \
    --data-urlencode "text=critical: $2 в $1" \
    "https://api.telegram.org/bot$_tok/sendMessage" 2>/dev/null || :
}
shav_on on_detect shav_plugin_tg_on_detect
```

**Свой журнал без дублей между запусками.**

```sh
shav_plugin_seen_on_detect() {
  _db="$SHAV_STATE/state/seen.tsv"
  mkdir -p -- "${_db%/*}" 2>/dev/null || :
  _key=$(printf '%s\t%s' "$1" "$2" | sha256sum | cut -d' ' -f1)
  grep -q "^$_key" "$_db" 2>/dev/null && return 0
  printf '%s\t%s\t%s\n' "$_key" "$(date -u +%FT%TZ)" "$2" >> "$_db"
}
shav_on on_detect shav_plugin_seen_on_detect
```

**Пропускать сетевые и временные пути.**

```sh
shav_plugin_quiet_on_detect() {
  case $1 in /tmp/*|/var/tmp/*|/proc/*|*.cache/*) return 0 ;; esac
  shav_log quiet "значимая находка: $2 в $1"
}
shav_on on_detect shav_plugin_quiet_on_detect
```

**Метрики для Prometheus.**

```sh
shav_plugin_prom_on_stop() {
  mkdir -p -- "$SHAV_STATE/metrics" 2>/dev/null || :
  printf 'shav_last_scanned %s\nshav_last_threats %s\n' "${1:-0}" "${2:-0}" \
    > "$SHAV_STATE/metrics/shav_last.prom"
}
shav_on post_scan shav_plugin_prom_on_stop
```

## 9. Отладка

1. **Трассировка событий** — `event_trace` пишет каждое событие, если задано
   `SHAV_PLUGIN_DEBUG=1`. Быстро видно, приходит ли событие и с какими
   аргументами:

   ```sh
   SHAV_PLUGIN_DEBUG=1 shav scan ~/Downloads
   tail -20 "$SHAV_STATE/logs/event_trace.log"
   ```

2. **Время обработчиков** — `SHAV_PLUGIN_TIMING=1` добавляет в
   `$SHAV_STATE/logs/hook_times.log` строки `<событие> <функция> <мс>`.
   Ищите хук, который тормозит скан:

   ```sh
   SHAV_PLUGIN_TIMING=1 shav scan .
   sort -k3 -nr "$SHAV_STATE/logs/hook_times.log" | head
   ```

3. **`shav plugin doctor`** — каталоги, метаданные, дубли, права на запись.
4. **Изоляция** — `SHAV_NO_PLUGINS=1` сравнить поведение; `shav plugin off <id>`
   выключить подозрительный плагин.
5. **Синтаксис** — `sh -n plugins/моё.sh`; логика — `sh -x`.
6. **Общий журнал** — `shav_log` пишет в `$SHAV_STATE/logs/plugins.log`.

## 10. Производительность и безопасность

- Обработчики вызываются последовательно и синхронно: медленный плагин
  замедляет скан на каждом детекте. Сетевые вызовы — только с `-m 10` или
  `timeout 3`.
- Не запускайте `notify-send`, `logger`, `systemd-cat` без проверки, что
  сервис жив: на сервере или в WSL они блокируются на секунды. В готовых
  плагинах это сделано через `dbus-send`/сокеты и `timeout`.
- Плагин выполняется с правами пользователя, который запустил `shav`. Не
  читайте чужие секреты, не изменяйте файлы вне `$SHAV_STATE` без явной
  настройки.
- Всё, что пишете в файлы, создавайте с `mkdir -p` и `2>/dev/null || :`:
  `$SHAV_STATE` может быть недоступен на запись.
- Не вызывайте `shav scan` из плагина: это рекурсивный запуск (дочерний
  процесс загрузит те же плагины).
- Не полагайтесь на bash-измы (`[[ ]]`, массивы, `local`): связка — POSIX sh,
  плагины могут исполняться `dash`.
- Не дублируйте имена эвристик ядра (`Heuristic.Double-Ext`,
  `Heuristic.Script-Base64`, `Heuristic.PE-Packed`, `Heuristic.Zip-Bomb`…):
  один и тот же файл даст две находки. Своё имя должно описывать то, чего
  ядро не проверяет, — так сделаны `Heuristic.Shebang-Anomaly`,
  `Heuristic.Curl-Pipe-Script`, `Policy.Setuid-Unusual`.
- Плагины детекта работают на `scan_file`, а он приходит только с
  `--progress`; не рассчитывайте на него в обычном скане.

## 11. Совместимость с API 1

Плагины без метаданных продолжают работать: событие и функция указываются так
же, `shav plugin list` покажет их с `api 1`. Отличия API 2:

- метаданные в шапке (имя, версия, описание, теги);
- события `scan_start` и `on_quarantine`;
- хелперы `shav_log`, `shav_cfg`, `shav_have`, `shav_notify`, `shav_json_str`;
- управление `shav plugin on/off/list/info/doctor`;
- изоляция обработчика в подоболочке.

Миграция сводится к добавлению шапки и переходу на `shav_*`-хелперы.
