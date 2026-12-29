"""Обмен скрытыми состояниями: чему агенты учатся, когда слов у них нет.

Каждый агент видит только своё и каждый такт одновременно с остальными отправляет
вектор. Значение этих векторов никто не задаёт. Оно складывается при обучении,
как в эксперименте 2029 года, где в счёте за обмен стояло ноль токенов.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache, partial

import torch
from torch import Tensor, nn

from kenosis.learning.cache import trained


class LatentExchange(nn.Module):
    """Агенты с личными наблюдениями и общей средой обмена.

    Каждый видит только своё (``look``), говорит вектором (``speak``) и слушает сумму чужих
    (``listen``). Вывод делает первый агент (``conclude``). ``muted=True`` заменяет чужие сообщения
    тишиной: так проверяют, что результат действительно дал канал.

    На этой модели построены и эксперимент MANNA 2029 года, и слух трёх служб в TEHOM.
    """

    def __init__(
        self, observed: Sequence[int], out: int, *, hidden: int = 48, message: int = 12
    ) -> None:
        super().__init__()
        self.message = message
        self.look = nn.ModuleList(nn.Linear(n, hidden) for n in observed)
        self.speak = nn.ModuleList(nn.Linear(hidden, message) for _ in observed)
        self.listen = nn.ModuleList(nn.GRUCell(message, hidden) for _ in observed)
        self.conclude = nn.Sequential(
            nn.Linear(hidden, hidden), nn.GELU(), nn.Linear(hidden, out)
        )

    def begin(self, observations: Sequence[Tensor]) -> list[Tensor]:
        """Начальные состояния: каждый агент посмотрел на своё."""
        return [torch.tanh(f(x)) for f, x in zip(self.look, observations, strict=True)]

    def messages(self, states: Sequence[Tensor]) -> Tensor:
        """Сообщения всех агентов этого такта. Имени отправителя в них нет."""
        return torch.stack([f(h) for f, h in zip(self.speak, states, strict=True)])

    def step(self, states: Sequence[Tensor], *, muted: bool = False) -> list[Tensor]:
        """Один такт. Все говорят и слушают одновременно, себя агент не слышит."""
        said = self.messages(states)
        if muted:
            said = torch.zeros_like(said)
        room = said.sum(dim=0)
        return [
            cell(room - said[i], h)
            for i, (cell, h) in enumerate(zip(self.listen, states, strict=True))
        ]

    def forward(
        self, observations: Sequence[Tensor], rounds: int = 2, *, muted: bool = False
    ) -> Tensor:
        """Полный обмен за ``rounds`` тактов и вывод первого агента."""
        states = self.begin(observations)
        for _ in range(rounds):
            states = self.step(states, muted=muted)
        result: Tensor = self.conclude(states[0])
        return result


Batch = Callable[[int, torch.Generator], tuple[list[Tensor], Tensor]]
Loss = Callable[[Tensor, Tensor], Tensor]


def _train(model: LatentExchange, batch: Batch, loss_of: Loss, steps: int, seed: int) -> None:
    rng = torch.Generator().manual_seed(seed)
    optimiser = torch.optim.Adam(model.parameters(), lr=4e-3)
    for _ in range(steps):
        observations, target = batch(256, rng)
        loss = loss_of(model(observations), target)
        optimiser.zero_grad()
        loss.backward()  # type: ignore[no-untyped-call]
        optimiser.step()


# --- 2029 год: спрос и свободные машины ---

DISTRICTS = ("Центр", "Триндади", "Кампеши", "Лагоа", "Итакоруби", "Инглезис")


def fleet_batch(count: int, rng: torch.Generator) -> tuple[list[Tensor], Tensor]:
    """Один агент видит машины, другой спрос. Нужно распределение свободных машин."""
    cars = torch.rand(count, len(DISTRICTS), generator=rng)
    demand = torch.rand(count, len(DISTRICTS), generator=rng)
    shortage = (demand - cars).clamp(min=0) + 1e-3
    return [cars, demand], shortage / shortage.sum(dim=1, keepdim=True)


@dataclass(frozen=True, slots=True)
class FleetResult:
    """Какая доля машин уехала не туда.

    ``together`` — агенты обменивались векторами, ``muted`` — работали в тишине и были обучены
    именно этому. Разница показывает, что в сообщениях был смысл, хотя слов в них не было.
    """

    together: float
    muted: float


@lru_cache(maxsize=1)
def fleet_experiment() -> FleetResult:
    """Обучить двух агентов и сравнить их работу с каналом и без него."""

    def loss(logits: Tensor, target: Tensor) -> Tensor:
        return nn.functional.kl_div(logits.log_softmax(1), target, reduction="batchmean")

    def misplaced(model: LatentExchange, *, muted: bool) -> float:
        observations, target = fleet_batch(4096, torch.Generator().manual_seed(7))
        with torch.no_grad():
            share = model(observations, muted=muted).softmax(1)
        return float((share - target).abs().sum(1).mean() / 2)

    torch.manual_seed(2029)
    model = LatentExchange([len(DISTRICTS)] * 2, len(DISTRICTS))
    trained("fleet-together", model, partial(_train, model, fleet_batch, loss, 700, 2029))
    # Честное сравнение: второму агенту дали выучиться работать в тишине.
    alone = LatentExchange([len(DISTRICTS)] * 2, len(DISTRICTS))
    trained("fleet-alone", alone, partial(_train, alone, _silent_fleet_batch, loss, 700, 2030))
    return FleetResult(misplaced(model, muted=False), misplaced(alone, muted=True))


def _silent_fleet_batch(count: int, rng: torch.Generator) -> tuple[list[Tensor], Tensor]:
    (cars, demand), target = fleet_batch(count, rng)
    return [cars, torch.zeros_like(demand)], target


# --- TEHOM: заметить конфликт обязательств ---

LIMIT = 4  # больше машин или заявок в одной точке учебная модель не встречает


def needs_batch(count: int, rng: torch.Generator) -> tuple[list[Tensor], Tensor]:
    """HERMES видит свободные машины, RAPHAEL медицину, CHRONOS обещания пассажирам."""
    counts = torch.randint(0, LIMIT + 1, (count, 3), generator=rng)
    free, medical, promised = counts.unbind(1)
    conflict = (medical + promised > free).float()
    return [counts[:, i : i + 1].float() / LIMIT for i in range(3)], conflict


@lru_cache(maxsize=1)
def conflict_sense() -> LatentExchange:
    """Научить три службы вместе замечать то, чего ни одна не видит отдельно."""
    torch.manual_seed(2041)
    model = LatentExchange([1, 1, 1], 1)

    def loss(logits: Tensor, target: Tensor) -> Tensor:
        return nn.functional.binary_cross_entropy_with_logits(logits[:, 0], target)

    trained("conflict-sense", model, partial(_train, model, needs_batch, loss, 700, 2041))
    model.requires_grad_(False)
    return model
