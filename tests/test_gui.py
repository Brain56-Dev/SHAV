#!/usr/bin/env python3
"""tests/test_gui.py — проверки GUI без показа окна (GTK4, stub backend).

Покрывают дефекты из issues #131–#138:
  * «Паспорт» не хранит данные прошлого запроса;
  * ошибка чтения не выдаётся за пустой список (Backend.error);
  * «Живой монитор» обновляется через фоновый путь;
  * «Настройки» перечитывают значения после записи.
Запускается из tests/test_all.sh (секция 14) под xvfb-run.
"""
import os
import sys

# запуск из корня: python3 tests/test_gui.py — пакет gui лежит рядом
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Gtk  # noqa: E402

from gui.backend import Backend  # noqa: E402
from gui.pages.live import LivePage  # noqa: E402
from gui.pages.passport import PassportPage  # noqa: E402
from gui.pages.settings import SettingsPage  # noqa: E402

FAILS = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


class StubHistory:
    def __init__(self, data):
        self.data = data

    def history(self, sha):
        return self.data


class StubConf:
    def __init__(self, conf):
        self.conf = dict(conf)

    def conf_list(self):
        return dict(self.conf)

    def conf_set(self, k, v):
        self.conf[k] = v
        return (0, "", "")

    def error(self, name):
        return ""


class StubLive:
    """Backend для живого монитора: фоновые вызовы выполняются сразу."""

    def __init__(self, running=True, events=None):
        self.running = running
        self.events_list = events or []

    def run_async(self, fn, on_done):
        on_done(fn())

    def daemon_running(self):
        return self.running

    def events(self, limit=100):
        return self.events_list


SHA = "a" * 64
HISTORY = {"sha256": SHA, "first_seen": 1797000000.0, "last_seen": 1797090000.0,
           "changes": 2, "trust": "watched",
           "verdicts": [
               {"ts": 1797090000.0, "path": "/tmp/x.exe", "engine": "py",
                "verdict": "threat", "score": 80,
                "signatures": ["EICAR-Test-File"]},
               {"ts": 1797080000.0, "path": "/tmp/y.exe", "engine": "rs",
                "verdict": "clean", "score": 0, "signatures": []}]}


def test_passport():
    page = PassportPage(StubHistory(HISTORY))
    page.entry.set_text(SHA)
    page.refresh()
    check(page._records.get("Вердиктов") == "2", "паспорт: вердикты из журнала")
    check(page._records.get("Движки") == "py, rs", "паспорт: движки")

    # #134: неверный хеш не должен оставлять прошлые данные
    page.entry.set_text("zz")
    page.refresh()
    check(not page._records, "паспорт: прошлые данные сброшены при ошибке")

    # недоступный журнал — тоже без прошлых данных и с состоянием
    page2 = PassportPage(StubHistory(None))
    page2.entry.set_text(SHA)
    page2.refresh()
    check(not page2._records, "паспорт: недоступный журнал не даёт данных")
    check(page2.history_body.get_first_child() is not None,
          "паспорт: состояние недоступности показано")


def test_backend_errors():
    be = Backend()

    def fail_cli(args, timeout=180):
        return (1, "", "нет доступа")

    orig = be._cli
    be._cli = fail_cli
    try:
        rows = be.quarantine_list()
        check(rows == [], "backend: карантин пуст при ошибке")
        check(bool(be.error("quarantine")), "backend: причина карантина сохранена")
        conf = be.conf_list()
        check(conf == {}, "backend: конфиг пуст при ошибке")
        check(bool(be.error("conf")), "backend: причина конфига сохранена")
    finally:
        be._cli = orig

    def ok_cli(args, timeout=180):
        return (0, "engine_default=py\n", "")

    be._cli = ok_cli
    try:
        conf = be.conf_list()
        check(conf.get("engine_default") == "py", "backend: конфиг прочитан")
        check(not be.error("conf"), "backend: ошибка снята после успеха")
    finally:
        be._cli = orig


def test_settings_refresh():
    stub = StubConf({"engine_default": "py", "scan_max_file_mb": "200"})
    page = SettingsPage(stub)
    page.refresh()
    check(len(page._entries) == 2, "настройки: ключи показаны")
    page._entries["engine_default"].set_text("rs")
    check(len(page._diff()) == 1, "настройки: diff видит изменение")
    # после сохранения страница перечитывает значения (#136)
    stub.conf["engine_default"] = "rs"
    page.refresh()
    check(page._entries["engine_default"].get_text() == "rs",
          "настройки: после обновления показано сохранённое значение")


def test_live_async():
    events = [{"ev": "threat", "ts": 1797090000.0, "path": "/tmp/x.exe",
               "engine": "py", "verdict": "threat"}]
    page = LivePage(StubLive(True, events))
    page.refresh_async()
    check(not page._busy, "живой монитор: фоновое обновление завершено")
    check(page.view.get_row_at_index(0) is not None,
          "живой монитор: события отрисованы")

    page2 = LivePage(StubLive(False, []))
    page2.refresh_async()
    check(page2.status_holder.get_first_child() is not None,
          "живой монитор: недоступность показана")


def main():
    test_passport()
    test_backend_errors()
    test_settings_refresh()
    test_live_async()
    if FAILS:
        print("GUI-ПРОВЕРКИ: FAIL (%d)" % len(FAILS))
        return 1
    print("GUI-ПРОВЕРКИ: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
