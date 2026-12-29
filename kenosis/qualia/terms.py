"""Договор QUALIA: кто, какой опыт, каким способом и как долго (§4, §6.1)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from enum import IntEnum, StrEnum
from typing import Any

from kenosis.errors import TermsError
from kenosis.space import SpaceRef

PROFILE = "SYNAPSIS-DRAFT-1"
CLOCK = "coordinator_monotonic_ms"


class QLevel(IntEnum):
    """Глубина обмена: что именно становится доступно (референс, §4.1).

    * Q-0 ``SEMANTIC`` — смысл. «Вода холодная», но не сам холод;
    * Q-1 ``SENSORY`` — выбранное качество, например холод в пальцах, без боли и страха;
    * Q-2 ``AFFECTIVE`` — динамика и направленность чувства. Причина может остаться неизвестной;
    * Q-3 ``MNEMONIC`` — выбранный эпизод от первого лица. Владелец прошлого не меняется;
    * Q-4 ``EMPATHIC`` — совместное внимание, незавершённая мысль или намерение;
    * Q-5 ``UNITY`` — прежнее разделение авторства перестало быть надёжным.

    Уровни не складываются: договор на Q-4 не открывает эпизодов детства. Q-0 договора не требует, а
    Q-5 — диагноз, заказать его нельзя.
    """

    SEMANTIC = 0
    SENSORY = 1
    AFFECTIVE = 2
    MNEMONIC = 3
    EMPATHIC = 4
    UNITY = 5

    def __str__(self) -> str:
        return f"Q-{self.value}"


class Mode(StrEnum):
    """Способ участия. Замена одного другим требует нового договора.

    ``RECONSTRUCTION``: получатель строит у себя аналог чужого ощущения. Актов два, второй причинно
    зависит от первого. ``SYNAPSIS``: одно переживание дано сразу всем участникам, акт один, а
    граница между личностями сохраняется.

    Способ не зависит от глубины: разделить холод через SYNAPSIS можно уже на Q-1.
    """

    RECONSTRUCTION = "RECONSTRUCTION"
    SYNAPSIS = "SYNAPSIS"


# Глубина не открывает каналы меньшей глубины, поэтому наборы не вложены.
CHANNELS: Mapping[QLevel, frozenset[str]] = {
    QLevel.SENSORY: frozenset({"thermal", "tactile", "pain", "visual", "auditory", "smell"}),
    QLevel.AFFECTIVE: frozenset({"affect"}),
    QLevel.MNEMONIC: frozenset({"memory"}),
    QLevel.EMPATHIC: frozenset({"attention"}),
}


def level_of(channel: str) -> QLevel:
    """Глубина, на которой открывается качество."""
    family = channel.split(".")[0]
    for level, families in CHANNELS.items():
        if family in families:
            return level
    raise TermsError(f"ни один уровень не открывает {channel}")


@dataclass(frozen=True, slots=True)
class ActKey:
    """Полный ключ операции. Одного ``act_id`` мало: он уникален лишь внутри сеанса."""

    session_id: str
    generation: int
    act_id: str

    def __str__(self) -> str:
        return f"{self.session_id}#{self.generation}/{self.act_id}"


@dataclass(frozen=True, slots=True)
class GrantKey:
    """Ключ одной редакции договора.

    Редакция входит в ключ, поэтому согласие, готовность и отзыв всегда относятся к одному точному
    тексту, а не к договору вообще.
    """

    session_id: str
    grant_id: str
    revision: int

    def __str__(self) -> str:
        return f"{self.grant_id}, редакция {self.revision}"


@dataclass(frozen=True, slots=True)
class Terms:
    """Неизменяемый договор. Любая правка создаёт новую редакцию.

    Договор отвечает на вопросы: где (``space``), кто делится (``source``), кто участвует
    (``members``), кто при этом присутствует (``scene_members``), чем делятся (``scope``), насколько
    глубоко (``level``), каким способом (``mode``), как долго (``valid_from``, ``valid_until``) и
    сколько раз (``max_acts``).

    Источник всегда один. Чтобы делиться в обе стороны, нужны два договора. Свидетели названы
    отдельно: если в сцену войдёт кто-то ещё, новых актов не будет до новой редакции.

    Срок отсчитывает координатор по шкале ``clock_epoch``. Если шкала утрачена, договор не
    действует, даже когда числа снова подходят.

    Договор проверяет себя при создании. Недействительного экземпляра не бывает, вместо него
    возникает ``TermsError``.
    """

    space: SpaceRef
    session_id: str
    grant_id: str
    revision: int
    mode: Mode
    level: QLevel
    source: str
    members: frozenset[str]
    scene_members: frozenset[str]
    scope: frozenset[str]
    clock_epoch: str
    valid_from: int
    valid_until: int
    max_acts: int = 1
    projection: tuple[tuple[str, str], ...] = ()  # Q-X: качество источника → модальность получателя

    def __post_init__(self) -> None:
        if self.level is QLevel.UNITY:
            raise TermsError("Q-5 — диагноз утраты разделимости, заказать его нельзя")
        if self.level is QLevel.SEMANTIC:
            raise TermsError("Q-0 доступен через LCP и договора QUALIA не требует")
        if len(self.members) < 2 or self.source not in self.members:
            raise TermsError("нужны хотя бы два участника, и источник должен быть одним из них")
        if not self.members <= self.scene_members:
            raise TermsError("участник договора должен находиться в сцене")
        if not self.scope:
            raise TermsError("не указано ни одного качества")
        foreign = [c for c in self.scope if c.split(".")[0] not in CHANNELS[self.level]]
        if foreign:
            raise TermsError(f"{self.level} не открывает {', '.join(sorted(foreign))}")
        if self.valid_from >= self.valid_until:
            raise TermsError("срок договора пуст")
        if self.max_acts < 1 or self.revision < 1:
            raise TermsError("лимит актов и редакция начинаются с единицы")
        for origin, shown in self.projection:
            if origin not in self.scope:
                raise TermsError(f"Q-X меняет модальность только разрешённого качества, а не {origin}")
            if level_of(shown) is not self.level:
                raise TermsError(f"Q-X не меняет глубину: {shown} не относится к {self.level}")

    @property
    def key(self) -> GrantKey:
        """Ключ этой редакции."""
        return GrantKey(self.session_id, self.grant_id, self.revision)

    @property
    def receivers(self) -> frozenset[str]:
        """Все участники, кроме источника."""
        return self.members - {self.source}

    def shown_as(self, channel: str) -> str:
        """В какой модальности качество предъявляют получателю."""
        return dict(self.projection).get(channel, channel)

    @property
    def digest(self) -> str:
        """Отпечаток всего договора. Согласие привязано к нему, а не к номеру редакции."""
        plain = {
            name: sorted(value) if isinstance(value, frozenset) else value
            for name, value in asdict(self).items()
        }
        return hashlib.sha256(json.dumps(plain, sort_keys=True).encode()).hexdigest()

    @classmethod
    def from_json(cls, raw: Mapping[str, Any], clock_epoch: str) -> Terms:
        """Прочитать запрос в формате §6.1.

        Записи ``consents`` здесь не считаются согласием: в них нет отпечатка
        договора. Согласие даёт локальный адаптер каждого участника.
        """
        if raw.get("profile") != PROFILE:
            raise TermsError(f"неизвестный профиль: {raw.get('profile')}")
        if raw.get("clock") != CLOCK:
            raise TermsError(f"срок по часам «{raw.get('clock')}» нужно пересогласовать")
        if raw.get("record_payload") or raw.get("replay"):
            raise TermsError("запись содержимого и повтор этим профилем не поддержаны")
        try:
            return cls(
                space=SpaceRef(raw["space_id"], raw["generation"]),
                session_id=raw["session_id"],
                grant_id=raw["grant_id"],
                revision=raw["revision"],
                mode=Mode(raw["mode"]),
                level=QLevel(int(raw["level"].removeprefix("Q-"))),
                source=raw["source"],
                members=frozenset(raw["members"]),
                scene_members=frozenset(raw["scene_members"]),
                scope=frozenset(raw["scope"]),
                clock_epoch=clock_epoch,
                valid_from=raw["valid_from"],
                valid_until=raw["valid_until"],
                max_acts=raw["max_acts"],
            )
        except KeyError as err:
            raise TermsError(f"в запросе нет поля {err}") from err


@dataclass(frozen=True, slots=True)
class Consent:
    """Согласие одного субъекта на один точный договор.

    ``digest`` — отпечаток всего текста. Стоит изменить состав, срок или качество, и прежнее
    согласие уже не подходит. Молчание и предсказанное желание согласия не дают.
    """

    by: str
    digest: str


@dataclass(frozen=True, slots=True)
class Act:
    """Зарегистрированная попытка организовать акт переживания.

    Запись появляется при допуске и говорит, что акту разрешено начаться. Начался ли он, сообщают
    только квитанции. ``root`` и ``parent`` связывают ответные чувства в цепочку, по ней LUST узнаёт
    петлю.

    ``gain`` — во сколько раз чувство усилилось относительно родительского акта. ``None`` означает,
    что калибровки несовместимы и усиление неизвестно.
    """

    key: ActKey
    space: SpaceRef
    grant: GrantKey
    mode: Mode
    source: str
    participants: frozenset[str]
    channel: str
    root: ActKey
    parent: ActKey | None = None
    scene_event_id: str | None = None
    gain: float | None = None
    shown_as: str | None = None  # Q-X: модальность получателя, если она отличается


class ReceiptStatus(StrEnum):
    """Что сообщил адаптер участника.

    ``UNKNOWN`` не означает «не применил». Участник мог пережить акт, а квитанция потерялась,
    поэтому повторять передачу нельзя.
    """

    APPLIED = "APPLIED"
    NOT_APPLIED = "NOT_APPLIED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class Receipt:
    """Свидетельство адаптера. Говорит о применении, а не о тождестве опыта.

    ``felt_ms`` — сколько акт длился по часам самого участника. ``None``: длительность неизвестна.
    """

    by: str
    status: ReceiptStatus
    felt_ms: int | None = None


class Outcome(StrEnum):
    """Исход акта, который следует из всех квитанций вместе.

    * ``RECEIPTS_COMPLETE`` — применили все. О том, что переживание было одним, это не говорит;
    * ``PARTIAL`` — одни применили, другие нет;
    * ``CANCELLED`` — не применил никто;
    * ``IN_DOUBT`` — хотя бы один ответ неизвестен. Уточнить его можно, повторить акт нельзя.
    """

    RECEIPTS_COMPLETE = "RECEIPTS_COMPLETE"
    PARTIAL = "PARTIAL"
    CANCELLED = "CANCELLED"
    IN_DOUBT = "IN_DOUBT"
