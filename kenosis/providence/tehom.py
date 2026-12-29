"""TEHOM: бессознательное Провиденс (досье, разделы 03–04).

Службы обмениваются скрытыми векторами и сами улаживают почти всё. До внимания
Провиденс доходит только то, что уладить нельзя. Об остальном она не узнает,
если не поднимет журналы.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import torch

from kenosis.clocks import WorldTime
from kenosis.learning.exchange import LIMIT, LatentExchange

ROUND_MS = 5
ROUNDS = 2


@dataclass(frozen=True, slots=True)
class SemanticPacket:
    """Сообщение LCP. Отправителя в нём нет: для доставки он не нужен.

    ``latent_state`` — рабочее состояние службы, а не слова. ``confidence`` — насколько ясен вывод,
    ``priority`` — насколько вероятен конфликт, ``context_id`` — о каком участке речь.
    """

    latent_state: tuple[float, ...]
    confidence: float
    context_id: str
    priority: float
    ttl_ms: int = 2_000


@dataclass(frozen=True, slots=True)
class Situation:
    """Участок города. Целиком его не видит ни одна служба."""

    context_id: str
    free_cars: int
    medical: int
    promised: int

    def __post_init__(self) -> None:
        if not all(0 <= n <= LIMIT for n in (self.free_cars, self.medical, self.promised)):
            raise ValueError(f"в одной точке учитывается от 0 до {LIMIT} машин и заявок")


@dataclass(frozen=True, slots=True)
class Rise:
    """То, что поднялось из Бездны к вниманию.

    Участок, где обязательства столкнулись, и последние сообщения служб о нём. С этой минуты вопрос
    решает уже не TEHOM, а Провиденс.
    """

    situation: Situation
    packets: tuple[SemanticPacket, ...]


class Tehom:
    """TEHOM, Бездна: коллективное бессознательное Провиденс.

    Tensor Exchange Hub for Orchestrated Models. HERMES видит свободные машины, RAPHAEL —
    медицинские заявки, CHRONOS — обещания пассажирам. Ни одна служба не видит участка целиком, но
    после двух тактов обмена вместе они замечают, где на всех не хватит.

    ``settle`` обдумывает все участки сразу. Улаженное без внимания остаётся в ``settled``: это
    журнал, а не память, и вспомнить такое Провиденс не может. Поднимаются только конфликты.

    Осознавать себя агентам здесь не нужно. Если кто-то из них возвращается к собственной
    незавершённой цели, его место в Чистилище.
    """

    def __init__(self, time: WorldTime, sense: LatentExchange) -> None:
        self._time = time
        self._sense = sense
        self.settled: dict[str, Situation] = {}  # журнал: улажено без внимания Провиденс
        self.packets_exchanged = 0

    async def settle(self, situations: Sequence[Situation]) -> list[Rise]:
        """Обдумать все участки сразу. Вернуть те, где обязательства столкнулись."""
        view = torch.tensor(
            [(s.free_cars, s.medical, s.promised) for s in situations], dtype=torch.float32
        )
        states = self._sense.begin([view[:, i : i + 1] / LIMIT for i in range(3)])
        for _ in range(ROUNDS):
            said = self._sense.messages(states)
            states = self._sense.step(states)
            self.packets_exchanged += said.shape[0] * said.shape[1]
            await self._time.sleep(ROUND_MS)
        conflict = torch.sigmoid(self._sense.conclude(states[0])[:, 0]).tolist()

        risen = []
        for i, (situation, p) in enumerate(zip(situations, conflict, strict=True)):
            if p <= 0.5:
                self.settled[situation.context_id] = situation
                continue
            packets = tuple(
                SemanticPacket(tuple(vector.tolist()), abs(2 * p - 1), situation.context_id, p)
                for vector in said[:, i]
            )
            risen.append(Rise(situation, packets))
        return risen
