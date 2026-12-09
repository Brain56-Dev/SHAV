#!/usr/bin/env python3
# gui/protocol.py — типизация сообщений протокола shavd (6.1).
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Event:
    ev: str = ""                 # scan | verdict | threat | quarantine | undo | watch | drill
    ts: float = 0.0
    id: int = 0
    sha256: str = ""
    path: str = ""
    engine: str = ""
    verdict: str = ""
    score: int = 0
    payload: dict = field(default_factory=dict)

    @classmethod
    def from_json(cls, obj: dict) -> "Event":
        return cls(
            ev=str(obj.get("ev", "")),
            ts=float(obj.get("ts", 0) or 0),
            id=int(obj.get("id", 0) or 0),
            sha256=str(obj.get("sha256", "")),
            path=str(obj.get("path", "")),
            engine=str(obj.get("engine", "")),
            verdict=str(obj.get("verdict", "")),
            score=int(obj.get("score", 0) or 0),
            payload=obj.get("payload", obj),
        )


@dataclass
class Verdict:
    ts: float = 0.0
    path: str = ""
    engine: str = ""
    verdict: str = ""
    score: int = 0
    signatures: list = field(default_factory=list)

    @classmethod
    def from_json(cls, obj: dict) -> "Verdict":
        return cls(
            ts=float(obj.get("ts", 0) or 0),
            path=str(obj.get("path", "")),
            engine=str(obj.get("engine", "")),
            verdict=str(obj.get("verdict", "")),
            score=int(obj.get("score", 0) or 0),
            signatures=obj.get("signatures") or [],
        )


@dataclass
class FileHistory:
    sha256: str = ""
    first_seen: float = 0.0
    last_seen: float = 0.0
    changes: int = 0
    trust: str = "unknown"
    verdicts: list = field(default_factory=list)

    @classmethod
    def from_json(cls, obj: dict) -> "FileHistory":
        vs = [Verdict.from_json(v) for v in (obj.get("verdicts") or [])]
        return cls(
            sha256=str(obj.get("sha256", "")),
            first_seen=float(obj.get("first_seen") or 0),
            last_seen=float(obj.get("last_seen") or 0),
            changes=int(obj.get("changes", 0) or 0),
            trust=str(obj.get("trust", "unknown")),
            verdicts=vs,
        )


@dataclass
class Stats:
    verdicts: int = 0
    events: int = 0
    files: int = 0
    threats: int = 0
    uptime_s: int = 0

    @classmethod
    def from_json(cls, obj: dict) -> "Stats":
        if not isinstance(obj, dict):
            obj = {}
        return cls(
            verdicts=int(obj.get("verdicts", 0) or 0),
            events=int(obj.get("events", 0) or 0),
            files=int(obj.get("files", 0) or 0),
            threats=int(obj.get("threats", 0) or 0),
            uptime_s=int(obj.get("uptime_s", 0) or 0),
        )


TRUST_LABEL = {"trusted": "доверен", "watched": "наблюдается",
               "blocked": "заблокирован", "unknown": "неизвестно"}