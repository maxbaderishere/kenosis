"""Раздача голосов: кто озвучивает участников и в каком темпе."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from kenosis.llm import ChatModel, Model
from kenosis.observe.demo import Demo
from kenosis.observe.pace import Pace
from kenosis.providers import PROVIDERS, SONNET, configuration, remote, sonnet

LOCAL = "LOCAL"  # голос по правилам, без сети


class Voices(StrEnum):
    """Кто говорит за участников. По умолчанию запросов в сеть нет."""

    LOCAL = "Правила, без сети"
    LIVE = "Groq и OpenRouter"
    SONNET = "Claude Sonnet, платно"
    ENDLESS = "Claude Sonnet без предела, платно"


PACES: Mapping[Voices, Pace] = {
    Voices.LOCAL: Pace(),
    Voices.LIVE: Pace(interval=13, limit=10),
    Voices.SONNET: Pace(interval=13, limit=10),
    Voices.ENDLESS: Pace(endless=True),
}


class Casting:
    """Раздаёт модели из слотов A и B по очереди, Claude Sonnet или локальные правила."""

    def __init__(self, voices: Voices, *, ark: bool) -> None:
        self._voices = voices
        self._ark = ark
        self._config = {} if voices is Voices.LOCAL else configuration()
        self._given = 0

    def voice(self, who: str, slot: str = "") -> Model:
        self._check(who, slot)
        model = self._model(who, slot)
        self._given += 1
        return model

    def _check(self, who: str, slot: str) -> None:
        if slot in ("", LOCAL):
            return
        if slot not in PROVIDERS:
            raise ValueError(f"Модели {slot} нет. Доступны A, B и {LOCAL}")
        if self._voices is Voices.LOCAL:
            raise ValueError(f"Для {who}={slot} нужен --live")
        if self._voices is not Voices.LIVE:
            raise ValueError(f"Участников озвучивает Claude Sonnet, указать можно только {who}={LOCAL}")

    def _model(self, who: str, slot: str) -> Model:
        if slot == LOCAL or self._voices is Voices.LOCAL:
            return Demo(self._given == 0, self._ark, who)
        if self._voices is Voices.LIVE:
            return remote(slot or tuple(PROVIDERS)[self._given % len(PROVIDERS)], self._config)
        return sonnet(self._config)


def voiced_by(model: Model) -> str:
    if not isinstance(model, ChatModel):
        return "локальные правила, без запросов"
    return f"{model.model}, платно" if model.model == SONNET else model.model
