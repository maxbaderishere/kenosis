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
NONE = "нет"  # так «ничего» объясняют модели: из-за «-» маленькая модель ставит минус перед номерами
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
        known = {memory.key for memory in memories}  # то, что он и так помнит, запоминать заново не нужно
        gone = _named(forget, keys)  # событие встречи можно не «забывать»: достаточно его не запомнить
        choice = Choice(tuple(key for key in _named(remember, keys) if key not in known and key not in gone),
                        tuple(key for key in gone if key in known),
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
            tool.call({field: value if value.strip() else NONE for field, value in arguments.items()})
        except ValueError as exc:
            history.append(f"Ошибка: {exc}")
        else:
            return changes[0]
    return None


def _parameters(personality: Personality) -> dict[str, str]:
    old = len(personality.memories)
    parameters = {
        "remember": f"Что запомнить: не больше {MEMORY_LIMIT} номеров событий встречи через запятую, "
                    f"например {old + 1},{old + 2}. Если ничего, напиши {NONE}",
        "forget": f"Что забыть: номера от 1 до {old} через запятую или {NONE}. "
                  f"Сколько забыть, решаешь ты, но новое должно поместиться: сейчас свободно мест "
                  f"{MEMORY_LIMIT - old}" if old else f"Прежних воспоминаний нет, напиши {NONE}",
    }
    if personality.priorities:
        parameters |= {
            "priority": f"Какой приоритет сдвинуть: {', '.join(personality.priorities)} или {NONE}",
            "direction": f"up или down на {WEIGHT_STEP} в границах от {WEIGHT_MIN} до {WEIGHT_MAX}, "
                         f"без сдвига {NONE}",
            "because": "Один номер: запись, из-за которой ты его сдвигаешь. Только из тех, что останется "
                       f"в памяти, то есть из remember или не забытых. Без сдвига {NONE}",
        }
    return parameters


def _is_nothing(value: str) -> bool:
    return value.strip().lower() in (NOTHING, NONE)


def _named(value: str, keys: dict[str, str]) -> tuple[str, ...]:
    """Ключи записей по номерам, которые назвала модель."""
    if _is_nothing(value):
        return ()
    numbers = [part.strip().lstrip("-") for part in value.split(",")]
    if unknown := [number for number in numbers if number not in keys]:
        raise ValueError(f"Записи с номером {unknown[0]!r} нет")
    return tuple(dict.fromkeys(keys[number] for number in numbers))


def _shift(priority: str, direction: str, because: str, keys: dict[str, str]) -> Shift | None:
    if _is_nothing(priority):
        return None  # без приоритета сдвигать нечего, что бы ни стояло в остальных полях
    fields = [field.strip() for field in (priority, direction, because)]
    if any(map(_is_nothing, fields)):
        raise ValueError(f"Для сдвига нужны priority, direction и because. Без сдвига priority — {NONE}")
    if fields[1] not in _DIRECTIONS:
        raise ValueError("Направление сдвига — up или down")
    reasons = _named(fields[2], keys)
    if len(reasons) != 1:
        raise ValueError("Причина сдвига — одна запись")
    return Shift(fields[0], _DIRECTIONS[fields[1]], reasons[0])
