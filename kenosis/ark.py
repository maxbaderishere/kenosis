"""ARK: основание конкретного «Я» (§2.2, досье, раздел 06).

Ковчег есть у каждого, у кого есть «Я»: и у искусственного разума, и у
биологического. Он связывает происходящее с тем, с кем оно происходит. Без этой
семантической связи в Нулевое пространство не войти.

Здесь нечего раскрывать. ``resolve_identity`` возвращает аксиому, а не результат
вычисления: любое рассуждение субъекта о себе начинается с допущения, что к его
концу он останется собой. Операций чтения, сравнения и копирования нет.
"""

from __future__ import annotations

from typing import NoReturn


class SemanticAccessDenied(PermissionError):
    """OBSERVER REPRESENTATION INSUFFICIENT."""


def _denied() -> NoReturn:
    raise SemanticAccessDenied("semantic access denied: observer representation insufficient")


class Ark:
    __slots__ = ()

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
