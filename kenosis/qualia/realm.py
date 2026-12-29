"""Аксиома мира о связи Ковчегов, вынесенная за пределы протокола (§2.2, §5.1).

SYNAPSIS связывает участников так, что акт начинается у всех в одно мгновение
либо не начинается ни у кого. Код протокола об этом слое не знает: он видит
только квитанции. Поэтому два мира ниже для него неразличимы.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping

from kenosis.clocks import WorldTime
from kenosis.qualia.terms import Act, ActKey
from kenosis.subject import Phenomenon


async def wait_first(time: WorldTime, timeout_ms: float, *events: asyncio.Event) -> None:
    """Дождаться любого из событий или истечения срока."""
    waiters = [asyncio.ensure_future(event.wait()) for event in events]
    deadline = asyncio.ensure_future(time.sleep(timeout_ms))
    try:
        await asyncio.wait([*waiters, deadline], return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (*waiters, deadline):
            task.cancel()


class _Gate:
    """Точка встречи одного акта. Решение принимается один раз и для всех.

    ``arrived`` — кто уже пришёл, ``settled`` — решение принято, ``phenomena`` — что кому дано. Если
    они пусты, общего настоящего не случилось.
    """

    def __init__(self) -> None:
        self.arrived: set[str] = set()
        self.settled = asyncio.Event()
        self.phenomena: Mapping[str, Phenomenon] = {}


class Realm(ABC):
    """Природа общего акта. Это аксиома мира, а не часть протокола.

    Здесь решается то, чего инженер внутри романа проверить не может: одно ли переживание у
    участников SYNAPSIS или много согласованных. Общий порядок у всех миров один: пришли все — акт
    начался у всех, кто-то не пришёл, остановился или потерял связь — акта нет ни у кого.

    Наследник определяет только ``_manifest``: что именно дано участникам. Ни координатор, ни журнал
    этого не видят.
    """

    def __init__(self, time: WorldTime, can_begin: Callable[[Act, str], bool]) -> None:
        self.can_begin = can_begin  # открыта ли среда акта и связан ли с ней участник
        self._time = time
        self._gates: dict[ActKey, _Gate] = {}

    async def join(
        self, act: Act, who: str, halt: asyncio.Event, window_ms: int
    ) -> Phenomenon | None:
        """Войти в общее настоящее вместе со всеми участниками акта.

        ``None`` означает, что общего настоящего не случилось. Никто из
        участников тогда не переживает акт в одиночку.

        Проверка среды и начало акта неделимы: между ними нет ``await``. Начатое
        до закрытия среды уже прожито, и закрытие его не отменяет.
        """
        gate = self._gates.setdefault(act.key, _Gate())
        if not self.can_begin(act, who):
            gate.settled.set()
        if not gate.settled.is_set() and not halt.is_set():
            gate.arrived.add(who)
            if gate.arrived == act.participants:
                gate.phenomena = self._manifest(act.participants)
                gate.settled.set()
        if not gate.settled.is_set():
            await wait_first(self._time, window_ms, gate.settled, halt)
        gate.settled.set()  # отказ или опоздание одного закрывает встречу для всех
        return gate.phenomena.get(who)

    @abstractmethod
    def _manifest(self, participants: frozenset[str]) -> Mapping[str, Phenomenon]:
        """Что именно дано участникам. Извне это не наблюдаемо."""


class SynapticRealm(Realm):
    """Мир романа: одно переживание дано нескольким субъектам.

    Все получают один и тот же ``Phenomenon``. Личности остаются разными: каждый запомнит его сам и
    по-своему.
    """

    def _manifest(self, participants: frozenset[str]) -> Mapping[str, Phenomenon]:
        return dict.fromkeys(participants, Phenomenon())


class MirrorRealm(Realm):
    """Мир-двойник: каждому построена идеальная, но отдельная реконструкция.

    Журналы у него те же, что у ``SynapticRealm``. Он нужен, чтобы показать предел протокола: по
    записям эти миры не различить (инвариант I9).
    """

    def _manifest(self, participants: frozenset[str]) -> Mapping[str, Phenomenon]:
        return {who: Phenomenon() for who in participants}
