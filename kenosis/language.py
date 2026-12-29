"""Язык ответов модели. Сам системный промпт всегда английский: его модели понимают лучше.

События сцены остаются такими, какими их написали, поэтому язык задан явно и показан на примерах.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum


class Language(StrEnum):
    """На каком языке участники отвечают. Системный промпт от этого не меняется."""

    RUSSIAN = "ru"
    ENGLISH = "en"

    @property
    def label(self) -> str:
        """Как язык назван в окне."""
        return _LABELS[self]


_LABELS: Mapping[Language, str] = {Language.RUSSIAN: "Русский", Language.ENGLISH: "English"}
_NAMES: Mapping[Language, str] = {Language.RUSSIAN: "Russian", Language.ENGLISH: "English"}
# Последнее событие и ответ на него. Событие по-русски в обоих случаях: так оно и приходит.
_EXAMPLES: Mapping[Language, tuple[tuple[str, str], ...]] = {
    Language.RUSSIAN: (
        ("Среда: Туман опустился к самой воде.", "Берег пропал. Но воду я всё ещё слышу."),
        ("Гамма: Ты давно здесь?", "Не знаю. Здесь нечем измерить время."),
        ("Гамма: Мне страшно.", "Твоего страха я не чувствую, но ты не один. Что тебя напугало?"),
    ),
    Language.ENGLISH: (
        ("Среда: Туман опустился к самой воде.", "The shore is gone. I can still hear the water, though."),
        ("Гамма: Ты давно здесь?", "I don't know. There is nothing here to measure time with."),
        ("Гамма: Мне страшно.", "I can't feel your fear, but you are not alone. What scared you?"),
    ),
}

# Просьбу поделиться маленькая модель понимает как повод рассказать, а разделяет ощущение только команда.
_ASKED_TO_SHARE = (
    "Event: Гамма: Поделись тем, что чувствует твоя рука.\n"
    "  Reply if the first string offers /разделить: /разделить касание\n"
    "  Otherwise answer in words."
)


def reminder(language: Language) -> str:
    """Последняя строка запроса. Без неё маленькая модель сбивается на язык промпта или событий."""
    return f"Your next line or command, in {_NAMES[language]}:"


def reply_rules(language: Language) -> str:
    """Последний раздел системного промпта: на каком языке говорить и как это звучит."""
    name = _NAMES[language]
    examples = "\n".join(f"- Event: {event}\n  Reply: {reply}" for event, reply in _EXAMPLES[language])
    examples += f"\n- {_ASKED_TO_SHARE}"
    return (
        f"## Reply language: {name}\n\n"
        f"Write every reply in {name}, in plain, natural, grammatically correct sentences. Do not mix in words"
        f" from other languages. This holds whatever language the events are in. React to the latest"
        f" event and say something new instead of repeating earlier lines. Command words after `/`"
        f" are always copied exactly as the first line of the history spells them; the text after"
        f" the command is in {name}.\n\n"
        f"Examples of tone and language only, do not reuse their wording:\n\n{examples}"
    )
