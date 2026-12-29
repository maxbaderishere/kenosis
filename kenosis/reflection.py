"""После встречи: спросить модель, что останется от пережитого.

Модель называет номера записей, а проверяет и применяет выбор ``Personality``. Пока модель думает,
личность не меняется.
"""

from __future__ import annotations

from kenosis.llm import CallError
from kenosis.personality import (
    MEMORY_LIMIT, WEIGHT_MAX, WEIGHT_MIN, WEIGHT_STEP, Change, Choice, Direction, Meeting, Personality,
    Shift,
)  # fmt: skip
from kenosis.roles import Brain, Tool

ATTEMPTS = 3  # первый ответ и две попытки исправить ошибку
SETTLE = "settle"
NOTHING = "-"
_DIRECTIONS = {"up": Direction.UP, "down": Direction.DOWN}


async def reflect(brain: Brain, personality: Personality, meeting: Meeting) -> Change | None:
    """Дать модели выбрать и применить её выбор. ``None``: верного выбора нет, личность прежняя.

    Об ошибке модель узнаёт и может ответить снова, в том числе после ответа без верного вызова
    (``CallError``). Другие сбои модели (``ModelError``) не скрываются.
    """
    personality.expect(meeting)
    memories = personality.memories
    keys = {str(number): r.key for number, r in enumerate((*memories, *meeting.events), 1)}
    changes: list[Change] = []

    def settle(remember: str, forget: str, priority: str = NOTHING, direction: str = NOTHING,
               because: str = NOTHING) -> str:
        choice = Choice(_named(remember, keys), _named(forget, keys),
                        _shift(priority, direction, because, keys))
        changes.append(personality.after_meeting(meeting, choice))
        return ""

    tool = Tool(SETTLE, "Решить, что останется в памяти после встречи.",
                _parameters(personality), settle)
    core = personality.core
    persona = (f"Ты {core.name}. {core.character}\nВстреча закончилась. В памяти помещается "
               f"{MEMORY_LIMIT} записей. Всё, что ты не выберешь, забудется. Записи хранятся дословно.")
    history = [
        *([f"Твои приоритеты: {personality.priorities}."] if personality.priorities else []),
        *(f"{'Ты помнишь' if number <= len(memories) else 'Было на встрече'}. {number}. {r.text}"
          for number, r in enumerate((*memories, *meeting.events), 1)),
    ]
    for _ in range(ATTEMPTS):
        try:
            name, arguments = await brain.choose(persona, tuple(history), [tool.schema()])
        except CallError as exc:
            history.append(f"Ошибка: {exc}")
            continue
        try:
            if name != SETTLE:
                raise ValueError(f"Сейчас доступно только действие {SETTLE}")
            tool.call(arguments)
        except ValueError as exc:
            history.append(f"Ошибка: {exc}")
        else:
            return changes[0]
    return None


def _parameters(personality: Personality) -> dict[str, str]:
    numbers = f"через запятую или {NOTHING}"
    parameters = {
        "remember": f"Номера событий встречи, которые нужно запомнить, {numbers}",
        "forget": f"Номера прежних воспоминаний, которые нужно забыть, {numbers}. "
                  "Сколько забыть, решаешь ты, но новое должно поместиться",
    }
    if personality.priorities:
        parameters |= {
            "priority": f"Какой приоритет сдвинуть: {', '.join(personality.priorities)} или {NOTHING}",
            "direction": f"up или down на {WEIGHT_STEP} в границах от {WEIGHT_MIN} до {WEIGHT_MAX}, "
                         f"без сдвига {NOTHING}",
            "because": f"Номер записи, из-за которой ты его сдвигаешь, без сдвига {NOTHING}. "
                       "Она должна остаться в памяти",
        }
    return parameters


def _named(value: str, keys: dict[str, str]) -> tuple[str, ...]:
    """Ключи записей по номерам, которые назвала модель."""
    if value.strip() == NOTHING:
        return ()
    numbers = [part.strip() for part in value.split(",")]
    if unknown := [number for number in numbers if number not in keys]:
        raise ValueError(f"Записи с номером {unknown[0]!r} нет")
    return tuple(keys[number] for number in numbers)


def _shift(priority: str, direction: str, because: str, keys: dict[str, str]) -> Shift | None:
    fields = [field.strip() for field in (priority, direction, because)]
    if fields == [NOTHING] * 3:
        return None
    if NOTHING in fields:
        raise ValueError(f"Для сдвига нужны priority, direction и because, без сдвига везде {NOTHING}")
    if fields[1] not in _DIRECTIONS:
        raise ValueError("Направление сдвига — up или down")
    reasons = _named(fields[2], keys)
    if len(reasons) != 1:
        raise ValueError("Причина сдвига — одна запись")
    return Shift(fields[0], _DIRECTIONS[fields[1]], reasons[0])
