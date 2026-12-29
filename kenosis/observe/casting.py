"""Раздача голосов: кто озвучивает участников и в каком темпе."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from kenosis.llm import ChatModel, Model
from kenosis.observe.demo import Demo
from kenosis.observe.pace import Pace
from kenosis.providers import MIX_SLOTS, PROVIDERS, SONNET, configuration, remote, sonnet

LOCAL = "LOCAL"  # голос по правилам, без сети


class Voices(StrEnum):
    """Кто говорит за участников. По умолчанию запросов в сеть нет."""

    LOCAL = "Правила, без сети"
    LIVE = "Groq и OpenRouter"
    MIX = "DeepSeek, Gemini и GPT, платно"
    SONNET = "Claude Sonnet, платно"
    ENDLESS = "Claude Sonnet без предела, платно"


PACES: Mapping[Voices, Pace] = {
    Voices.LOCAL: Pace(),
    Voices.LIVE: Pace(interval=13, limit=10),
    Voices.MIX: Pace(interval=13, limit=3),
    Voices.SONNET: Pace(interval=13, limit=10),
    Voices.ENDLESS: Pace(endless=True),
}


class Casting:
    """Назначает голоса по очереди или по явному выбору участника."""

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
            raise ValueError(f"Модели {slot} нет. Доступны {', '.join(PROVIDERS)} и {LOCAL}")
        if self._voices is Voices.LOCAL:
            raise ValueError(f"Для {who}={slot} нужен --live")
        if self._voices not in (Voices.LIVE, Voices.MIX):
            raise ValueError(f"Участников озвучивает Claude Sonnet, указать можно только {who}={LOCAL}")

    def _model(self, who: str, slot: str) -> Model:
        if slot == LOCAL or self._voices is Voices.LOCAL:
            return Demo(self._given == 0, self._ark, who)
        if self._voices in (Voices.LIVE, Voices.MIX):
            slots = MIX_SLOTS if self._voices is Voices.MIX else ("A", "B")
            return remote(slot or slots[self._given % len(slots)], self._config)
        return sonnet(self._config)


def voiced_by(model: Model) -> str:
    if not isinstance(model, ChatModel):
        return "локальные правила, без запросов"
    if model.model == SONNET or any(model.model == PROVIDERS[slot][1] for slot in MIX_SLOTS):
        return f"{model.model}, платно"
    return model.model
