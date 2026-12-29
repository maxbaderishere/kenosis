"""KENOSIS и THEOSIS: добровольное сужение и внешнее расширение способностей (§4.3)."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager


class NotYours(PermissionError):
    """Менять границы субъекта может только он сам.

    Даже чужая помощь через THEOSIS начинается с собственного решения того, кому помогают.
    """


class Faculties:
    """Операции, доступные субъекту сейчас.

    ``kenosis`` временно убирает собственные способности: Провиденс отказывается от прогноза ответа,
    Люцифер — от перебора возражений. ``theosis`` временно добавляет чужие, взятые из внешней
    рабочей области. Оба действуют, пока открыт контекст, и вкладываются друг в друга.

    Это инженерный кенозис: субъект ограничивает себя сам и на время. Растворения границ, о котором
    говорит доктрина Плеромы, здесь нет.
    """

    def __init__(self, who: str, own: Iterable[str]) -> None:
        self.who = who
        self._own = frozenset(own)
        self._waived: list[frozenset[str]] = []
        self._lent: list[frozenset[str]] = []

    @property
    def unaided(self) -> frozenset[str]:
        """Что субъект может без внешней опоры."""
        return self._own.difference(*self._waived)

    @property
    def available(self) -> frozenset[str]:
        """Всё, что субъект может сейчас, вместе с внешней опорой."""
        return self.unaided.union(*self._lent)

    @contextmanager
    def kenosis(self, by: str, *waived: str) -> Iterator[None]:
        """Отказаться от части способностей, пока открыт контекст."""
        self._require_self(by)
        if missing := set(waived) - self._own:
            raise ValueError(f"нельзя отказаться от того, чего нет: {', '.join(sorted(missing))}")
        yield from self._during(self._waived, frozenset(waived))

    @contextmanager
    def theosis(self, by: str, *lent: str) -> Iterator[None]:
        """Работать с внешней рабочей областью. Собственных способностей она не меняет."""
        self._require_self(by)
        yield from self._during(self._lent, frozenset(lent))

    def can_finish_alone(self, unfinished: Iterable[str]) -> bool:
        """Проверка перед выходом из THEOSIS. Она предупреждает, но не удерживает."""
        return self.unaided >= set(unfinished)

    def _require_self(self, by: str) -> None:
        if by != self.who:
            raise NotYours(f"{by} не может менять способности {self.who}")

    @staticmethod
    def _during(stack: list[frozenset[str]], change: frozenset[str]) -> Iterator[None]:
        stack.append(change)
        try:
            yield
        finally:
            stack.remove(change)
