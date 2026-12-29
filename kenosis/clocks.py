"""Часы симуляции. Каждая шкала отвечает только за своё (§3.3).

* внешнее время мира одно на всех, в нём одновременно живут все задачи;
* монотонная шкала координатора ограничивает срок разрешения;
* часы сцены упорядочивают видимое и могут стоять на паузе;
* индивидуальные часы оценивают прожитое субъектом.
"""

from __future__ import annotations

import asyncio
import selectors
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import Any, TypeVar

T = TypeVar("T")


class WorldTime:
    """Внешнее время мира в миллисекундах, общее для всех задач.

    Берётся у цикла событий. В сценариях и тестах цикл виртуальный (см.
    ``run_virtual``), в консоли настоящий. Код между ними не различает.
    """

    def __init__(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._origin = self._loop.time()

    @property
    def now(self) -> int:
        """Миллисекунды с создания мира."""
        return round((self._loop.time() - self._origin) * 1000)

    async def sleep(self, ms: float) -> None:
        """Подождать внешнее время. Остальные задачи мира при этом живут."""
        await asyncio.sleep(ms / 1000)


class NothingCanHappen(RuntimeError):
    """Все ждут друг друга, и ни одно событие уже не наступит.

    Возникает только в виртуальном времени. В настоящем такая же ошибка выглядела бы как вечное
    молчание, поэтому сценарии и тесты идут в ``VirtualTimeLoop``.
    """


class _JumpingSelector(selectors.SelectSelector):
    """Вместо ожидания переводит виртуальные часы к ближайшему событию."""

    def __init__(self) -> None:
        super().__init__()
        self.now = 0.0

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        ready = super().select(0)
        if ready:
            return ready
        if timeout is None:
            raise NothingCanHappen("взаимное ожидание: в мире не осталось ни одного события")
        self.now += max(timeout, 0.0)
        return []


class VirtualTimeLoop(asyncio.SelectorEventLoop):
    """Цикл событий, где час проходит мгновенно, а одновременность воспроизводима."""

    def __init__(self) -> None:
        self._jumping = _JumpingSelector()
        super().__init__(self._jumping)
        # Иначе на Windows события в пределах 15 мс слипаются в одно.
        self._clock_resolution = 1e-6

    def time(self) -> float:
        return self._jumping.now


def run_virtual(main: Coroutine[Any, Any, T]) -> T:
    """Выполнить сценарий в виртуальном времени."""
    with asyncio.Runner(loop_factory=VirtualTimeLoop) as runner:
        return runner.run(main)


class CoordinatorClock:
    """Монотонная шкала координатора.

    ``epoch`` называет саму шкалу. После перезапуска числа могут повториться,
    поэтому без имени шкалы старый договор снова показался бы действующим.
    """

    def __init__(self, time: WorldTime, epoch: str, start: int = 0) -> None:
        self._time = time
        self._origin = time.now - start
        self.epoch = epoch

    @property
    def now(self) -> int:
        """Время по этой шкале. С числами другой ``epoch`` его сравнивать нельзя."""
        return self._time.now - self._origin


def stamp(ms: int) -> str:
    """Относительное время журнала: +ММ:СС.мс (референс, §13.5)."""
    seconds, rest = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    return f"+{minutes:02}:{seconds:02}.{rest:03}"


class SceneClock:
    """Часы сцены. Их пауза не влияет на срок договоров.

    По ним упорядочено видимое участникам. Срок разрешения идёт по ``CoordinatorClock``, поэтому
    остановить сцену, чтобы продлить договор, нельзя. У закрытой сцены часы стоят навсегда.
    """

    def __init__(self, time: WorldTime) -> None:
        self._time = time
        self._elapsed = 0
        self._resumed_at: int | None = time.now
        self._stopped = False

    @property
    def now(self) -> int:
        """Сколько времени прошло в самой сцене, без пауз."""
        if self._resumed_at is None:
            return self._elapsed
        return self._elapsed + self._time.now - self._resumed_at

    def pause(self) -> None:
        """Остановить время сцены. Внешнее время и сроки договоров идут дальше."""
        self._elapsed = self.now
        self._resumed_at = None

    def resume(self) -> None:
        """Продолжить после паузы. Часы закрытой сцены уже не пойдут."""
        if self._resumed_at is None and not self._stopped:
            self._resumed_at = self._time.now

    def stop(self) -> None:
        """Остановить навсегда: у закрытой сцены время больше не идёт."""
        self.pause()
        self._stopped = True


@dataclass(frozen=True, slots=True)
class SubjectiveClock:
    """Индивидуальные часы: сколько прожито за внешний интервал.

    За один общий акт участники могут прожить разное время: две секунды у Габриэла и пять у
    Провиденс вместе дают семь душа-секунд. ``rate`` — во сколько раз субъективное время идёт
    быстрее внешнего.

    ``rate=None`` означает, что часы недоступны. Тогда длительность неизвестна, и это не то же
    самое, что ноль.
    """

    rate: float | None = 1.0

    def felt(self, external_ms: int) -> int | None:
        """Сколько прожито за ``external_ms``. ``None``: часы молчат, длительность неизвестна."""
        return None if self.rate is None else round(external_ms * self.rate)
