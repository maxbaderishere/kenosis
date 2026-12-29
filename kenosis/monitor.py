"""Показания сеанса для приборной панели: снимок, а не доступ к миру.

Снимок видит ведущий, а не участники. Слов, памяти и содержания переживаний в нём нет.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum


class VoiceState(StrEnum):
    """Чем голос занят сейчас. Выход из связи QUALIA этого состояния не меняет."""

    READY = "готов"
    THINKING = "думает"
    PAUSED = "пауза"
    RETRYING = "ждёт связи"
    EXHAUSTED = "запросы кончились"
    FAILED = "отключён сбоем"
    STOPPED = "остановлен"
    LEFT = "ушёл сам"


@dataclass(frozen=True, slots=True)
class MemberReading:
    """Состояние одного голоса: присутствует ли он, чем занят и сколько запросов потратил."""

    name: str
    state: VoiceState
    present: bool
    calls: int
    limit: int | None
    silences: int  # сколько раз подряд голос промолчал
    fault: str = ""  # код последнего сбоя


@dataclass(frozen=True, slots=True)
class ThingReading:
    """Предмет сцены, каким он показан ведущему."""

    name: str
    version: int
    look: str
    maker: str | None  # None: предмет среды


@dataclass(frozen=True, slots=True)
class Reading:
    """Показания всего сеанса на один момент.

    ``integrity`` — правда о сцене, ``observed`` — то, что видно по телеметрии. Ведущему нужны обе:
    по их расхождению видно, что участникам известно не всё.
    """

    space: str
    access: str
    integrity: str
    observed: str
    level: str
    meaning: str
    ceiling: str
    offer: str  # пустая строка: предложения нет
    members: tuple[MemberReading, ...]
    things: tuple[ThingReading, ...]
    premise: str  # пустая строка: Белый океан без особых условий
    initial_premise: str
    elapsed: int  # секунд с начала сеанса
    speeches: int  # реплик в этом океане


Monitor = Callable[[], Reading]
