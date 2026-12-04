---
tags: [shav, компонент]
updated: 2026-12-04
---
# Связующий слой sh (пускач + lib/)

С 2.6.0 `shav` ничего не сканирует — только связывает ядра и пользователя:

- пускач `shav`: CLI-диспетчер, отчёты (`report.awk` → JSON/jsonl/порог),
  карантин (`lib/quarantine.sh`: QMOV/manifest.db/restore), события плагинов
  (`init`, `scan_file`, `on_detect`, `post_scan`, находка через `shav_detect`),
  уведомления, `update-check`, `doctor`
- интерфейсы: `shav tui` (curses) и `shav gui` (GTK3); `shav-tui` / `shav-gui`
- **сеть с 2.7.0 не здесь**: `db update` и `update-check` делегируются
  [[Ядро Python (скан и сеть)|Python-ядру]] (`net update`/`net check`);
  curl/wget из пускача убраны
- `lib/`: quarantine.sh, report.awk, ed25519.py, clamav2shav.py — всё
- удалено в 2.6.0: `shav-cli.sh`, `lib/engine.sh`, `lib/core.sh`, `lib/db.sh`,
  delta/apply_delta.awk
