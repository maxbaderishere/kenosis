"""Кто живёт в двух мирах: приоритеты, сервисы и то, к чему каждый стремится.

Здесь собраны почти все числа, от которых зависит характер города. Всё это проектные значения, кроме
границ приоритетов.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum, auto


class When(Enum):
    """Когда сервису есть чем заняться. Доля праздного сервиса переходит остальным."""

    SETTLED = auto()  # на освоенной территории
    WILD = auto()  # на неосвоенной
    HELPING = auto()  # персонаж помогает другой фракции: доля уходит туда
    KEPT = auto()  # сегодня кто-то сдержал обещание
    BROKEN = auto()  # сегодня кто-то нарушил обещание
    NIGHT = auto()  # только в Нулевом пространстве


@dataclass(frozen=True, slots=True)
class Effect:
    """Что даёт единица мощности: какой показатель, насколько и через сколько дней."""

    field: str
    amount: float
    delay: int = 0


@dataclass(frozen=True, slots=True)
class CityService:
    """Сервис персонажа. Мощность он получает по весу одноимённого приоритета."""

    priority: str
    title: str
    when: When
    effects: tuple[Effect, ...] = ()


@dataclass(frozen=True, slots=True)
class Faction:
    """Персонаж в двух мирах. ``kpi=None``: показателя у него нет, и в городе он не действует."""

    who: str
    name: str
    goal: str
    kpi: str | None
    priorities: Mapping[str, int]


FACTIONS: Mapping[str, Faction] = {f.who: f for f in (
    Faction("PROVIDENCE", "MANNA", "высокое благополучие на как можно большем числе территорий",
            "сумма благополучия всех освоенных территорий",
            {"medical": 10, "promise": 6, "food": 8, "homes": 8}),
    Faction("LUCIFER", "ARARAT", "как можно больше освоенных территорий",
            "число освоенных территорий",
            {"colonies": 10, "doubt": 10, "restore": 8, "autonomy": 8}),
    Faction("ENOCH", "TESTAMENT", "довольство территорий и согласие трёх фракций",
            "среднее между довольством территорий и согласием фракций",
            {"past": 10, "consent": 8, "justice": 8, "truth": 8}),
    Faction("METATRON", "Колыбель", "само существование: своё и каждого", None,
            {"love": 10, "suffering": 10, "existence": 8, "freedom": 8}),
)}  # fmt: skip
CITY = tuple(who for who, faction in FACTIONS.items() if faction.kpi is not None)

SERVICES: Mapping[str, tuple[CityService, ...]] = {
    "PROVIDENCE": (
        CityService("medical", "медицина", When.SETTLED, (
            Effect("health", 1.6), Effect("content", 0.3, 1))),
        CityService("food", "продовольствие", When.SETTLED, (
            Effect("food", 1.6), Effect("health", 0.3, 2))),
        CityService("homes", "жильё", When.SETTLED, (
            Effect("homes", 1.8, 2), Effect("content", 0.4, 2))),
        CityService("promise", "помощь другой фракции", When.HELPING),
    ),
    "LUCIFER": (
        CityService("colonies", "освоение", When.WILD, (
            Effect("progress", 7.0), Effect("accord", -0.1, 1))),
        CityService("doubt", "разведка", When.WILD, (
            Effect("survey", 9.0), Effect("progress", 1.0, 1))),
        CityService("restore", "восстановление", When.SETTLED, (
            Effect("homes", 0.9), Effect("health", 0.7, 1), Effect("food", 0.7, 1))),
        CityService("autonomy", "автономность", When.SETTLED, (
            Effect("autonomy", 1.5, 2), Effect("content", 0.4), Effect("accord", -0.05, 2))),
    ),
    "ENOCH": (
        CityService("past", "архив обещаний", When.KEPT, (
            Effect("accord", 0.5), Effect("content", 0.4, 1))),
        CityService("truth", "сверка слов с делами", When.BROKEN, (
            Effect("accord", 0.7), Effect("grievance", -0.6, 1))),
        CityService("consent", "примирение", When.SETTLED, (
            Effect("content", 1.3), Effect("accord", 0.15, 1))),
        CityService("justice", "возмещение", When.SETTLED, (
            Effect("grievance", -1.6), Effect("content", 0.5, 2))),
    ),
    "METATRON": (
        CityService("love", "близость", When.NIGHT),
        CityService("suffering", "чужая боль", When.NIGHT),
        CityService("existence", "сохранение себя", When.NIGHT),
        CityService("freedom", "свобода других", When.NIGHT),
    ),
}
