---
tags: [shav, компонент]
updated: 2026-12-04
---
# Ядро Python — bin/shav-core-py (флагман с 2.8.0, версия ядра 2.1.1)

Третье ядро shav: Python 3, только stdlib. **Скан по умолчанию**
(`engine_default=py`), работает без компилятора — python3 есть почти в каждом
Linux.

## Роли
- **Скан по умолчанию**: тот же протокол, что у [[Ядро Rust]] — PROG/SKIP/THREAT/DONE
  с `core=py`, коды 0/1/2. POSIX-классы `[:space:]` и границы слов `\< \>`
  транслируются в Python-re; поля базы режутся с конца.
- **Эвристики**: `entropy` (Шеннон), `elf`, `zip`, `tar`, `dbl` (двойное
  расширение); включаются `scan_heuristics`, отключаются `none`.
- **Кэш вердиктов**: sqlite `$SHAV_STATE/verdicts.cache`, ключ
  `dev:ino:size:mtime:dbsha`; `scan_cache=1`.
- **Сеть (единственный сетевой узел)**: `net update` — основной URL +
  `db_update_mirrors`, sha256, Ed25519, дельты, `.bak`; `net check` — манифест
  релиза. Из пускача curl/wget убраны с 2.7.0.

## Связи
[[Связующий слой sh]] вызывает его как ядро скана по умолчанию и делегирует
`db update` / `update-check`. Дельты строит [[Ядро C++]], применяет — это ядро.
