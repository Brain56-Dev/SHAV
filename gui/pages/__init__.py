#!/usr/bin/env python3
# gui/pages/__init__.py — реестр страниц GUI (6.1).
# Один файл = один экран = один класс с методом refresh().
# Импорты ленивы: страница не тянет зависимостей до активации.
from .dashboard import DashboardPage
from .scan import ScanPage
from .threats import ThreatsPage
from .quarantine import QuarantinePage
from .database import DatabasePage
from .log import LogPage
from .live import LivePage
from .timeline import TimelinePage
from .passport import PassportPage
from .anatomy import AnatomyPage
from .settings import SettingsPage
from .about import AboutPage

__all__ = [
    "DashboardPage", "ScanPage", "ThreatsPage", "QuarantinePage",
    "DatabasePage", "LogPage", "LivePage", "TimelinePage",
    "PassportPage", "AnatomyPage", "SettingsPage", "AboutPage",
]