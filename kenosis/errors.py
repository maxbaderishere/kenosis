"""Ошибки Нулевого пространства и протокола QUALIA в одном месте.

У каждой ошибки есть код для журнала, уровень (референс, §13.5) и список тех, кому
отказ можно показать. Текст исключения написан для человека, а в журнал идёт только
``entry``: имена и коды без содержания переживаний.

Модуль лежит ниже всех слоёв и ничего из проекта при исполнении не импортирует.
"""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kenosis.qualia.terms import GrantKey
    from kenosis.space import SceneObject


class Level(StrEnum):
    """Уровни журнала. Отказ не бывает штатным событием, поэтому INFO здесь нет."""

    WARN = "WARN"  # неполные сведения или ограничение
    ERROR = "ERROR"  # нарушена проверка
    CRITICAL = "CRITICAL"  # непосредственная угроза целостности среды


class NullSpaceError(Exception):
    """Общий предок: среда или протокол отказали.

    ``code`` и ``level`` идут в журнал, ``audience`` называет тех, кому отказ можно показать, а
    ``about`` — о чём шла речь. Текст исключения предназначен человеку и в журнал не попадает: в нём
    могут быть состояние предмета и подробности договора.
    """

    code = "NULL_SPACE_ERROR"
    level = Level.ERROR

    def __init__(self, message: str, *, audience: Iterable[str] = (), about: str = "") -> None:
        super().__init__(message)
        self.audience = frozenset(audience)
        self.about = about

    @property
    def entry(self) -> str:
        """Строка журнала: код, кому отказано и о чём шла речь."""
        parts = (self.code, ", ".join(sorted(self.audience)).upper(), self.about.upper())
        return " / ".join(part for part in parts if part)


# --- сцена ---


class SpaceError(NullSpaceError):
    """Операция нарушает правила среды."""

    code = "SPACE_ERROR"


class NoSemanticLink(SpaceError):
    """Входящему нечем связать сцену с собой: у него нет Ковчега.

    Отказ говорит только о входе. Доказательством, что внутри никого нет, он не
    служит, и удалять по нему ничего нельзя.
    """

    code = "NO_SEMANTIC_LINK"
    level = Level.WARN


class AlreadyPresent(SpaceError):
    """Субъект уже находится в этом экземпляре пространства."""

    code = "ALREADY_PRESENT"


class NotPresent(SpaceError):
    """Субъекта нет в этом экземпляре пространства."""

    code = "NOT_PRESENT"


class AdapterConflict(SpaceError):
    """История уже подключена через другой адаптер. Смена формы — это перенос, а не вход.

    Тот же человек с другим имплантом или тот же разум на другом носителе требуют проверки
    непрерывности (``kenosis.continuity``). Дверь сцены её не проводит.
    """

    code = "ADAPTER_CONFLICT"


class DuplicateObject(SpaceError):
    """Объект с таким именем уже есть в сцене."""

    code = "DUPLICATE_OBJECT"


class ObjectHidden(SpaceError):
    """Объекта нет в сцене или субъект не вправе его видеть. Что именно, не уточняется."""

    code = "OBJECT_HIDDEN"
    level = Level.WARN


class ForeignObject(SpaceError):
    """Развоплотить предмет может только тот, кто его создал.

    Менять чужой предмет можно: сцена общая.
    """

    code = "FOREIGN_OBJECT"
    level = Level.WARN


class NotAnObject(SpaceError):
    """Субъект и сама среда предметами не бывают, создать их нельзя."""

    code = "NOT_AN_OBJECT"
    level = Level.WARN


class ObjectLimit(SpaceError):
    """Один участник не удерживает в сцене столько предметов."""

    code = "OBJECT_LIMIT"
    level = Level.WARN


class StaleVersion(SpaceError):
    """Объект уже изменил кто-то другой. Повторять действие автоматически нельзя."""

    code = "STALE_VERSION"
    level = Level.WARN

    def __init__(self, current: SceneObject, *, audience: Iterable[str] = ()) -> None:
        super().__init__(
            f"{current.object_id}: сейчас версия {current.version}, {current.state}",
            audience=audience,
            about=f"{current.object_id} / version {current.version}",
        )
        self.current = current


class SpaceAlreadyOpen(SpaceError):
    """Пространство с таким именем уже открыто."""

    code = "SPACE_ALREADY_OPEN"


class SpaceClosed(SpaceError):
    """Этот экземпляр пространства уже закрыт, войти в него нельзя."""

    code = "SPACE_CLOSED"


class SpaceIsolated(SpaceError):
    """Сцена изолирована до проверки. Прочитать историю и выйти по-прежнему можно.

    Причиной бывает потеря телеметрии или две версии одного предмета. Снимает изоляцию ведущий,
    когда состояние сверено.
    """

    code = "SPACE_ISOLATED"
    level = Level.WARN


class OntologicalIncompatibility(NullSpaceError):
    """OIP: у этой информации нет представления в среде. Среда не должна её принять.

    Ontological Incompatibility Principle: если LΩ окажется в Нулевом пространстве непосредственно,
    среда разрушится из-за несовместимости форм, а не из-за объёма данных. Поэтому это единственный
    отказ уровня ``CRITICAL``: он предотвращает APOCALYPSIS.
    """

    code = "ONTOLOGICAL_INCOMPATIBILITY"
    level = Level.CRITICAL


# --- протокол ---


class TermsError(NullSpaceError, ValueError):
    """Такой договор заключить нельзя."""

    code = "INVALID_TERMS"


class NothingToShare(NullSpaceError, LookupError):
    """Источник сейчас не испытывает того, что предлагает разделить.

    Угасшее ощущение нельзя воспроизвести для других: повтор образца не заменяет общего настоящего.
    """

    code = "NOTHING_TO_SHARE"
    level = Level.WARN


class Denial(StrEnum):
    """Причины отказа координатора. Имя идёт в журнал, значение читает человек.

    Одни причины означают, что договор просто не действует или ещё не готов, остальные — что
    нарушена проверка. От этого зависит уровень записи в журнале, см. ``QualiaDenied``.
    """

    UNKNOWN_GRANT = "договора нет"
    RUNTIME = "сборка не поддерживает такую глубину"
    WRONG_SPACE = "договор привязан к другому экземпляру среды"
    ISOLATED = "сцена изолирована до проверки"
    SESSION_CLOSED = "сеанс завершается или закрыт"
    NOT_A_SUBJECT = "участник не подключён как субъект"
    STALE_REVISION = "редакция уже использована"
    CONSENT_MISMATCH = "согласие дано на другой договор"
    NOT_OPEN = "договор не открыт"
    ENDED = "договор закрыт"
    CLOCK_LOST = "шкала времени договора утрачена"
    EXPIRED = "вне срока договора"
    UNDECLARED_WITNESS = "в сцене есть не указанный в договоре наблюдатель"
    OUT_OF_SCOPE = "качество не разрешено"
    LIMIT = "лимит актов исчерпан"
    NOT_READY = "нет готовности всех участников"
    INCIDENT = "уровень заблокирован инцидентом"
    GUARD = "остановлено проверкой"
    ACT_CONFLICT = "под этим ключом уже есть другой акт"
    REPLAY = "повторное предъявление запрещено"


# Договор просто не действует или ещё не готов. Остальные причины: проверка нарушена.
_LIMITS = frozenset({
    Denial.RUNTIME, Denial.NOT_OPEN, Denial.ENDED, Denial.CLOCK_LOST, Denial.EXPIRED,
    Denial.LIMIT, Denial.NOT_READY, Denial.ISOLATED, Denial.SESSION_CLOSED,
})  # fmt: skip


class QualiaDenied(NullSpaceError):
    """Операция отклонена. Причина машиночитаема.

    Отказ состояния договора не меняет и записью ``Journal`` не становится. О нём сообщает сигнал
    ``Coordinator.on_refusal``. Подробность из ``detail`` видна в тексте исключения, в ленту идут
    только договор, редакция и код причины.
    """

    def __init__(
        self,
        reason: Denial,
        detail: str = "",
        *,
        grant: GrantKey | None = None,
        audience: Iterable[str] = (),
    ) -> None:
        super().__init__(f"{reason.value}: {detail}" if detail else reason.value, audience=audience)
        self.reason = reason
        self.grant = grant
        self.code = reason.name
        self.level = Level.WARN if reason in _LIMITS else Level.ERROR

    @property
    def entry(self) -> str:
        """Строка журнала: договор, редакция и код причины, без подробностей."""
        if self.grant is None:
            return f"QUALIA denied / {self.code}"
        return f"{self.grant.grant_id} / REVISION {self.grant.revision} denied / {self.code}"
