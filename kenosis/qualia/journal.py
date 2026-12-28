"""Журнал QUALIA: единый порядок событий и состояние, которое из него следует (§6.3–6.4).

Журнал — единственный источник истины. Координатор после перезапуска
восстанавливает состояние, заново прочитав записи. Содержимого опыта здесь нет.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from kenosis.qualia.incidents import Incident
from kenosis.qualia.terms import Act, ActKey, GrantKey, Outcome, Receipt, ReceiptStatus, Terms


@dataclass(frozen=True, slots=True)
class Proposed:
    terms: Terms


@dataclass(frozen=True, slots=True)
class Consented:
    grant: GrantKey
    by: str


@dataclass(frozen=True, slots=True)
class Opened:
    grant: GrantKey


@dataclass(frozen=True, slots=True)
class Admitted:
    act: Act
    at: int


@dataclass(frozen=True, slots=True)
class Dispatched:
    act: ActKey
    to: str


@dataclass(frozen=True, slots=True)
class Received:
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
    session_id: str
    incident: Incident


Entry = (
    Proposed | Consented | Opened | Admitted | Dispatched | Received | Ended | IncidentRaised
)


@dataclass(slots=True)
class GrantRecord:
    terms: Terms
    consents: set[str] = field(default_factory=set)
    opened: bool = False
    ended: str | None = None
    spent: int = 0


@dataclass(slots=True)
class ActRecord:
    act: Act
    admit_index: int
    admitted_at: int
    dispatched: set[str] = field(default_factory=set)
    receipts: dict[str, Receipt] = field(default_factory=dict)

    def status_of(self, who: str) -> ReceiptStatus:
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
    def __init__(self, entries: Iterable[Entry] = ()) -> None:
        self._entries: list[Entry] = []
        self.on_entry: Callable[[Entry], None] | None = None
        self.grants: dict[GrantKey, GrantRecord] = {}
        self.acts: dict[ActKey, ActRecord] = {}
        self.incidents: dict[str, set[Incident]] = {}
        for entry in entries:
            self.append(entry)

    @property
    def entries(self) -> tuple[Entry, ...]:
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
        if self.on_entry is not None:
            self.on_entry(entry)
        return index

    def ancestry(self, act: Act) -> tuple[Act, ...]:
        """Причинная цепочка от этого акта к корню, насколько её знает журнал."""
        chain = [act]
        while (parent := chain[-1].parent) is not None and parent in self.acts:
            chain.append(self.acts[parent].act)
        return tuple(chain)
