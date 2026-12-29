"""Журнал QUALIA: единый порядок событий и состояние, которое из него следует (§6.3–6.4).

Журнал — единственный источник истины. Координатор после перезапуска
восстанавливает состояние, заново прочитав записи. Содержимого опыта здесь нет.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from kenosis.qualia.incidents import Incident
from kenosis.qualia.terms import Act, ActKey, GrantKey, Outcome, Receipt, ReceiptStatus, Terms
from kenosis.signals import Signal


class SessionPhase(StrEnum):
    """Где находится сеанс. Доступ к сцене и её целостность сюда не входят.

    Согласование, калибровка и открытый контакт сменяют друг друга для каждого договора.
    ``DRAINING`` и ``CLOSED`` относятся ко всему сеансу, и обратного пути из них нет.
    """

    NEGOTIATING = "NEGOTIATING"
    CALIBRATING = "CALIBRATING"
    OPEN = "OPEN"
    DRAINING = "DRAINING"  # новых актов нет, начатые останавливаются
    CLOSED = "CLOSED"  # транспорт закрыт; судьбу контекстов решает реестр


@dataclass(frozen=True, slots=True)
class Proposed:
    """Договор предложен. Согласий в нём ещё нет."""

    terms: Terms


@dataclass(frozen=True, slots=True)
class Consented:
    """Участник согласился на эту редакцию."""

    grant: GrantKey
    by: str


@dataclass(frozen=True, slots=True)
class Opened:
    """Согласились все, калибровка пройдена: акты возможны."""

    grant: GrantKey


@dataclass(frozen=True, slots=True)
class Imposed:
    """Договор открыт вмешательством ведущего. Согласий в нём нет, и журнал их не выдумывает."""

    grant: GrantKey


@dataclass(frozen=True, slots=True)
class Admitted:
    """Акту разрешено начаться (ADMIT). Состоялся ли он, отсюда не следует."""

    act: Act
    at: int


@dataclass(frozen=True, slots=True)
class Dispatched:
    """Допуск отправлен участнику. С этой записи повтор запрещён."""

    act: ActKey
    to: str


@dataclass(frozen=True, slots=True)
class Received:
    """От участника пришла квитанция."""

    act: ActKey
    receipt: Receipt


@dataclass(frozen=True, slots=True)
class Ended:
    """Договор закрыт: отзыв, отказ, сбой калибровки или новая редакция."""

    grant: GrantKey
    by: str
    reason: str


@dataclass(frozen=True, slots=True)
class IncidentRaised:
    """Зарегистрирован инцидент QX. Его ограничения действуют до конца сеанса."""

    session_id: str
    incident: Incident


@dataclass(frozen=True, slots=True)
class Withdrawn:
    """Допущенный акт отменён до первой доставки: начаться он не мог ни у кого."""

    act: ActKey


@dataclass(frozen=True, slots=True)
class SessionDraining:
    """Сеанс завершается: новых актов нет, начатые останавливаются."""

    session_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class SessionClosed:
    """Транспорт сеанса закрыт. Повторно открыть его нельзя."""

    session_id: str


Entry = (
    Proposed | Consented | Opened | Imposed | Admitted | Dispatched | Received | Ended | IncidentRaised
    | Withdrawn | SessionDraining | SessionClosed
)


@dataclass(slots=True)
class GrantRecord:
    """Что журнал знает о договоре. Вычисляется из записей и вручную не меняется.

    ``spent`` — сколько актов уже допущено, ``ended`` — причина закрытия или ``None``, пока договор
    действует. ``imposed`` отмечает договор, который открыл ведущий без согласия участников.
    """

    terms: Terms
    consents: set[str] = field(default_factory=set)
    opened: bool = False
    imposed: bool = False
    ended: str | None = None
    spent: int = 0


@dataclass(slots=True)
class ActRecord:
    """Что журнал знает об акте: когда допущен, кому отправлен и кто что ответил."""

    act: Act
    admit_index: int
    admitted_at: int
    dispatched: set[str] = field(default_factory=set)
    receipts: dict[str, Receipt] = field(default_factory=dict)
    withdrawn: bool = False

    def status_of(self, who: str) -> ReceiptStatus:
        """Ответ участника. Пока квитанции нет, он неизвестен."""
        if self.withdrawn:
            return ReceiptStatus.NOT_APPLIED
        receipt = self.receipts.get(who)
        return ReceiptStatus.UNKNOWN if receipt is None else receipt.status

    @property
    def outcome(self) -> Outcome:
        """Любой пропуск оставляет исход открытым."""
        seen = {self.status_of(who) for who in self.act.participants}
        if ReceiptStatus.UNKNOWN in seen:
            return Outcome.IN_DOUBT
        if seen == {ReceiptStatus.APPLIED}:
            return Outcome.RECEIPTS_COMPLETE
        if seen == {ReceiptStatus.NOT_APPLIED}:
            return Outcome.CANCELLED
        return Outcome.PARTIAL


class Journal:
    """Последовательность записей и состояние, которое из неё следует.

    ``append`` — единственный способ что-то изменить. Записи не правятся и не удаляются, номер
    записи задаёт общий порядок событий. Чтобы восстановить состояние после сбоя, достаточно
    прочитать те же записи ещё раз.

    Содержимого опыта здесь нет: только кто, на что согласился, что допущено и какие пришли
    квитанции. Доказать по журналу, что переживание было общим, нельзя.
    """

    def __init__(self, entries: Iterable[Entry] = ()) -> None:
        self._entries: list[Entry] = []
        self.on_entry: Signal[Entry] = Signal()
        self.grants: dict[GrantKey, GrantRecord] = {}
        self.acts: dict[ActKey, ActRecord] = {}
        self.incidents: dict[str, set[Incident]] = {}
        self.ending: dict[str, SessionPhase] = {}  # сеансы, где новых актов уже не будет
        for entry in entries:
            self.append(entry)

    @property
    def entries(self) -> tuple[Entry, ...]:
        """Все записи по порядку."""
        return tuple(self._entries)

    def append(self, entry: Entry) -> int:
        """Добавить запись и сразу отразить её в состоянии. Вернуть номер."""
        self._entries.append(entry)
        index = len(self._entries)
        match entry:
            case Proposed(terms):
                self.grants[terms.key] = GrantRecord(terms)
            case Consented(grant, by):
                self.grants[grant].consents.add(by)
            case Opened(grant):
                self.grants[grant].opened = True
            case Imposed(grant):
                self.grants[grant].opened = self.grants[grant].imposed = True
            case Admitted(act, at):
                self.acts[act.key] = ActRecord(act, index, at)
                self.grants[act.grant].spent += 1
            case Dispatched(key, to):
                self.acts[key].dispatched.add(to)
            case Received(key, receipt):
                self.acts[key].receipts[receipt.by] = receipt
            case Ended(grant, _, reason):
                self.grants[grant].ended = reason
            case IncidentRaised(session_id, incident):
                self.incidents.setdefault(session_id, set()).add(incident)
            case Withdrawn(key):
                self.acts[key].withdrawn = True
            case SessionDraining(session_id, _):
                self.ending[session_id] = SessionPhase.DRAINING
            case SessionClosed(session_id):
                self.ending[session_id] = SessionPhase.CLOSED
        self.on_entry.emit(entry)
        return index

    def session(self, session_id: str) -> tuple[GrantRecord, ...]:
        """Все договоры сеанса, включая закрытые. Сеанс привязан к одному экземпляру."""
        return tuple(r for key, r in self.grants.items() if key.session_id == session_id)

    def ancestry(self, act: Act) -> tuple[Act, ...]:
        """Причинная цепочка от этого акта к корню, насколько её знает журнал."""
        chain = [act]
        while (parent := chain[-1].parent) is not None and parent in self.acts:
            chain.append(self.acts[parent].act)
        return tuple(chain)
