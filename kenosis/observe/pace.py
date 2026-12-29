"""Темп голоса: паузы между запросами, предел и поведение после сбоя."""

from __future__ import annotations

import asyncio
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
        """Можно ли сделать ещё один запрос."""
        return self.limit is None or calls < self.limit

    def lull(self, silences: int) -> float | None:
        """Сколько ждать нового после стольких молчаний подряд. ``None``: пока оно не случится."""
        return _doubled(self.interval, silences) if self.endless else None

    def retry(self, failures: int) -> float:
        """Пауза после сбоя с этим номером подряд, считая с единицы."""
        return _doubled(FIRST_RETRY, failures - 1)


class Rounds:
    """Общие раунды: следующий начинается, когда предыдущий закончили все, кто ещё говорит.

    Голос, которому нечего добавить, пропускает раунд без запроса. Если раунд пропустили все, нового
    уже не случится, и беседа окончена.
    """

    def __init__(self, voices: int) -> None:
        self._voices = voices
        self._ready = 0
        self._active = False  # спрашивал ли кто-нибудь в этом раунде
        self._over = False
        self._next = asyncio.Event()

    async def wait(self, *, asked: bool = True) -> bool:
        """Закончить раунд и дождаться остальных. ``False``: раунд пропустили все."""
        self._ready += 1
        self._active |= asked
        start = self._next
        self._advance()
        await start.wait()
        return not self._over

    def leave(self) -> None:
        """Голос больше не говорит. Остальные его не ждут, но на последние слова ответить успеют."""
        self._voices -= 1
        self._active = True
        self._advance()

    def _advance(self) -> None:
        if self._ready >= self._voices:
            self._over |= not self._active
            start, self._next = self._next, asyncio.Event()
            self._ready, self._active = 0, False
            start.set()


def _doubled(base: float, times: int) -> float:
    return min(base * 2 ** min(times, 10), LONGEST)
