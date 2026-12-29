"""Темп голоса: паузы между запросами, предел и поведение после сбоя."""

from __future__ import annotations

from dataclasses import dataclass

LONGEST = 60.0  # дольше этого голос не ждёт ни после молчания, ни после сбоя
FIRST_RETRY = 5.0


@dataclass(frozen=True, slots=True)
class Pace:
    """``endless``: беседа без предела. Временный сбой пережидают, а долгое молчание разрежает запросы."""

    interval: float = 2.0
    limit: int | None = None
    endless: bool = False

    def allows(self, calls: int) -> bool:
        return self.limit is None or calls < self.limit

    def lull(self, silences: int) -> float:
        """Сколько ещё ждать нового после нескольких молчаний подряд."""
        return _doubled(self.interval, silences) if self.endless and silences else 0.0

    def retry(self, failures: int) -> float:
        """Пауза после сбоя с этим номером подряд, считая с единицы."""
        return _doubled(FIRST_RETRY, failures - 1)


def _doubled(base: float, times: int) -> float:
    return min(base * 2 ** min(times, 10), LONGEST)
