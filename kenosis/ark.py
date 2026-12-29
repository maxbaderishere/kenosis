"""ARK: основание конкретного «Я» (§2.2, досье, раздел 06).

Ковчег есть у каждого, у кого есть «Я»: и у искусственного разума, и у
биологического. Он связывает происходящее с тем, с кем оно происходит. Без этой
семантической связи в Нулевое пространство не войти.

Связь открывает сам Ковчег, отдельную для каждого экземпляра среды. Среда получает
только её, а не Ковчег. Разрушение среды обрывает связь и не затрагивает Ковчега:
в новое поколение той же сцены он входит заново.

В самом Ковчеге нечего раскрывать. ``resolve_identity`` возвращает аксиому, а не результат
вычисления: любое рассуждение субъекта о себе начинается с допущения, что к его
концу он останется собой. Операций чтения, сравнения и копирования нет.
"""

from __future__ import annotations

from collections.abc import Hashable
from typing import TYPE_CHECKING, NoReturn

from kenosis.errors import AlreadyPresent

if TYPE_CHECKING:
    from kenosis.space import SpaceRef


class SemanticAccessDenied(PermissionError):
    """OBSERVER REPRESENTATION INSUFFICIENT."""


def _denied() -> NoReturn:
    raise SemanticAccessDenied("semantic access denied: observer representation insufficient")


class SemanticLink:
    """Связь одного «Я» с одним экземпляром среды. Чьё это «Я», по ней не узнать.

    Оборванная связь не восстанавливается. О судьбе субъекта обрыв ничего не говорит.
    """

    __slots__ = ("_alive", "_deeds")

    def __init__(self, deeds: set[Hashable]) -> None:
        self._alive = True
        self._deeds = deeds  # общие для всех связей одного Ковчега

    @property
    def alive(self) -> bool:
        return self._alive

    def sever(self) -> None:
        self._alive = False

    def own(self, deed: Hashable) -> None:
        """Связать сделанное с тем, кто это сделал."""
        self._deeds.add(deed)

    def was_me(self, deed: Hashable) -> bool:
        """Узнать своё. Обрыв связи прожитого не отнимает."""
        return deed in self._deeds


class Ark:
    __slots__ = ("_deeds", "_links")

    def __init__(self) -> None:
        self._links: dict[SpaceRef, SemanticLink] = {}
        self._deeds: set[Hashable] = set()

    def link(self, ref: SpaceRef) -> SemanticLink:
        """Связать своё «Я» с экземпляром среды. Дважды в одной сцене оно не бывает."""
        if self.is_linked(ref):
            raise AlreadyPresent(f"это «Я» уже находится в {ref}")
        self._links[ref] = SemanticLink(self._deeds)
        return self._links[ref]

    def is_linked(self, ref: SpaceRef) -> bool:
        """Держится ли связь с этим экземпляром. Это факт участия, а не содержание Ковчега."""
        link = self._links.get(ref)
        return link is not None and link.alive

    def own(self, deed: Hashable) -> None:
        """Связать сделанное со своим «Я»."""
        self._deeds.add(deed)

    def was_me(self, deed: Hashable) -> bool:
        """Со мной ли это было. Ответ есть и на Q-5, где имена авторов уже ненадёжны.

        Он годится только самому субъекту. Для остальных это не доказательство, а у
        копии с той же памятью свой Ковчег, и чужого он не узнаёт.
        """
        return deed in self._deeds

    def resolve_identity(self) -> bool:
        """Постулат, а не свидетельство. Доказательством непрерывности не служит."""
        return True

    def explain(self) -> NoReturn:
        _denied()

    def __eq__(self, other: object) -> NoReturn:
        _denied()

    __hash__ = None  # type: ignore[assignment]

    def __reduce__(self) -> NoReturn:
        _denied()

    def __copy__(self) -> NoReturn:
        _denied()
