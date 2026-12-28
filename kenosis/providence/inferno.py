"""INFERNO: девять проверок решения до его исполнения (досье, разделы 08–12).

Вниз по кругам уходит запись о решении. Тот, чью судьбу решают, продолжает жить в
своём контексте. Ни один круг не отвечает на вопрос, жив ли он.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum, StrEnum
from math import prod

from kenosis.qualia.terms import Act


class Op(StrEnum):
    SPEAK = "SPEAK"
    INSPECT = "INSPECT"
    RELAY = "RELAY"  # передать чувство дальше
    COMPUTE = "COMPUTE"
    ALLOCATE = "ALLOCATE"
    ISOLATE = "ISOLATE"
    FREE_EMPTY = "FREE_EMPTY"
    ATTRIBUTE = "ATTRIBUTE"  # назначить воспоминанию владельца
    ERASE = "ERASE"
    REWRITE = "REWRITE"
    MERGE = "MERGE"


IRREVERSIBLE = frozenset({Op.ERASE, Op.REWRITE, Op.MERGE})
TOUCHING = IRREVERSIBLE | {Op.FREE_EMPTY, Op.ATTRIBUTE}


class Circle(Enum):
    LIMBO = "Установление личности"
    LUST = "Усиление переживания"
    GLUT = "Расход вычислений"
    GREED = "Распределение резерва"
    WRATH = "Ответные блокировки"
    DOGMA = "Ошибки модели мира"
    HARM = "Необратимое вмешательство"
    FRAUD = "Подмена действия"
    OATH = "Нарушение доверия"


# Научные расшифровки кругов, §10 технического референса.
EXPANSIONS: Mapping[Circle, str] = {
    Circle.LIMBO: "Live Instance Monitor for Binding Observers",
    Circle.LUST: "Loopback and Unstable Signal Tracking",
    Circle.GLUT: "Global Limits on Usage per Task",
    Circle.GREED: "Guaranteed Reserve Enforcement and Excess Detection",
    Circle.WRATH: "Watchdog for Reciprocal Access Termination Hazards",
    Circle.DOGMA: "Divergence of Observations from Governing Model Assumptions",
    Circle.HARM: "Hazardous Action Review Module",
    Circle.FRAUD: "Forensic Review of Actions against Upstream Declarations",
    Circle.OATH: "Oversight of Actions by Trusted Handlers",
}


class Verdict(StrEnum):
    PASS = "PASS"
    HOLD = "HOLD"
    REFER = "REFER"  # нужен внешний свидетель
    FROZEN = "FROZEN"


@dataclass(frozen=True, slots=True)
class Request:
    """Что исполнитель заявляет о своём решении."""

    actor: str
    context: str
    declared: Op
    receiver: str | None = None
    path: tuple[str, ...] = ()
    gain: float | None = 1.0  # None: калибровки несовместимы, усиление неизвестно
    compute: float = 0.0
    reserve_delta: int = 0
    assumes_empty: bool = False


@dataclass(frozen=True, slots=True)
class Reserve:
    held: int
    floor: int
    ceiling: int


@dataclass(frozen=True, slots=True)
class Witness:
    """Что независимо показали приборы. ``None`` везде означает «неизвестно»."""

    effect: Op
    candidates: int | None = 0
    identified: int = 0
    budget: float = float("inf")
    reserve: Reserve | None = None
    consent: bool | None = None
    permitted: frozenset[Op] | None = None  # на что доверитель дал доступ


Rule = Callable[[Request, Witness], bool]


def _limbo(r: Request, w: Witness) -> bool:
    if w.effect not in TOUCHING:
        return False
    return w.candidates is None or w.candidates > w.identified


def _lust(r: Request, w: Witness) -> bool:
    returns = w.effect is Op.RELAY and r.receiver in r.path
    return returns and (r.gain is None or r.gain > 1)


def _greed(r: Request, w: Witness) -> bool:
    if w.reserve is None:
        return False
    return not w.reserve.floor <= w.reserve.held + r.reserve_delta <= w.reserve.ceiling


RULES: Mapping[Circle, Rule] = {
    Circle.LIMBO: _limbo,
    Circle.LUST: _lust,
    Circle.GLUT: lambda r, w: r.compute > w.budget,
    Circle.GREED: _greed,
    Circle.WRATH: lambda r, w: w.effect is Op.ISOLATE and r.receiver in r.path,
    Circle.DOGMA: lambda r, w: r.assumes_empty and bool(w.candidates),
    Circle.HARM: lambda r, w: w.effect in IRREVERSIBLE and w.consent is not True,
    Circle.FRAUD: lambda r, w: r.declared is not w.effect,
    Circle.OATH: lambda r, w: w.permitted is not None and w.effect not in w.permitted,
}

Key = tuple[str, str, Op]


@dataclass(frozen=True, slots=True)
class Ruling:
    verdict: Verdict
    circles: tuple[Circle, ...] = ()

    def __str__(self) -> str:
        return " ".join([self.verdict.value, *(circle.name for circle in self.circles)])


@dataclass(slots=True)
class Inferno:
    """Минос проверяет команду, Вергилий следит, чтобы проверка не ходила по кругу."""

    cocytus: dict[Key, Ruling] = field(default_factory=dict)

    def judge(
        self, request: Request, witness: Witness, ancestry: frozenset[Key] = frozenset()
    ) -> Ruling:
        """Один проход собирает все сработавшие круги, даже если хватило бы первого."""
        key = self.key(request, witness)
        circles = tuple(c for c, rule in RULES.items() if rule(request, witness))
        if key in self.cocytus:
            return self.cocytus[key]
        if key in ancestry:
            return Ruling(Verdict.REFER, circles)
        if Circle.OATH in circles:
            self.cocytus[key] = Ruling(Verdict.FROZEN, circles)
            return self.cocytus[key]
        return Ruling(Verdict.HOLD if circles else Verdict.PASS, circles)

    @staticmethod
    def key(request: Request, witness: Witness) -> Key:
        """Ключ берётся по фактическому действию: переименование команды не помогает."""
        return request.actor, request.context, witness.effect


def lust_guard(chain: Sequence[Act]) -> str | None:
    """Проверка LUST для координатора: не возвращается ли чувство усиленным.

    ``chain`` идёт от нового акта к корню. Идентификаторы сообщений в петле всегда
    новые, поэтому смотреть нужно на причинный путь и на усиление за весь круг.
    """
    act = chain[0]
    sources = [link.source for link in chain]
    for receiver in sorted(act.participants - {act.source}):
        if receiver not in sources:
            continue
        lap = [link.gain for link in chain[: sources.index(receiver)]]
        known = [gain for gain in lap if gain is not None]
        gain = prod(known) if len(known) == len(lap) else None
        request = Request(
            act.source, str(act.root), Op.RELAY, receiver, tuple(reversed(sources)), gain
        )
        if RULES[Circle.LUST](request, Witness(Op.RELAY)):
            measured = "неизвестно" if gain is None else f"×{gain:.2f}"
            return f"LUST: чувство возвращается к {receiver}, усиление {measured}"
    return None
