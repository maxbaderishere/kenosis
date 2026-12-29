"""Подключение моделей: адреса, ключи и назначение слотов участникам."""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping

from dotenv import dotenv_values

from kenosis.language import Language
from kenosis.llm import DEEPSEEK, GEMINI, GPT, ChatModel
from kenosis.local import on_this_computer

_ROUTER = "https://openrouter.ai/api/v1"
MIX_SLOTS = ("DEEPSEEK", "GEMINI", "GPT")
PROVIDERS = {
    "A": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b", "GROQ_API_KEY"),
    "B": (_ROUTER, "openrouter/free", "OPEN_ROUTER_API"),
    "DEEPSEEK": (_ROUTER, DEEPSEEK, "OPEN_ROUTER_API"),
    "GEMINI": (_ROUTER, GEMINI, "OPEN_ROUTER_API"),
    "GPT": (_ROUTER, GPT, "OPEN_ROUTER_API"),
}
SONNET = "anthropic/claude-sonnet-5.6"


def configuration() -> dict[str, str]:
    """Настройки из ``.env``. Переменные окружения важнее."""
    values = dotenv_values(".env", encoding="utf-8-sig", interpolate=False)
    config = {k: v for k, v in values.items() if v is not None}
    config.update(os.environ)
    return config


def remote(slot: str, config: Mapping[str, str], language: Language = Language.RUSSIAN) -> ChatModel:
    """Модель из слота. Свой адрес требует и своей модели, и своего ключа.

    Серверу на этом компьютере ключ не нужен.
    """
    prefix = f"KENOSIS_{slot}_"
    base, default_model, variable = PROVIDERS[slot]
    url = config.get(prefix + "URL", base).strip().rstrip("/")
    model = config.get(prefix + "MODEL", default_model).strip()
    key = config.get(prefix + "KEY", "").strip()
    if url != base:
        if not config.get(prefix + "MODEL", "").strip() or not (key or on_this_computer(url)):
            raise ValueError(f"Для своего URL задайте {prefix}MODEL и {prefix}KEY")
    elif not key:
        key = config.get(variable, "").strip()
        if not key:
            raise ValueError(f"Для --live нужен {variable} или {prefix}KEY")
    return ChatModel(url, model, key, language)


def sonnet(config: Mapping[str, str], language: Language = Language.RUSSIAN) -> ChatModel:
    """Claude Sonnet через OpenRouter."""
    url, _, variable = PROVIDERS["B"]
    key = config.get(variable, "").strip()
    if not key:
        raise ValueError(f"Для Claude Sonnet нужен {variable}")
    return ChatModel(url, SONNET, key, language)


def assigned(assignments: Iterable[str], names: Iterable[str]) -> dict[str, str]:
    """Разобрать назначения ИМЯ=СЛОТ. Регистр не важен. Есть ли такой слот, решает вызывающий."""
    known = {name.casefold(): name for name in names}
    slots: dict[str, str] = {}
    for assignment in assignments:
        raw, _, slot = assignment.partition("=")
        name = known.get(raw.strip().casefold())
        if name is None or name in slots or not slot.strip():
            raise ValueError(f"Неверное или повторное назначение модели {assignment}")
        slots[name] = slot.strip().upper()
    return slots
