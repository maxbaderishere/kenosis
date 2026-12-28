"""Субъект и его ANIMA: личная история переживаний (§2.1, §5.2)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from kenosis.ark import Ark

if TYPE_CHECKING:
    from kenosis.qualia.terms import ActKey, Terms

ConsentPolicy = Callable[["Terms"], bool]


class Phenomenon:
    """Само переживание. Сравнивается только по тождеству.

    Это авторская сторона мира. Ни одна служба протокола не получает ссылку на
    такой объект, поэтому тождество переживания нельзя вывести из журнала.
    """

    __slots__ = ()


@dataclass(frozen=True, slots=True)
class Experience:
    """Прожитое от первого лица. Видно самому субъекту и автору романа."""

    act: ActKey
    channel: str
    phenomenon: Phenomenon = field(repr=False)
    onset: int  # внешнее время начала


@dataclass(frozen=True, slots=True)
class Memory:
    """Воспоминание. Источник ощущения и автор воспоминания — разные роли."""

    act: ActKey
    author: str
    source: str
    participants: frozenset[str]
    recognised: str  # что субъект узнал в собственном восприятии
    intensity: float


class Subject:
    """Тот, кто может согласиться, отказаться и помнить от своего имени.

    Биологический он или искусственный, здесь не записано: «Я» и Ковчег у них
    устроены одинаково, а разницу в теле берёт на себя ``Sensorium``.
    """

    def __init__(self, soul_id: str, policy: ConsentPolicy = lambda _terms: True) -> None:
        self.soul_id = soul_id
        self.policy = policy
        self._ark = Ark()  # только свой: получить чужой или общий нельзя
        self._biography: list[Memory] = []
        self._lived: list[Experience] = []

    @property
    def ark(self) -> Ark:
        return self._ark

    @property
    def biography(self) -> tuple[Memory, ...]:
        return tuple(self._biography)

    @property
    def lived(self) -> tuple[Experience, ...]:
        return tuple(self._lived)

    def live_through(self, experience: Experience, memory: Memory) -> None:
        """Прожить и запомнить. Обратной операции протокол не даёт."""
        self._lived.append(experience)
        self._biography.append(memory)
