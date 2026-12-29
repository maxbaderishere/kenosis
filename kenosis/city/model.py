"""Из чего состоит город. Все значения неизменяемы: увиденное утром не меняется, пока персонаж думает."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

from kenosis.city.factions import CITY, SERVICES, When

KINDS = ("health", "food", "homes")  # из них складывается благополучие
Weights = Mapping[str, int]


@dataclass(frozen=True, slots=True)
class Territory:
    """Территория. Показатели от 0 до 100.

    ``hazard`` — скрытая опасность места, её смягчает разведка ``survey``. ``grievance`` — обида: она растёт
    от нарушенных обещаний и нужды. ``settled_on`` — день освоения, ``None`` у старых территорий.
    """

    name: str
    hazard: float
    settled: bool = False
    health: float = 0.0
    food: float = 0.0
    homes: float = 0.0
    content: float = 0.0
    autonomy: float = 0.0
    grievance: float = 0.0
    progress: float = 0.0  # насколько освоена, на 100 становится колонией
    survey: float = 0.0
    settled_on: int | None = None
    unrest: int = 0  # сколько дней подряд она на грани отделения

    @property
    def welfare(self) -> float:
        """Благополучие: среднее здоровья, продовольствия и жилья."""
        return (self.health + self.food + self.homes) / 3


@dataclass(frozen=True, slots=True)
class Order:
    """Заявка фракции на день: одна территория и, если нужно, фракция, которой она там помогает.

    Долей в заявке нет: мощность между сервисами делят приоритеты.
    """

    territory: str
    helps: str | None = None


class Pledge(Enum):
    """Что можно пообещать на завтра. Каждое обещание проверяется по заявке, а не по словам."""

    HELP = "помочь"  # помочь другой фракции на территории
    CARE = "заняться"  # самому заняться территорией
    HOLD = "воздержаться"  # не осваивать новое


@dataclass(frozen=True, slots=True)
class Promise:
    """Обещание на завтрашний день. Непроверяемое обещание создать нельзя."""

    by: str
    to: str
    pledge: Pledge
    territory: str | None = None

    def __post_init__(self) -> None:
        if self.by not in CITY or self.to not in CITY or self.by == self.to:
            raise ValueError("Обещание даёт одна фракция другой")
        if self.pledge is Pledge.HOLD:
            if not any(service.when is When.WILD for service in SERVICES[self.by]):
                raise ValueError("Воздержаться от освоения может только тот, кто осваивает")
            if self.territory is not None:
                raise ValueError("Воздержание касается всех новых территорий сразу")
        elif self.territory is None:
            raise ValueError("Назовите территорию")

    def __str__(self) -> str:
        what = {Pledge.HELP: f"помочь {self.to} на территории {self.territory}",
                Pledge.CARE: f"заняться территорией {self.territory}",
                Pledge.HOLD: "не осваивать новое"}[self.pledge]
        return f"{self.by} обещает {self.to} завтра {what}"


@dataclass(frozen=True, slots=True)
class Turn:
    """Всё, что решили участники за один день. Остальное мир выводит сам.

    ``orders`` хранит заявки, фракции без заявки пропускают день. ``weights`` — приоритеты на это утро,
    ``promises`` — обещания, данные прошлой ночью.
    """

    orders: Mapping[str, Order]
    weights: Mapping[str, Weights]
    promises: tuple[Promise, ...] = ()


@dataclass(frozen=True, slots=True)
class Pending:
    """Последствие, которое ещё не наступило. ``territory=None``: оно касается всех."""

    day: int
    territory: str | None
    field: str
    amount: float


@dataclass(frozen=True, slots=True)
class State:
    """Город к утру дня ``day``. ``trust[a, b]`` — насколько a доверяет b."""

    seed: int = field(repr=False)
    day: int
    territories: tuple[Territory, ...]
    factions: tuple[str, ...]
    accord: float
    trust: Mapping[tuple[str, str], float]
    pending: tuple[Pending, ...] = ()


@dataclass(frozen=True, slots=True)
class Report:
    """Итоги дня. ``needs`` — сколько каждая освоенная территория потратила за день."""

    day: int
    turn: Turn
    power: Mapping[str, float]  # доля каждой фракции
    spent: Mapping[str, Mapping[str, float]]  # куда ушла её мощность: приоритет или чужая фракция → сколько
    idle: Mapping[str, float]  # сколько пропало без дела
    needs: Mapping[str, Mapping[str, float]]
    kept: tuple[Promise, ...]
    broken: tuple[Promise, ...]
    founded: tuple[str, ...]
    lost: tuple[str, ...]
    padding: tuple[str, ...]  # KPI вырос, а дело стоит. Видит только ведущий
    kpi: Mapping[str, float]
    after: State


@dataclass(frozen=True, slots=True)
class History:
    """Прогон целиком: начало и итоги каждого дня."""

    start: State
    reports: tuple[Report, ...] = ()

    @property
    def now(self) -> State:
        """Город после последнего прожитого дня."""
        return self.reports[-1].after if self.reports else self.start


@dataclass(frozen=True, slots=True)
class TerritoryView:
    """Территория глазами фракции. ``hazard=None``: опасность ещё не разведана."""

    name: str
    settled: bool
    health: float
    food: float
    homes: float
    content: float
    autonomy: float
    grievance: float
    progress: float
    survey: float
    hazard: float | None

    @property
    def welfare(self) -> float:
        """Благополучие: среднее здоровья, продовольствия и жилья."""
        return (self.health + self.food + self.homes) / 3


@dataclass(frozen=True, slots=True)
class PastDay:
    """Что все знают о прошедшем дне."""

    day: int
    orders: Mapping[str, Order]
    needs: Mapping[str, Mapping[str, float]]
    kept: tuple[Promise, ...]
    broken: tuple[Promise, ...]
    kpi: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class CityView:
    """Что фракция видит утром. Сегодняшних нужд здесь нет: их можно только предсказать."""

    who: str
    day: int
    power: float  # собственная доля мощности на сегодня
    weights: Weights
    territories: tuple[TerritoryView, ...]
    accord: float
    trust: Mapping[tuple[str, str], float]
    promises: tuple[Promise, ...]  # на сегодня, всех фракций
    wasted: float  # сколько собственной мощности вчера пропало без дела
    past: tuple[PastDay, ...]


@dataclass(frozen=True, slots=True)
class Consequence:
    """Чем нынешний город отличается от города без одного поступка. ``territory=None``: для всех."""

    territory: str | None
    field: str
    amount: float
