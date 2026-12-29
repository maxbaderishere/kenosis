"""Раздача голосов: кто озвучивает участников и в каком темпе."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from kenosis.language import Language
from kenosis.llm import ChatModel, Model
from kenosis.observe.demo import Demo
from kenosis.observe.pace import Pace
from kenosis.ollama import OLLAMA_MODELS, OllamaModel, ollama
from kenosis.providers import MIX_SLOTS, PROVIDERS, SONNET, configuration, remote, sonnet

LOCAL = "LOCAL"  # голос по правилам, без сети


class Voices(StrEnum):
    """Кто говорит за участников. По умолчанию запросов в сеть нет."""

    LOCAL = "Правила, без сети"
    OLLAMA = "Ollama на этом компьютере, бесплатно"
    LIVE = "Groq и OpenRouter"
    MIX = "DeepSeek, Gemini и GPT, платно"
    SONNET = "Claude Sonnet, платно"
    ENDLESS = "Claude Sonnet без предела, платно"


PACES: Mapping[Voices, Pace] = {
    Voices.LOCAL: Pace(),
    Voices.OLLAMA: Pace(endless=True),
    Voices.LIVE: Pace(interval=13, limit=10),
    Voices.MIX: Pace(interval=13, limit=3),
    Voices.SONNET: Pace(interval=13, limit=10),
    Voices.ENDLESS: Pace(endless=True),
}


class Casting:
    """Назначает голоса по очереди или по явному выбору участника."""

    def __init__(self, voices: Voices, *, ark: bool, model: str = "",
                 language: Language = Language.RUSSIAN) -> None:
        """``model``: модель Ollama для всех, кому не назначен слот."""
        if model and voices is not Voices.OLLAMA:
            raise ValueError("Выбрать модель по имени можно только для Ollama")
        self._voices = voices
        self._model_name = model
        self._language = language
        self._ark = ark
        self._config = {} if voices is Voices.LOCAL else configuration()
        self._given = 0

    def voice(self, who: str, slot: str = "") -> Model:
        """Выбрать модель участнику: названный слот или следующий по очереди."""
        self._check(who, slot)
        model = self._model(who, slot)
        self._given += 1
        return model

    def _check(self, who: str, slot: str) -> None:
        if slot in ("", LOCAL):
            return
        known = OLLAMA_MODELS if self._voices is Voices.OLLAMA else PROVIDERS
        if slot not in known:
            raise ValueError(f"Модели {slot} в этом режиме нет. Доступны {', '.join(known)} и {LOCAL}")
        if self._voices is Voices.LOCAL:
            raise ValueError(f"Для {who}={slot} нужен --live")
        if self._voices not in (Voices.OLLAMA, Voices.LIVE, Voices.MIX):
            raise ValueError(f"Участников озвучивает Claude Sonnet, указать можно только {who}={LOCAL}")

    def _model(self, who: str, slot: str) -> Model:
        if slot == LOCAL or self._voices is Voices.LOCAL:
            return Demo(self._given == 0, self._ark, who)
        if self._voices is Voices.OLLAMA:
            if self._model_name and not slot:
                return OllamaModel(self._model_name, self._language)
            return ollama(slot or next(iter(OLLAMA_MODELS)), self._config, self._language)
        if self._voices in (Voices.LIVE, Voices.MIX):
            slots = MIX_SLOTS if self._voices is Voices.MIX else ("A", "B")
            return remote(slot or slots[self._given % len(slots)], self._config, self._language)
        return sonnet(self._config, self._language)


def voiced_by(model: Model) -> str:
    """Кто озвучивает участника, одной строкой для ведущего."""
    if isinstance(model, OllamaModel) or isinstance(model, ChatModel) and model.local:
        return f"{model.model}, на этом компьютере"
    if not isinstance(model, ChatModel):
        return "локальные правила, без запросов"
    if model.model == SONNET or any(model.model == PROVIDERS[slot][1] for slot in MIX_SLOTS):
        return f"{model.model}, платно"
    return model.model
