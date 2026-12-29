"""Три представления сеанса Белого океана по §13 технического референса.

Карточка отвечает, что происходит сейчас. Лента показывает, когда и в каком порядке
менялось состояние. Сводка узла говорит, что работает после выхода участников.
Системные строки на английском, речь и содержание переживаний сюда не попадают.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from kenosis.clocks import stamp
from kenosis.errors import Level, NullSpaceError, QualiaDenied
from kenosis.qualia.incidents import Incident
from kenosis.qualia.journal import (
    ActRecord, Admitted, Consented, Dispatched, Ended, Entry, GrantRecord, Imposed, IncidentRaised,
    Opened, Proposed, Received, SessionClosed, SessionDraining, Withdrawn,
)  # fmt: skip
from kenosis.qualia.terms import ActKey, GrantKey, Outcome, QLevel, ReceiptStatus
from kenosis.registry import Review
from kenosis.signals import Signal
from kenosis.space import Access, NullSpace, SceneEvent
from kenosis.world import World

COLUMN = 26  # с этой позиции начинаются значения карточки
ENVIRONMENT = "ENVIRONMENT"  # источник события, у которого нет автора внутри сцены
OUTSIDER = "OUTSIDE VOICE"  # тот, кто обращается к участникам извне

# Начало причины, с которой закрыт договор → строка ленты. Остальное — просто конец договора.
_ENDINGS = {
    "отзыв": ("Consent revoked", "INFO"),
    "отказ": ("Consent declined", "INFO"),
    "новое предложение": ("Grant superseded", "INFO"),
    "другая глубина": ("Grant superseded", "INFO"),
    "вмешательство ведущего": ("Grant superseded", "WARN"),
    "молчание": ("Consent timeout", "WARN"),
    "калибровка": ("Calibration failed", "WARN"),
    "срок истёк": ("Grant expired", "WARN"),
    "состав изменился": ("Scene members changed", "WARN"),
    "участник вышел": ("Participant left", "WARN"),
}


def field(label: str, value: object) -> str:
    """Строка карточки. Несколько значений встают столбцом."""
    first, *rest = str(value).split("\n")
    return "\n".join([f"{label + ':':{COLUMN}}{first}", *(" " * COLUMN + line for line in rest)])


def _block(lines: Iterable[str], note: str) -> str:
    return "\n".join(["```text", *lines, "```", "", note])


def _letter(index: int) -> str:
    return chr(ord("A") + index) if index < 26 else str(index + 1)


class NullJournal:
    """Журнал дежурного: карточка, лента и сводка узла одного сеанса (референс, §13).

    Карточка отвечает, что происходит сейчас. Лента показывает, в каком порядке менялось состояние.
    Сводка узла — что продолжает работать, когда участники вышли.

    ``viewer`` — участник, которому журнал принадлежит: чужих событий в нём нет. ``None`` — дежурный
    снаружи, ему видна вся телеметрия сеанса.

    Присутствие, договор, доступ к сцене и её наблюдаемая целостность показаны раздельно. Журнал
    остаётся читаемым и после закрытия сцены. Диагноз ведущего (``Supervisor``) сюда не попадает:
    видно только то, что доступно по телеметрии.

    Время снимается при получении события: часы сцены могут стоять на паузе.
    """

    def __init__(self, world: World, space: NullSpace, session: str, viewer: str | None) -> None:
        self.world = world
        self.space = space
        self.session = session
        self.viewer = viewer
        self.start = world.coordinator.clock.now
        self.location = f"{space.ref.space_id.replace('/', ' / ')} / GENERATION {space.ref.generation}"
        self.events: list[str] = []
        self.on_line: Signal[str] = Signal()  # новая строка ленты
        self._last_scene = "NONE"
        self._grants: list[GrantKey] = []  # в порядке предложения
        self._finished: set[ActKey] = set()
        space.on_event.subscribe(self._scene)
        space.on_refusal.subscribe(self._refusal)
        world.coordinator.journal.on_entry.subscribe(self._entry)
        world.coordinator.on_refusal.subscribe(self._refusal)

    # --- лента ---

    def note(self, message: str, level: str = "INFO") -> None:
        """Добавить строку: одна на изменение (§13.5)."""
        elapsed = stamp(self.world.coordinator.clock.now - self.start)
        self.events.append(line := f"{elapsed}   [{level}]   {message}")
        self.on_line.emit(line)

    def _concerns(self, members: Iterable[str]) -> bool:
        return self.viewer is None or self.viewer in members

    def _scene(self, event: SceneEvent) -> None:
        if event.actor != self.viewer and not self._concerns(event.audience):
            return
        self._last_scene = event.event_id.upper()
        nobody = OUTSIDER if event.outside else ENVIRONMENT
        source = "SUBJECT_ID UNKNOWN" if event.common else (event.actor or nobody).upper()
        self.note(f"{self._last_scene} / {source}")

    def _entry(self, entry: Entry) -> None:
        journal = self.world.coordinator.journal
        if isinstance(entry, IncidentRaised):
            if entry.session_id == self.session:
                self.note(f"Incident / {entry.incident}", "WARN")
            return
        if isinstance(entry, (SessionDraining, SessionClosed)):
            if entry.session_id == self.session and any(
                self._concerns(r.terms.members) for r in journal.session(self.session)
            ):
                self._ending(entry)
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
                or not self._concerns(terms.members)):
            return
        grant = f"{key.grant_id} / REVISION {key.revision}"
        match entry:
            case Proposed():
                self._grants.append(key)
                self.note(f"{grant} proposed / {terms.level} / {terms.mode} / SOURCE {terms.source.upper()}")
            case Consented(_, by):
                self.note(f"{grant} / {by.upper()} / Consent confirmed")
            case Opened():
                self.note(f"{grant} / Grant active")
            case Imposed():
                self.note(f"{grant} / Grant active / NO CONSENT", Level.CRITICAL)
            case Admitted(act, _):
                about = (act.scene_event_id or "", act.channel)
                self.note(" / ".join([f"{act.key.act_id} admitted", grant,
                                      *(part.upper() for part in about if part)]))
            case Received(act_key, receipt) if receipt.status is not ReceiptStatus.UNKNOWN:
                self.note(f"{act_key.act_id} / {receipt.by.upper()} / {receipt.status}")
            case Withdrawn(act_key):
                self.note(f"{act_key.act_id} withdrawn")
            case Ended(_, by, reason):
                told, level = next((line for start, line in _ENDINGS.items() if reason.startswith(start)),
                                   ("Grant ended", "WARN"))
                who = by.upper() if told.startswith("Consent") and by in terms.members else ""
                self.note(" / ".join(part for part in (grant, who, told) if part), level)

    def _ending(self, entry: SessionDraining | SessionClosed) -> None:
        if isinstance(entry, SessionDraining):
            self.note("Session draining / New acts blocked")
            return
        self.note("Transport closed")
        decision = self.world.coordinator.review(self.space.ref)
        self.note(f"Context review / {decision}", "WARN" if decision is Review.HOLD else "INFO")

    def _refusal(self, error: NullSpaceError) -> None:
        """Записать отказ, если он касается того, чей это журнал."""
        if not self._concerns(error.audience):
            return
        if isinstance(error, QualiaDenied) and error.grant and error.grant.session_id != self.session:
            return
        self.note(error.entry, error.level)

    def finished(self, record: ActRecord) -> None:
        """Ждать квитанций больше не будут: записать, чего недостаёт, и исход."""
        self._finished.add(record.act.key)
        name = record.act.key.act_id
        for who in sorted(record.act.participants):
            if record.status_of(who) is ReceiptStatus.UNKNOWN:
                self.note(f"{name} / {who.upper()} / Receipt unavailable", "WARN")
        if record.outcome is Outcome.IN_DOUBT:
            self.note(f"{name} / {record.outcome}", "WARN")
            self.note(f"{name} / Replay blocked")
        else:
            self.note(f"{name} / {record.outcome}")

    # --- карточка ---

    @property
    def _connected(self) -> bool:
        return self.viewer in self.space.members and self.space.access is not Access.CLOSED

    def _state(self, grant: GrantRecord) -> str:
        if grant.ended:
            return "ENDED"
        if self.world.coordinator.clock.now >= grant.terms.valid_until:
            return "EXPIRED"
        return "OPEN" if grant.opened else "NEGOTIATING"

    def _current(self) -> list[GrantRecord]:
        """Договоры одного соглашения: действующие, иначе последние предложенные.

        У каждого источника свой договор, поэтому на одной глубине их бывает несколько.
        """
        known = [self.world.coordinator.journal.grants[key] for key in self._grants]
        for state in ("OPEN", "NEGOTIATING"):
            if listed := [r for r in known if self._state(r) == state]:
                last = listed[-1].terms
                return [r for r in listed if (r.terms.level, r.terms.mode, r.terms.members)
                        == (last.level, last.mode, last.members)]
        return known[-1:]

    def card_lines(self) -> list[str]:
        """Сначала состояние и срок, затем состав, доступ, текущая операция и ограничения."""
        grants = self._current()
        return [f"QUALIA SESSION / {self.session}", self.location, "", *self._term(grants),
                "", *self._members(grants), "", *self._protocol(grants), "", *self._operation(grants)]

    def _term(self, grants: Sequence[GrantRecord]) -> list[str]:
        coordinator = self.world.coordinator
        now = coordinator.clock.now
        lines = [
            field("ENVIRONMENT", "NULL SPACE"),
            field("SPACE ACCESS", self.space.access),
            field("OBSERVED INTEGRITY", self.world.supervisor.observed(self.space.ref) or "UNKNOWN"),
        ]
        if self.viewer is not None:
            lines.append(field("OBSERVER PRESENCE", "PRESENT" if self._connected else "LEFT"))
        lines += [
            field("SESSION STATE", coordinator.phase(self.session) or "NONE"),
            field("RUNTIME", coordinator.runtime.name.removeprefix("qualia-runtime ")),
            field("CLOCK", "COORDINATOR / MONOTONIC"),
            field("NOW", f"{now} ms"),
        ]
        if not grants:
            return [*lines, field("GRANT", "NONE")]
        until = min(r.terms.valid_until for r in grants)
        names = " + ".join(r.terms.grant_id for r in grants)
        return [
            *lines,
            field("GRANT", f"{names} / REVISION {grants[-1].terms.revision}"),
            field("GRANT STATE", self._state(grants[-1])),
            field("VALID UNTIL", f"{until} ms"),
            field("TIME REMAINING", f"{max(0, until - now)} ms"),
        ]

    def _members(self, grants: Sequence[GrantRecord]) -> list[str]:
        """До договора субъекты сеанса — все, кто в сцене."""
        present = self.space.members
        members = grants[-1].terms.members if grants else present
        outside = ", ".join(sorted(present - members)).upper() or "NONE"
        return [
            field("SCENE MEMBERS", len(present)),
            *(field(f"SUBJECT {_letter(i)}", who.upper()) for i, who in enumerate(sorted(members))),
            field("SCENE ONLY", outside),
            field("ACTIVE PARTICIPANTS", len(members & present) if self._active(grants) else 0),
            field("MUTUAL CONSENT", self._consent(grants)),
        ]

    def _active(self, grants: Sequence[GrantRecord]) -> bool:
        return bool(grants) and self._state(grants[-1]) == "OPEN"

    @staticmethod
    def _consent(grants: Sequence[GrantRecord]) -> str:
        if not grants:
            return "NONE"
        if any(r.imposed for r in grants):
            return "NONE / IMPOSED"
        given = min(len(r.consents) for r in grants)
        needed = len(grants[-1].terms.members)
        return "CONFIRMED" if given == needed else f"{given}/{needed}"

    def _protocol(self, grants: Sequence[GrantRecord]) -> list[str]:
        level = grants[-1].terms.level if grants else QLevel.SEMANTIC
        incidents = self.world.coordinator.journal.incidents.get(self.session, set())
        separation = "STABLE"
        if Incident.EGO_DISSOLUTION in incidents:
            separation = "UNKNOWN"  # инцидент сам не снимается, даже если связь уже закрыта
            if self._active(grants):
                level, separation = QLevel.UNITY, "FAILED"
        lines = [
            field("QUALIA PROTOCOL", "ACTIVE" if self._active(grants) else "INACTIVE"),
            field("PROTOCOL LEVEL", f"{level} / {level.name}"),
            field("MODE", grants[-1].terms.mode if grants else "NONE"),
        ]
        if grants:
            # Без Ковчега в сцену не войти, поэтому другой точки сопряжения не бывает.
            lines += [field(f"ANCHOR {_letter(i)}", "ARK") for i in range(len(grants[-1].terms.members))]
        return [*lines, field("IDENTITY SEPARATION", separation)]

    def _operation(self, grants: Sequence[GrantRecord]) -> list[str]:
        lines = [field("SCENE EVENT", self._last_scene)]
        if grants:
            record = self._latest_act(grants)
            lines.append(field("ACT", record.act.key.act_id if record else "NONE"))
            if record:
                lines += [
                    field("EXPERIENCE ORIGIN", record.act.source.upper()),
                    field("EXPERIENCE PARTICIPANTS", len(record.act.participants)),
                ]
            scope = sorted({channel.upper() for r in grants for channel in r.terms.scope})
            lines.append(field("SCOPE", "\n".join(scope)))
            if record:
                lines.append(field("ACT STATUS", self._status(record)))
            left = sum(r.terms.max_acts - r.spent for r in grants if self._state(r) == "OPEN")
            lines.append(field("ACTS REMAINING", left))
        shares_memory = self._active(grants) and grants[-1].terms.level is QLevel.MNEMONIC
        return [
            *lines,
            field("MEMORY TRANSFER", "EPISODE" if shares_memory else "NONE"),
            field("PAYLOAD RECORDING", "OFF"),
            field("REPLAY", "DISABLED"),
        ]

    def _latest_act(self, grants: Sequence[GrantRecord]) -> ActRecord | None:
        keys = {r.terms.key for r in grants}
        acts = reversed(self.world.coordinator.journal.acts.values())
        return next((r for r in acts if r.act.grant in keys), None)

    def _status(self, record: ActRecord) -> str:
        """Пока квитанции ещё ждут, известно только решение диспетчера."""
        return record.outcome if record.act.key in self._finished else "ADMITTED"

    def card(self) -> str:
        """Карточка сеанса в Markdown."""
        record = self._latest_act(self._current())
        if record and self._status(record) == Outcome.IN_DOUBT:
            note = "Квитанций недостаточно для установления исхода. Повтор акта заблокирован."
        else:
            note = "Содержание речи и ощущений не записывается."
        return _block(self.card_lines(), note)

    # --- лента и сводка целиком ---

    def heading(self) -> list[str]:
        """Заголовок ленты: сеанс, место и начало отсчёта."""
        return [f"QUALIA EVENTS / {self.session}", self.location,
                f"ELAPSED / SESSION START / COORDINATOR {self.start} ms"]

    def panel_lines(self) -> list[str]:
        """Сводка узла: что известно о связях, кандидатах и остатке."""
        coordinator = self.world.coordinator
        ref = self.space.ref
        snapshot = self.world.registry.snapshot(
            ref, pending_acts=coordinator.pending_acts(ref), session_open=coordinator.session_open(ref)
        )
        if self.viewer is None:
            label, connected = "TRANSPORT", snapshot.connections
        else:
            label, connected = f"{self.viewer} TRANSPORT", int(self._connected)
        rows = {
            label: None if connected is None else "OPEN" if connected else "CLOSED",
            "CONNECTIONS": snapshot.connections,
            "REMAINING CANDIDATES": snapshot.candidates,
            "UNRESOLVED CONTEXTS": snapshot.unresolved_contexts,
            "PENDING ACTS": snapshot.pending_acts,
            "CONTEXT REVIEW": coordinator.review(ref),
            "RESOURCE RELEASE": "NOT AUTHORIZED",
        }
        return [
            f"NODE REPORT / {self.session}", self.location, "COUNTERS / QS-017 + QUALIA", "",
            *(f"{name:<{COLUMN}}{'UNKNOWN' if value is None else str(value):>16}"
              for name, value in rows.items()),
        ]  # fmt: skip

    def panel(self) -> str:
        """Сводка узла в Markdown."""
        return _block(self.panel_lines(), "Счётчики относятся ко всему пространству."
                      " Координатор не выдаёт разрешение на освобождение ресурсов.")

    def render(self) -> str:
        """Выгрузка всех трёх представлений в Markdown."""
        timeline = _block(
            [*self.heading(), "", *self.events],
            "Время отсчитывается от начала встречи. При совпадении отметок сохранён порядок событий.",
        )
        return "\n\n".join([self.card(), timeline, self.panel()])
