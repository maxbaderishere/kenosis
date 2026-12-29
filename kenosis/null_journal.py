"""Три представления сеанса Белого океана по §13 технического референса."""

from __future__ import annotations

from kenosis.clocks import stamp
from kenosis.errors import NullSpaceError, QualiaDenied
from kenosis.qualia.journal import (
    ActRecord, Admitted, Consented, Dispatched, Ended, Entry, Imposed, IncidentRaised,
    Opened, Proposed, Received, SessionClosed, SessionDraining, Withdrawn,
)
from kenosis.qualia.terms import GrantKey, Outcome
from kenosis.space import Access, NullSpace, SceneEvent
from kenosis.world import World


def _block(lines: list[str], note: str) -> str:
    return "\n".join(["```text", *lines, "```", "", note])


def _field(label: str, value: object) -> str:
    return f"{label + ':':26}{value}"


class NullJournal:
    """Снимает время при получении события. Часы сцены могут стоять на паузе.

    Присутствие, договор, доступ к сцене и её наблюдаемая целостность показаны
    раздельно. Журнал остаётся читаемым и после закрытия сцены. Диагноз ведущего
    (``Supervisor``) сюда не попадает: видно только то, что доступно по телеметрии.
    """

    def __init__(self, world: World, space: NullSpace, session: str, viewer: str) -> None:
        self.world = world
        self.space = space
        self.session = session
        self.viewer = viewer
        self.start = world.coordinator.clock.now
        self.location = f"{space.ref.space_id.replace('/', ' / ')} / GENERATION {space.ref.generation}"
        self.events: list[str] = []
        self.last_scene = "NONE"
        self.latest: GrantKey | None = None
        self.results: dict[GrantKey, ActRecord] = {}
        space.on_event.subscribe(self._scene)
        space.on_refusal.subscribe(self._refusal)
        world.coordinator.journal.on_entry.subscribe(self._entry)
        world.coordinator.on_refusal.subscribe(self._refusal)

    def _add(self, message: str, level: str = "INFO") -> None:
        elapsed = stamp(self.world.coordinator.clock.now - self.start)
        self.events.append(f"{elapsed}   [{level}]   {message}")

    def _scene(self, event: SceneEvent) -> None:
        if self.viewer not in event.audience and event.actor != self.viewer:
            return
        self.last_scene = event.event_id.upper()
        source = event.actor if event.actor is not None else "внешнее событие"
        self._add(f"{self.last_scene} / {source}")

    def _entry(self, entry: Entry) -> None:
        journal = self.world.coordinator.journal
        if isinstance(entry, IncidentRaised):
            if entry.session_id == self.session:
                self._add(f"Incident / {entry.incident}", "WARN")
            return
        if isinstance(entry, (SessionDraining, SessionClosed)):
            if entry.session_id == self.session and any(
                self.viewer in r.terms.members for r in journal.session(self.session)
            ):
                self._add("Session draining / New acts blocked"
                          if isinstance(entry, SessionDraining) else "Transport closed")
            return
        if isinstance(entry, Proposed):
            key = entry.terms.key
        elif isinstance(entry, Admitted):
            key = entry.act.grant
        elif isinstance(entry, (Received, Dispatched, Withdrawn)):
            key = journal.acts[entry.act].act.grant
        else:
            key = entry.grant
        terms = journal.grants[key].terms
        if (key.session_id != self.session or terms.space != self.space.ref
                or self.viewer not in terms.members):
            return
        grant = f"{key.grant_id} / REVISION {key.revision}"
        match entry:
            case Proposed():
                self.latest = key
                self._add(f"{grant} proposed / {terms.level} / {terms.mode}")
            case Consented(_, by):
                self._add(f"{grant} / {by} consented")
            case Opened():
                self._add(f"{grant} active")
            case Imposed():
                self._add(f"{grant} active / NO CONSENT", "CRITICAL")
            case Admitted(act, _):
                self._add(f"{act.key.act_id} admitted / {grant}")
            case Dispatched(act_key, who):
                self._add(f"{act_key.act_id} dispatched / {who}")
            case Received(act_key, receipt):
                self._add(f"{act_key.act_id} / {receipt.by} / {receipt.status}")
            case Withdrawn(act_key):
                self._add(f"{act_key.act_id} withdrawn")
            case Ended(_, by, reason):
                if reason == "отзыв":
                    self._add(f"{grant} / {by} revoked consent")
                elif reason == "отказ":
                    self._add(f"{grant} declined")
                else:
                    self._add(f"{grant} ended", "WARN")

    def _refusal(self, error: NullSpaceError) -> None:
        """Записать отказ, если он касается того, чей это журнал."""
        if self.viewer not in error.audience:
            return
        if isinstance(error, QualiaDenied) and error.grant and error.grant.session_id != self.session:
            return
        self._add(error.entry, error.level)

    def finished(self, record: ActRecord) -> None:
        self.results[record.act.grant] = record
        name = record.act.key.act_id
        for who in sorted(record.act.participants - record.receipts.keys()):
            self._add(f"{name} / {who} / Receipt unavailable", "WARN")
        self._add(f"{name} / {record.outcome}",
                  "WARN" if record.outcome is Outcome.IN_DOUBT else "INFO")

    @property
    def _connected(self) -> bool:
        return self.viewer in self.space.members and self.space.access is not Access.CLOSED

    def card(self) -> str:
        coordinator = self.world.coordinator
        now = coordinator.clock.now
        lines = [
            f"QUALIA SESSION / {self.session}", self.location, "",
            _field("ENVIRONMENT", "NULL SPACE"),
            _field("SPACE ACCESS", self.space.access),
            _field("OBSERVED INTEGRITY", self.world.supervisor.observed(self.space.ref) or "UNKNOWN"),
            _field("OBSERVER PRESENCE", "PRESENT" if self._connected else "LEFT"),
            _field("SESSION STATE", coordinator.phase(self.session) or "NONE"),
            _field("RUNTIME", coordinator.runtime.name),
            _field("CLOCK", "COORDINATOR / MONOTONIC"),
            _field("NOW", f"{now} ms"),
        ]
        key = self.latest
        grant = coordinator.journal.grants[key] if key else None
        if grant:
            terms = grant.terms
            lines.extend([
                _field("GRANT", f"{terms.grant_id} / REVISION {terms.revision}"),
                _field("VALID UNTIL", f"{terms.valid_until} ms"),
                _field("TIME REMAINING", f"{max(0, terms.valid_until - now)} ms"),
            ])
        else:
            lines.append(_field("GRANT", "NONE"))
        lines.extend(["", _field("SCENE MEMBERS", len(self.space.members)),
                      _field("PRESENT", ", ".join(sorted(self.space.members)) or "NONE"), ""])
        note = "В ленту попадают события сцены, доступные Габриэлу. Содержание ощущений не записывается."
        if grant and key:
            terms = grant.terms
            if grant.ended:
                state = "ENDED"
            elif now >= terms.valid_until:
                state = "EXPIRED"
            else:
                state = "OPEN" if grant.opened else "NEGOTIATING"
            remaining = terms.max_acts - grant.spent if state == "OPEN" else 0
            lines.extend([
                _field("GRANT STATE", state),
                _field("CONSENTS RECEIVED", len(grant.consents)),
                _field("PROTOCOL LEVEL", terms.level),
                _field("MODE", terms.mode),
                _field("SCOPE", ", ".join(sorted(terms.scope)).upper()),
                "", _field("SCENE EVENT", self.last_scene),
            ])
            record = next((r for r in reversed(coordinator.journal.acts.values())
                           if r.act.grant == key), None)
            lines.append(_field("ACT", record.act.key.act_id if record else "NONE"))
            if record:
                status = record.outcome if key in self.results else "ADMITTED"
                lines.append(_field("ACT STATUS", status))
                if status == Outcome.IN_DOUBT:
                    note = "Квитанций недостаточно для установления исхода. Повтор акта заблокирован."
            lines.append(_field("ACTS REMAINING", remaining))
        else:
            lines.append(_field("SCENE EVENT", self.last_scene))
        lines.extend([_field("PAYLOAD RECORDING", "OFF"), _field("REPLAY", "DISABLED")])
        return _block(lines, note)

    def panel(self) -> str:
        coordinator = self.world.coordinator
        ref = self.space.ref
        snapshot = self.world.registry.snapshot(
            ref, pending_acts=coordinator.pending_acts(ref), session_open=coordinator.session_open(ref)
        )
        transport = "OPEN" if self._connected else "CLOSED"
        decision = coordinator.review(ref)
        rows = {
            f"{self.viewer} TRANSPORT": transport,
            "CONNECTIONS": snapshot.connections,
            "REMAINING CANDIDATES": snapshot.candidates,
            "UNRESOLVED CONTEXTS": snapshot.unresolved_contexts,
            "PENDING ACTS": snapshot.pending_acts,
            "CONTEXT REVIEW": decision,
            "RESOURCE RELEASE": "NOT AUTHORIZED",
        }
        lines = [f"NODE REPORT / {self.session}", self.location, "COUNTERS / QS-017 + QUALIA", ""]
        for label, value in rows.items():
            shown = "UNKNOWN" if value is None else str(value)
            lines.append(f"{label:<26}{shown:>16}")
        note = "Счётчики относятся ко всему пространству. Координатор не выдаёт разрешение на освобождение ресурсов."
        return _block(lines, note)

    def render(self) -> str:
        timeline = _block([
            f"QUALIA EVENTS / {self.session}", self.location,
            f"ELAPSED / SESSION START / COORDINATOR {self.start} ms", "", *self.events,
        ], "Время отсчитывается от начала встречи. При совпадении отметок сохранён порядок событий.")
        return "\n\n".join([self.card(), timeline, self.panel()])
