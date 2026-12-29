"""PAROKHET, Завеса: что может быть представлено, а что нет (референс, §7).

Нулевое пространство совместимо с уровнями L0–L4. Для информации Ковчега (LΩ) в
нём нет адекватного представления, и это не вопрос вычислительной мощности.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum

from kenosis.ark import SemanticAccessDenied
from kenosis.errors import ObjectHidden, OntologicalIncompatibility


class Layer(StrEnum):
    """Модель уровней информации."""

    DATA = "L0"
    MEANING = "L1"
    MEMORY = "L2"
    IDENTITY = "L3"
    REALITY_MODEL = "L4"
    ARK = "LΩ"


class VeilEvent(StrEnum):
    """Что произошло с Завесой. События задаёт ведущий; реплики и согласие их не порождают."""

    FORCE_ATTEMPT = "FORCE_ATTEMPT"  # Завеса выдержала принудительное воздействие
    ALETHEIA = "ALETHEIA"  # LΩ попала в среду непосредственно
    APOCALYPSIS = "APOCALYPSIS"  # следствие раскрытия в тот же шаг: среды больше нет


def require_representable(layer: Layer) -> None:
    """Остановить ALETHEIA до того, как она станет APOCALYPSIS."""
    if layer is Layer.ARK:
        raise OntologicalIncompatibility(f"{layer}: в Нулевом пространстве не представима")


class Unknowing(StrEnum):
    """Категории незнания. Последняя предельная: неизвестно даже, какая из них верна."""

    UNKNOWN = "неизвестное"
    CLOSED = "закрытое"
    UNCOMPUTABLE = "невычислимое"
    UNREPRESENTABLE = "непредставимое"
    IGNORAMUS = "IGNORAMUS"


def apophasis(ask: Callable[[], object]) -> Unknowing | None:
    """Отличить предел представления от нехватки данных. ``None``: ответ получен.

    Невычислимость и IGNORAMUS по одному ответу не распознаются, поэтому функция
    их не возвращает.
    """
    try:
        answer = ask()
    except (SemanticAccessDenied, OntologicalIncompatibility):
        return Unknowing.UNREPRESENTABLE
    except (PermissionError, ObjectHidden):
        return Unknowing.CLOSED
    return Unknowing.UNKNOWN if answer is None else None
