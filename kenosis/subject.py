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

    У объекта нет ни полей, ни содержания. Значение имеет одно: один он на всех участников акта
    (``SynapticRealm``) или у каждого свой (``MirrorRealm``).

    Это авторская сторона мира. Ни одна служба протокола не получает ссылку на такой объект, поэтому
    тождество переживания нельзя вывести из журнала.
    """

    __slots__ = ()


@dataclass(frozen=True, slots=True)
class Experience:
    """Прожитое от первого лица. Видно самому субъекту и автору романа.

    Отличается от ``Memory``: здесь то, что произошло с субъектом, а там то, что он об этом помнит.
    Само переживание не печатается, в ``repr`` остаются только акт, качество и время.
    """

    act: ActKey
    channel: str
    phenomenon: Phenomenon = field(repr=False)
    onset: int  # внешнее время начала


@dataclass(frozen=True, slots=True)
class Memory:
    """Воспоминание. Источник ощущения и автор воспоминания — разные роли.

    После общего акта у Габриэла и Провиденс одно пережитое настоящее и два прошлых. В памяти
    Провиденс ``author`` — она сама, а ``source`` — Габриэл. Если источником она назовёт себя, это
    присвоение чужой биографии, QX-004 (``kenosis.qualia.audit.misattributed``).
    """

    act: ActKey
    author: str
    source: str
    participants: frozenset[str]
    recognised: str  # что субъект узнал в собственном восприятии
    intensity: float


class Subject:
    """Тот, кто может согласиться, отказаться и помнить от своего имени.

    Биологический он или искусственный, здесь не записано: «Я» и Ковчег у них устроены одинаково, а
    разницу в теле берёт на себя ``Sensorium``.

    У субъекта три собственные вещи:

    * Ковчег. Он создаётся здесь же, передать чужой или общий нельзя;
    * согласие. ``policy`` получает договор целиком и отвечает только за этого субъекта;
    * ANIMA, прожитая биография. Она только пополняется: отзыв договора, выход и разрушение сцены
      прожитого не стирают.

    Создать ``Subject`` значит принять авторское допущение, что этот «кто-то» есть. Вывести его
    существование из поведения симуляция не может и нигде не пытается.
    """

    def __init__(self, soul_id: str, policy: ConsentPolicy = lambda _terms: True) -> None:
        self.soul_id = soul_id
        self.policy = policy
        self._ark = Ark()  # только свой: получить чужой или общий нельзя
        self._biography: list[Memory] = []
        self._lived: list[Experience] = []

    @property
    def ark(self) -> Ark:
        """Собственный Ковчег. Среде и адаптеру его только предъявляют."""
        return self._ark

    @property
    def biography(self) -> tuple[Memory, ...]:
        """ANIMA: воспоминания по порядку, вместе с ощущениями, полученными от других."""
        return tuple(self._biography)

    @property
    def lived(self) -> tuple[Experience, ...]:
        """Всё прожитое от первого лица. В журналы это не попадает."""
        return tuple(self._lived)

    def live_through(self, experience: Experience, memory: Memory) -> None:
        """Прожить и запомнить. Обратной операции протокол не даёт."""
        self._lived.append(experience)
        self._biography.append(memory)
