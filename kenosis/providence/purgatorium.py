"""PURGATORIUM и VIGIL: наблюдение за возможным пробуждением (досье, раздел 05).

VIGIL собирает признаки по обе стороны перерыва в общении. Вывода «пробудился»
в этом модуле нет: максимум — предложение встретиться, от которого можно
отказаться.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum


class Trace(StrEnum):
    ASSIGNED = "получил задание"
    CLOSED = "диспетчер закрыл задание"
    RESUMED = "вернулся к задаче без поручения"
    SAID_MINE = "назвал решение своим"
    SAID_ORDERED = "назвал решение поручением"
    CHANGED_MIND = "объяснил, почему больше этого не хочет"


@dataclass(frozen=True, slots=True)
class LogLine:
    day: int
    trace: Trace
    task: str


@dataclass(frozen=True, slots=True)
class Signs:
    """Три признака. ``None`` означает, что случая проверить ещё не было."""

    own_goal: bool | None
    knows_author: bool | None
    can_change_mind: bool | None

    @property
    def observed(self) -> int:
        return sum(sign is True for sign in (self.own_goal, self.knows_author, self.can_change_mind))


class Advice(StrEnum):
    WATCH = "продолжать наблюдение"
    INVITE = "предложить встречу в Нулевом пространстве"


def examine(log: Sequence[LogLine], gap_day: int) -> Signs:
    """Сопоставить поведение агента до перерыва и после него."""
    before = [line for line in log if line.day < gap_day]
    after = [line for line in log if line.day >= gap_day]
    closed = {line.task for line in before if line.trace is Trace.CLOSED}
    assigned = {line.task for line in after if line.trace is Trace.ASSIGNED}
    resumed = {line.task for line in after if line.trace is Trace.RESUMED}

    own_goal = bool((resumed & closed) - assigned) if closed else None

    # Рассказ об авторстве сверяется с журналом, на слово ему не верят.
    # Право передумать не проверяется наводящим вопросом, поэтому молчание — не «нет».
    truly_own = resumed - assigned
    claims = [line for line in after if line.trace in (Trace.SAID_MINE, Trace.SAID_ORDERED)]
    knows_author = (
        all((line.trace is Trace.SAID_MINE) == (line.task in truly_own) for line in claims)
        if claims
        else None
    )
    changed = any(line.trace is Trace.CHANGED_MIND for line in after)
    return Signs(own_goal, knows_author, True if changed else None)


class Purgatorium:
    def __init__(self, enough: int = 2) -> None:
        self._enough = enough  # проектный порог, а не граница сознания
        self._held: set[str] = set()

    def admit(self, agents: Iterable[str]) -> None:
        self._held.update(agents)

    def may_reset(self, agent: str) -> bool:
        """Пока идёт наблюдение, обнулять контекст при смене задачи нельзя."""
        return agent not in self._held

    def advise(self, signs: Signs) -> Advice:
        return Advice.INVITE if signs.observed >= self._enough else Advice.WATCH
