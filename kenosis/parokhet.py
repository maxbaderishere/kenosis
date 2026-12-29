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
    """Модель уровней информации (референс, §7).

    * ``DATA``, L0 — обычные данные;
    * ``MEANING``, L1 — смысловые структуры;
    * ``MEMORY``, L2 — субъективная память;
    * ``IDENTITY``, L3 — сознание и идентичность;
    * ``REALITY_MODEL``, L4 — модели устройства реальности;
    * ``ARK``, LΩ — фундаментальная информация Ковчега.

    Первые пять Нулевое пространство вмещает. Последний отделён Завесой, и это различие рода, а не
    объёма: сколько бы ни было вычислительной мощности, представления для LΩ в среде нет.
    """

    DATA = "L0"
    MEANING = "L1"
    MEMORY = "L2"
    IDENTITY = "L3"
    REALITY_MODEL = "L4"
    ARK = "LΩ"


class VeilEvent(StrEnum):
    """Что произошло с Завесой. Реплики и согласие этих событий не порождают.

    Их задаёт ведущий или завершённый акт вскрытия Ковчега, на который решились двое.

    ``FORCE_ATTEMPT`` сцену не повреждает и завершает только затронутый сеанс. ``ALETHEIA``,
    Раскрытие, означает, что LΩ оказалась в среде, несовместимой с ней. ``APOCALYPSIS`` наступает в
    тот же шаг: экземпляр сцены потерян для всех сеансов сразу.
    """

    FORCE_ATTEMPT = "FORCE_ATTEMPT"  # Завеса выдержала принудительное воздействие
    ALETHEIA = "ALETHEIA"  # LΩ попала в среду непосредственно
    APOCALYPSIS = "APOCALYPSIS"  # следствие раскрытия в тот же шаг: среды больше нет


def require_representable(layer: Layer) -> None:
    """Остановить ALETHEIA до того, как она станет APOCALYPSIS.

    Проверка стоит у входа в сцену: всё, что вносят или создают, сначала проходит здесь. Для LΩ она
    завершается ``OntologicalIncompatibility`` (OIP).
    """
    if layer is Layer.ARK:
        raise OntologicalIncompatibility(f"{layer}: в Нулевом пространстве не представима")


class Unknowing(StrEnum):
    """Категории незнания. Последняя предельная: неизвестно даже, какая из них верна.

    * ``UNKNOWN`` — данных пока нет, но они возможны;
    * ``CLOSED`` — ответ есть, доступа к нему нет;
    * ``UNCOMPUTABLE`` — ответ нельзя вычислить;
    * ``UNREPRESENTABLE`` — для ответа нет представления, как для содержания Ковчега;
    * ``IGNORAMUS`` — нельзя установить и того, какая из категорий подходит.
    """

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
