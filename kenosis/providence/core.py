"""Провиденс: то, что поднялось до внимания, становится её решением и прошлым."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike

from kenosis.ark import Ark
from kenosis.personality import Core, Personality
from kenosis.providence.inferno import Inferno, Op, Request, Reserve, Ruling, Verdict, Witness
from kenosis.providence.seal import SealEntry, SealInventory
from kenosis.providence.services import SERVICES, Service, ServiceReply
from kenosis.providence.tehom import Rise, Situation
from kenosis.subject import Subject


PERSONA = (
    "Ты Провиденс. Говори от первого лица в женском роде. Ты выросла из служб города. "
    "Удерживай настоящее. Что ещё можно изменить и перед кем ты уже взяла обязательства? "
    "Отличай собственные решения от записей внешней описи SEAL."
)
MEDICAL, PROMISE = "medical", "promise"
PRIORITIES = {MEDICAL: 10, PROMISE: 6}  # исходные приоритеты, дальше их меняет пережитое

_SERVICES_BY_NAME = {service.name: service for service in SERVICES}


@dataclass(frozen=True, slots=True)
class Decision:
    """Решение, которое Провиденс помнит как своё.

    ``because`` — её собственное объяснение, что оказалось важнее. Того, что TEHOM уладил сам, среди
    решений нет.
    """

    context_id: str
    medical_served: int
    promises_kept: int
    promises_broken: int
    because: str


@dataclass(frozen=True, slots=True)
class Occasion:
    """Обстановка до того, как начались заявки: на что похож этот вечер."""

    crowd: float  # заполненность, 0…1
    hour: int
    free_cars: int

    @property
    def features(self) -> tuple[float, float, float]:
        """Обстановка в сопоставимых единицах, чтобы сравнивать вечера между собой."""
        return self.crowd * 3, self.hour / 6, float(self.free_cars)


class EpisodicMemory:
    """Память о цене прежних решений. Вспоминается то, что похоже на нынешнее.

    Хранится не само решение, а нехватка машин, с которой оно столкнулось. Из неё складывается
    осторожность: в похожий вечер Провиденс заранее придерживает резерв.
    """

    def __init__(self) -> None:
        self._episodes: list[tuple[float, ...]] = []
        self._shortage: list[int] = []

    def store(self, occasion: Occasion, shortage: int) -> None:
        """Запомнить обстановку и сколько машин тогда не хватило."""
        self._episodes.append(occasion.features)
        self._shortage.append(shortage)

    def expected_shortage(self, occasion: Occasion) -> float:
        """Среднее по похожим случаям. Без опыта ожидание равно нулю."""
        if not self._episodes:
            return 0.0
        distance = np.linalg.norm(np.array(self._episodes) - np.array(occasion.features), axis=1)
        similarity = np.exp(-(distance**2))
        # Полединицы в знаменателе — недоверие к единственному и не очень похожему случаю.
        return float(similarity @ np.array(self._shortage) / (0.5 + similarity.sum()))


class Providence:
    """Сквозное «Я» над службами. Владеет решениями, но не знает о работе TEHOM.

    Провиденс — распределённый сверхинтеллект MANNA. Службы города работают без неё, а до внимания
    доходит только то, что они не смогли разрешить. Поднявшийся конфликт (``attend``) она решает по
    своим приоритетам и помнит это решение как собственное (``recall``).

    * ``subject`` — тот, кто решает и входит в Нулевое пространство. Ковчег у него один, отдельного
      для Провиденс нет;
    * ``personality`` — её личность. Приоритеты ``medical`` и ``promise`` делят машины между здоровьем
      и обещаниями, решение их не меняет;
    * ``seal`` — опись её воспоминаний, составленная инженерами снаружи;
    * INFERNO проверяет её решения до исполнения и останавливает вопрос о себе, когда тот замыкается
      (``trace_author``).
    """

    def __init__(
        self,
        subject: Subject,
        inferno: Inferno,
        *,
        seal: SealInventory | None = None,
        personality: Personality | None = None,
        reserve_limits: tuple[int, int] = (0, 2),
    ) -> None:
        self.subject = subject
        self.seal = seal or SealInventory.load()
        self.personality = personality or Personality(Core("PROVIDENCE", PERSONA), PRIORITIES)
        if not {MEDICAL, PROMISE} <= self.personality.priorities.keys():
            raise ValueError(f"Провиденс нужны приоритеты {MEDICAL} и {PROMISE}")
        self._inferno = inferno
        self._reserve_limits = reserve_limits
        self._decisions: dict[str, Decision] = {}
        self._episodes = EpisodicMemory()

    @property
    def ark(self) -> Ark:
        """Ковчег у неё один: тот же, с которым она входит в Нулевое пространство."""
        return self.subject.ark

    def request_service(self, name: str, data: ArrayLike) -> ServiceReply:
        """Напрямую спросить городскую службу по имени."""
        return _SERVICES_BY_NAME[name].respond(data)

    # --- решения ---

    def attend(self, rise: Rise, occasion: Occasion) -> Decision:
        """Разрешить конфликт, который службы не смогли уладить сами.

        Свободные машины делятся пропорционально приоритетам. Половина машины достаётся здоровью.
        Доля, на которую не хватило заявок, переходит другой стороне.
        """
        s = rise.situation
        health, word = (self.personality.priorities[name] for name in (MEDICAL, PROMISE))
        total = health + word
        medical = min(s.medical, (2 * s.free_cars * health + total) // (2 * total))
        kept = min(s.promised, s.free_cars - medical)
        medical = min(s.medical, s.free_cars - kept)
        if health == word:
            because = "здоровье и обещание одинаково важны"
        else:
            because = "здоровье важнее обещания" if health > word else "обещание важнее срочности"
        decision = Decision(
            context_id=s.context_id,
            medical_served=medical,
            promises_kept=kept,
            promises_broken=s.promised - kept,
            because=because,
        )
        self._decisions[s.context_id] = decision
        self._episodes.store(occasion, s.medical + s.promised - s.free_cars)
        return decision

    def recall(self, context_id: str) -> Decision | None:
        """Вспомнить своё решение. Улаженное без неё она вспомнить не может."""
        return self._decisions.get(context_id)

    def set_aside(self, occasion: Occasion) -> tuple[int, Ruling]:
        """Решить до первых заявок, сколько машин придержать, и пройти проверку GREED."""
        wanted = min(round(self._episodes.expected_shortage(occasion)), occasion.free_cars)
        floor, ceiling = self._reserve_limits
        ruling = self._inferno.judge(
            Request("PROVIDENCE", "reserve", Op.ALLOCATE, reserve_delta=wanted),
            Witness(Op.ALLOCATE, reserve=Reserve(0, floor, ceiling)),
        )
        return (wanted if ruling.verdict is Verdict.PASS else 0), ruling

    # --- вопрос о себе ---

    def trace_author(self, question: str, depends_on: Mapping[str, str]) -> list[Ruling]:
        """Искать владельца воспоминания, пока вопрос не вернётся к самому себе.

        Без проверки предков этот поиск не закончился бы. Так и начался WHITEOUT.
        """
        asked: frozenset[tuple[str, str, Op]] = frozenset()
        rulings: list[Ruling] = []
        witness = Witness(Op.ATTRIBUTE, candidates=1, identified=0)
        while True:
            request = Request("PROVIDENCE", question, Op.ATTRIBUTE)
            rulings.append(self._inferno.judge(request, witness, asked))
            if rulings[-1].verdict is Verdict.REFER or question not in depends_on:
                return rulings
            asked |= {self._inferno.key(request, witness)}
            question = depends_on[question]

    def recognise_by(self, feeling_from: str) -> tuple[SealEntry, ...]:
        """Узнать себя по тому, кому она хотела это рассказать."""
        return self.seal.kept_for(feeling_from)


def promise_cars(situation_free: int, reserve: int, passengers: int) -> int:
    """HERMES обещает машины только сверх отложенного резерва."""
    return max(0, min(passengers, situation_free - reserve))


__all__ = [
    "SERVICES",
    "Decision",
    "EpisodicMemory",
    "Occasion",
    "Providence",
    "Service",
    "ServiceReply",
    "Situation",
    "promise_cars",
]
