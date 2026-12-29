"""Личность оболочки: характер, приоритеты и немногое, что она запомнила.

Это не Ковчег. Ковчег отвечает на вопрос «кто переживает?» и содержания не имеет, а личность
описывает, каков персонаж и что для него важно. Два соседних понятия тоже другие: ``Subject.biography``
хранит все прожитые акты QUALIA, а окно событий голоса — недавнюю ленту сцены.

После встречи модель выбирает, что запомнить, что ради этого забыть и какой приоритет сдвинуть. Она
только называет готовые записи: пересказать их своими словами нельзя. Размер шага, границы и число
воспоминаний задаёт код. Ни мира, ни моделей этот модуль не знает.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from enum import IntEnum

MEMORY_LIMIT = 7

# Проектные числа. Веса целые, поэтому сдвиг вверх и сдвиг вниз точно отменяют друг друга. Нижняя
# граница больше нуля: забросить собственный интерес совсем персонаж не может.
WEIGHT_MIN, WEIGHT_MAX, WEIGHT_STEP = 1, 20, 1


class WrongChoice(ValueError):
    """Выбор после встречи нельзя применить. Личность осталась прежней."""


@dataclass(frozen=True, slots=True)
class Core:
    """Ядро: имя и характер. От пережитого оно не меняется."""

    name: str
    character: str


@dataclass(frozen=True, slots=True)
class Recollection:
    """Исходная запись о событии. По ``key`` её можно найти в журнале и сравнить с чужой памятью.

    У свидетелей одного события ключ одинаковый.
    """

    key: str
    text: str

    def __post_init__(self) -> None:
        if not self.key.strip() or not self.text.strip():
            raise ValueError("У записи должны быть ключ и текст")

    def __str__(self) -> str:
        return f"[{self.key}] {self.text}"


@dataclass(frozen=True, slots=True)
class Meeting:
    """Законченная встреча глазами одного участника: всё, из чего он может выбирать."""

    name: str
    events: tuple[Recollection, ...]

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("У встречи должно быть имя")
        _require_distinct(self.events)


class Priorities(Mapping[str, int]):
    """Неизменяемый набор приоритетов. Вес — целое от ``WEIGHT_MIN`` до ``WEIGHT_MAX``."""

    __slots__ = ("_weights",)

    def __init__(self, weights: Mapping[str, int]) -> None:
        for name, weight in weights.items():
            if not name.strip():
                raise ValueError("У приоритета должно быть имя")
            if type(weight) is not int or not WEIGHT_MIN <= weight <= WEIGHT_MAX:
                raise ValueError(f"Вес приоритета {name} — целое от {WEIGHT_MIN} до {WEIGHT_MAX}")
        self._weights = dict(weights)

    def __getitem__(self, name: str) -> int:
        return self._weights[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._weights)

    def __len__(self) -> int:
        return len(self._weights)

    def __str__(self) -> str:
        return ", ".join(f"{name} {weight}" for name, weight in self._weights.items())

    def __repr__(self) -> str:
        return f"Priorities({self._weights})"

    @property
    def shares(self) -> dict[str, float]:
        """Доля каждого приоритета. В сумме они дают единицу."""
        total = sum(self._weights.values())
        return {name: weight / total for name, weight in self._weights.items()}


class Direction(IntEnum):
    """Куда сдвинуть приоритет."""

    UP = 1
    DOWN = -1


@dataclass(frozen=True, slots=True)
class Shift:
    """Сдвиг одного приоритета на шаг. ``because`` — ключ воспоминания, которое его объясняет."""

    priority: str
    direction: Direction
    because: str


@dataclass(frozen=True, slots=True)
class Choice:
    """Что решила модель: ключи новых и забытых записей и не больше одного сдвига."""

    remember: tuple[str, ...] = ()
    forget: tuple[str, ...] = ()
    shift: Shift | None = None


@dataclass(frozen=True, slots=True)
class Change:
    """Что изменила встреча. Это сведения для ведущего: самому персонажу забытое не показывают."""

    meeting: str
    remembered: tuple[Recollection, ...]
    forgotten: tuple[Recollection, ...]  # уступило место новому
    passed: tuple[Recollection, ...]  # было на встрече, но в память не попало
    shift: Shift | None
    before: Priorities
    after: Priorities

    def lines(self) -> tuple[str, ...]:
        """Строки журнала. Забытое записано полностью: в личности его больше нет."""
        lines = [
            *(f"запомнил {event}" for event in self.remembered),
            *(f"забыл {event}" for event in self.forgotten),
            *(f"не сохранил {event}" for event in self.passed),
        ]
        if self.shift is not None:
            name = self.shift.priority
            lines.append(f"приоритет {name} {self.before[name]} → {self.after[name]}, "
                         f"причина [{self.shift.because}]")
        return tuple(lines)


class Personality:
    """Личность одного персонажа. Меняет её только ``after_meeting``.

    ``core``, ``priorities`` и ``memories`` возвращают неизменяемые значения. Прочитанное раньше
    остаётся снимком, даже если личность с тех пор изменилась.
    """

    def __init__(self, core: Core, priorities: Mapping[str, int] | None = None,
                 memories: Iterable[Recollection] = ()) -> None:
        self._core = core
        self._priorities = Priorities(priorities or {})
        self._memories = tuple(memories)
        self._lived: set[str] = set()  # имена прожитых встреч
        _require_distinct(self._memories)
        if len(self._memories) > MEMORY_LIMIT:
            raise ValueError(f"Воспоминаний не больше {MEMORY_LIMIT}")

    @property
    def core(self) -> Core:
        """Неизменное ядро."""
        return self._core

    @property
    def priorities(self) -> Priorities:
        """Приоритеты на этот миг."""
        return self._priorities

    @property
    def memories(self) -> tuple[Recollection, ...]:
        """Воспоминания от давних к недавним."""
        return self._memories

    def lines(self) -> tuple[str, ...]:
        """Что о себе знает персонаж. Это данные для модели, а не инструкция."""
        own = (f"Твои приоритеты: {self._priorities}.",) if self._priorities else ()
        return *own, *(f"Ты помнишь: {memory.text}" for memory in self._memories)

    def expect(self, meeting: Meeting) -> None:
        """Проверить, что встреча для личности новая. Иначе ``ValueError``."""
        if meeting.name in self._lived:
            raise ValueError(f"Встреча {meeting.name} уже прожита")
        _require_distinct((*self._memories, *meeting.events))

    def after_meeting(self, meeting: Meeting, choice: Choice) -> Change:
        """Применить выбор целиком. При любой ошибке личность остаётся прежней.

        Каждую встречу проживают один раз, поэтому и сдвиг за неё возможен только один. ``WrongChoice``
        говорит об ошибке модели, другой ``ValueError`` — о неподходящей встрече.
        """
        self.expect(meeting)
        remembered, passed = _split(meeting.events, choice.remember,
                                    "Запомнить можно только событие этой встречи, и только один раз")
        forgotten, kept = _split(self._memories, choice.forget,
                                 "Забыть можно только своё воспоминание, и только один раз")
        if len(remembered) > MEMORY_LIMIT:
            raise WrongChoice(f"Запомнить можно не больше {MEMORY_LIMIT} событий")
        excess = max(0, len(self._memories) + len(remembered) - MEMORY_LIMIT)
        if len(forgotten) != excess:
            raise WrongChoice(f"Нужно забыть ровно столько, сколько не помещается. Сейчас это {excess}")
        memories = kept + remembered
        before = self._priorities
        after = before if choice.shift is None else _shifted(before, choice.shift, memories)

        self._memories, self._priorities = memories, after
        self._lived.add(meeting.name)
        return Change(meeting.name, remembered, forgotten, passed, choice.shift, before, after)


def _shifted(priorities: Priorities, shift: Shift, memories: tuple[Recollection, ...]) -> Priorities:
    if shift.priority not in priorities:
        raise WrongChoice(f"Такого приоритета нет. Есть {', '.join(priorities) or 'только характер'}")
    if shift.because not in {memory.key for memory in memories}:
        raise WrongChoice("Причиной сдвига может быть только то, что останется в памяти")
    weight = priorities[shift.priority] + shift.direction * WEIGHT_STEP
    if not WEIGHT_MIN <= weight <= WEIGHT_MAX:
        raise WrongChoice(f"Приоритет {shift.priority} уже на границе, дальше его не сдвинуть")
    return Priorities({**priorities, shift.priority: weight})


def _split(records: tuple[Recollection, ...], keys: tuple[str, ...], mistake: str,
           ) -> tuple[tuple[Recollection, ...], tuple[Recollection, ...]]:
    """Разделить записи на названные и остальные. Порядок событий сохраняется."""
    named = set(keys)
    if len(named) != len(keys) or not named <= {record.key for record in records}:
        raise WrongChoice(mistake)
    return (tuple(r for r in records if r.key in named), tuple(r for r in records if r.key not in named))


def _require_distinct(records: tuple[Recollection, ...]) -> None:
    if len({record.key for record in records}) != len(records):
        raise ValueError("Ключи записей не должны повторяться")
