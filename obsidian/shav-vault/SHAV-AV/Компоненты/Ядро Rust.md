---
tags: [shav, компонент]
updated: 2026-12-04
---
# Ядро скана — Rust (bin/shav-scan)

Быстрый **альтернативный** сканер. С 2.8.0 ядро по умолчанию — Python
(`engine_default=py`), Rust включается `SHAV_ENGINE=rs` или
`engine_default=rs`; остаётся самым быстрым на больших деревьях.

- обход ФС, sha256, regex по содержимому (своя Pike VM) и по имени, прогресс (PROG)
- команды: `scan`, `check`, `selftest`, `version`
- протокол: `DB / THREAT / SKIP / PROG / DONE / ERR`, коды 0/1/2, `core=rs`
- карантином, сетью и плагинами не занимается — это [[Связующий слой sh]]
- резерв есть: если Rust не собран, скан идёт через [[Ядро Python (скан и сеть)|Python-ядро]]
