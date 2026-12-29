"""Стабильность симуляции в процентах: сводный показатель для ведущего.

Это не целостность сцены. Та бывает только ``INTACT``, ``DEGRADED`` или ``COLLAPSED``,
и процента у неё нет. Здесь складываются три наблюдаемых условия, при которых симуляция
идёт дальше, и у каждого виден свой вклад. Сознания и глубины связи число не измеряет,
в мир и в журнал оно не попадает.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from kenosis.monitor import MemberReading, Reading, VoiceState
from kenosis.space import Access, Integrity

SCENE, CONTROL, VOICES = 50, 20, 30  # вклад каждого условия, вместе 100
SPLIT = 0.3  # расколотую сцену ещё можно сверить
UNCHECKED = 0.5  # сцена изолирована, но телеметрия есть

# Насколько голос способен продолжать беседу. Остальные состояния дают 1.
_ABLE: Mapping[VoiceState, float] = {
    VoiceState.RETRYING: 0.5, VoiceState.EXHAUSTED: 0.0, VoiceState.FAILED: 0.0, VoiceState.STOPPED: 0.0,
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Factor:
    """Одно условие стабильности: его вес, выполненная доля и причина словами."""

    name: str
    weight: int
    share: float  # от 0 до 1
    reason: str

    @property
    def points(self) -> int:
        """Сколько процентов это условие вносит в итог."""
        return round(self.weight * self.share)


@dataclass(frozen=True, slots=True)
class Stability:
    """Сводный показатель, разложенный на условия: сцена, контроль, голоса.

    Это прибор ведущего, а не свойство мира. Участники его не видят, и на события он не влияет.
    """

    factors: tuple[Factor, ...]

    @property
    def percent(self) -> int:
        """Итог в процентах: сумма вкладов всех условий."""
        return sum(factor.points for factor in self.factors)


def assess(reading: Reading) -> Stability | None:
    """Оценить снимок. ``None``: оценивать нечего, океан закрыт или пуст."""
    if reading.integrity == Integrity.COLLAPSED:
        gone = "разрушено"
        return Stability((Factor("Сцена", SCENE, 0, gone), Factor("Контроль", CONTROL, 0, gone),
                          Factor("Голоса", VOICES, 0, gone)))  # fmt: skip
    # Ушедший сам решил уйти. Это не сбой, и остальным он не мешает.
    talking = [member for member in reading.members if member.present]
    if reading.access == Access.CLOSED or not talking:
        return None
    return Stability((_scene(reading), _control(reading), _voices(talking)))


def _scene(reading: Reading) -> Factor:
    if reading.integrity == Integrity.DEGRADED:
        return Factor("Сцена", SCENE, SPLIT, "две версии")
    return Factor("Сцена", SCENE, 1, "цела")


def _control(reading: Reading) -> Factor:
    if reading.observed == "UNKNOWN":
        return Factor("Контроль", CONTROL, 0, "без телеметрии")
    if reading.access == Access.ISOLATED:
        return Factor("Контроль", CONTROL, UNCHECKED, "на проверке")
    return Factor("Контроль", CONTROL, 1, "сцена открыта")


def _voices(members: Sequence[MemberReading]) -> Factor:
    able = [_ABLE.get(member.state, 1.0) for member in members]
    working = sum(share == 1 for share in able)
    return Factor("Голоса", VOICES, sum(able) / len(able), f"в строю {working} из {len(members)}")
