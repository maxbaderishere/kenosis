"""Координатор QUALIA: договоры, допуск, доставка, отзыв (§6).

Участников опрашивают, допускают и слушают одновременно. Неделимы только
решения самого координатора: между проверкой и записью в журнал нет ни одного
``await``, поэтому допуск и отзыв всегда упорядочены.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from kenosis.clocks import CoordinatorClock
from kenosis.errors import Denial, NothingToShare, NullSpaceError, QualiaDenied
from kenosis.qualia.adapter import Link, SubjectAdapter
from kenosis.qualia.incidents import RESPONSES, Incident
from kenosis.qualia.journal import (
    ActRecord,
    Admitted,
    Consented,
    Dispatched,
    Ended,
    GrantRecord,
    Imposed,
    IncidentRaised,
    Journal,
    Opened,
    Proposed,
    Received,
    SessionClosed,
    SessionDraining,
    SessionPhase,
    Withdrawn,
)
from kenosis.qualia.terms import (
    Act,
    ActKey,
    Consent,
    GrantKey,
    Mode,
    Outcome,
    QLevel,
    Receipt,
    ReceiptStatus,
    Terms,
)
from kenosis.registry import Review, SoulRegistry, review
from kenosis.signals import Signal
from kenosis.space import Access, Integrity, NullSpace, SpaceDirectory, SpaceRef


@dataclass(frozen=True, slots=True)
class Runtime:
    """Сборка протокола и её предельная глубина.

    Eden — потребительский клиент MANNA, предел Q-1. SERPENT — исследовательская ветвь ARARAT,
    предел Q-3. На стенде FLN-04 доступно Q-4. Номер сборки не говорит, на какой глубине идёт
    текущий контакт: это задаёт договор.
    """

    name: str
    max_level: QLevel


EDEN = Runtime("qualia-runtime 5.0.14", QLevel.SENSORY)
SERPENT = Runtime("SERPENT 3.7", QLevel.MNEMONIC)
FLN_04 = Runtime("FLN-04 / исследовательский стенд", QLevel.EMPATHIC)


# Проверка получает цепочку от нового акта к корню и возвращает причину отказа.
AdmissionGuard = Callable[[Sequence[Act]], str | None]


class Coordinator:
    """Диспетчер QUALIA: решает, можно ли акту начаться, и собирает свидетельства о нём.

    Путь договора: ``negotiate`` спрашивает всех сразу, ``calibrate`` проверяет, что участники
    различают качества, ``share`` проводит один акт, ``revoke`` или ``leave`` заканчивают участие.
    Отозвать согласие может каждый и в любую минуту, ничьего ответа для этого не нужно.

    На чём держится его надёжность:

    * между проверкой и записью в журнал нет ``await``, поэтому допуск и отзыв всегда упорядочены
      (I4);
    * состояние следует из журнала. После перезапуска координатор читает его заново, а готовности
      теряются намеренно: они годились на один допуск;
    * потерянная квитанция оставляет исход неизвестным. ``query`` уточняет его, но ощущения не
      повторяет (I5).

    Чего он не знает: содержания переживаний, судьбы субъектов и того, одно ли это было переживание.
    ``impose`` открывает договор без согласий. Это вмешательство ведущего, и журнал так его и
    называет.
    """

    def __init__(
        self,
        directory: SpaceDirectory,
        registry: SoulRegistry,
        clock: CoordinatorClock,
        *,
        runtime: Runtime = EDEN,
        journal: Journal | None = None,
        guards: Iterable[AdmissionGuard] = (),
        patience_ms: int = 5_000,
    ) -> None:
        self.clock = clock
        self.runtime = runtime
        self.journal = journal or Journal()
        self._directory = directory
        self._registry = registry
        self._guards = tuple(guards)
        self._patience_ms = patience_ms
        self.on_refusal: Signal[NullSpaceError] = Signal()
        self._links: dict[str, Link] = {}
        self._ready: dict[GrantKey, set[str]] = {}  # теряется при перезапуске, и это верно
        self._in_flight: dict[str, set[asyncio.Task[Receipt | None]]] = {}  # доставки по сеансам
        directory.closed.subscribe(self._space_closed)

    def attach(self, link: Link) -> None:
        """Подключить субъекта. Без этого участником договора он быть не может."""
        self._links[link.adapter.who] = link

    # --- NEGOTIATING ---

    async def negotiate(self, terms: Terms) -> bool:
        """Предложить договор всем сразу. Первый отказ или молчание его отменяет."""
        self.propose(terms)
        return await self._ask_consent(terms, lambda consent: self.accept(terms.key, consent))

    async def _ask_consent(self, terms: Terms, take: Callable[[Consent], None]) -> bool:
        """Спросить всех одновременно и передать каждое согласие в ``take``."""
        asked = [
            asyncio.create_task(self._links[who].adapter.consider(terms))
            for who in sorted(terms.members)
        ]
        try:
            for answer in asyncio.as_completed(asked, timeout=self._patience_ms / 1000):
                consent = await answer
                if consent is None:
                    self._end(terms.key, "участник", "отказ")
                    return False
                take(consent)
        except TimeoutError:
            self._end(terms.key, "QUALIA", "молчание не даёт согласия")
            return False
        finally:
            for task in asked:
                task.cancel()
        return True

    def propose(self, terms: Terms) -> None:
        """Записать предложение, если сборка поддерживает такую глубину. Согласий оно не создаёт."""
        if terms.level > self.runtime.max_level:
            raise self._denied(Denial.RUNTIME, terms, f"{self.runtime.name} до {self.runtime.max_level}")
        self._register(terms)

    def impose(self, terms: Terms) -> None:
        """Открыть договор без согласия участников. Это вмешательство ведущего, а не QUALIA.

        Предел сборки здесь не действует, калибровки нет. Остальные проверки те же: сцена
        открыта, участники известны. Отозвать навязанное может каждый, как и обычный договор.
        """
        self._register(terms)
        self.journal.append(Imposed(terms.key))

    async def limit_depth(self, runtime: Runtime) -> None:
        """Сменить сборку на ходу. Договоры глубже нового предела закрываются сразу."""
        self.runtime = runtime
        deeper = [
            r.terms for r in self.journal.grants.values()
            if r.ended is None and r.terms.level > runtime.max_level
        ]
        for terms in deeper:
            self._end(terms.key, "QUALIA", "предел сборки понижен")
        await asyncio.gather(
            *(self._links[w].halt(t.key) for t in deeper for w in t.members if w in self._links)
        )

    def _register(self, terms: Terms) -> None:
        self._require_open_space(terms)
        if terms.clock_epoch != self.clock.epoch:
            raise self._denied(Denial.CLOCK_LOST, terms, terms.clock_epoch)
        for who in terms.members:
            if who not in self._links or not self._registry.is_known(who):
                raise self._denied(Denial.NOT_A_SUBJECT, terms, who)
        for key, record in list(self.journal.grants.items()):
            if key.session_id != terms.session_id:
                continue
            if record.terms.space != terms.space:
                raise self._denied(Denial.WRONG_SPACE, terms, f"сеанс открыт в {record.terms.space}")
            if key.grant_id == terms.grant_id:
                if key.revision >= terms.revision:
                    raise self._denied(Denial.STALE_REVISION, terms, str(terms.key))
                self._end(key, "QUALIA", "новая редакция")
        if terms.session_id in self.journal.ending:
            raise self._denied(Denial.SESSION_CLOSED, terms, terms.session_id)
        self.journal.append(Proposed(terms))

    def accept(self, grant: GrantKey, consent: Consent) -> None:
        """Записать согласие, если оно дано ровно на этот договор."""
        self._check_consent(self._live_grant(grant).terms, consent)
        self.journal.append(Consented(grant, consent.by))

    def _check_consent(self, terms: Terms, consent: Consent) -> None:
        if consent.by not in terms.members or consent.digest != terms.digest:
            raise self._denied(Denial.CONSENT_MISMATCH, terms, consent.by)

    # --- CALIBRATING ---

    async def calibrate(self, grant: GrantKey, threshold: float = 0.9) -> float:
        """Проверить на нейтральных образцах, различает ли получатель качества и порядок.

        Неудача закрывает договор. Другой способ участия сам собой не подставляется.
        """
        record = self._live_grant(grant)
        if record.consents != record.terms.members:
            raise self._denied(Denial.NOT_OPEN, record.terms, "согласились не все")
        source = self._links[record.terms.source].adapter.sensorium
        worst = 1.0
        for channel in sorted(record.terms.scope):
            shown = source.neutral(channel)
            codes = [source.encode(percept) for percept in shown]
            for who in sorted(record.terms.receivers):
                receiver = self._links[who].adapter.sensorium
                heard = [receiver.reconstruct(code).channel for code in codes]
                hits = sum(a.channel == b for a, b in zip(shown, heard, strict=True))
                worst = min(worst, hits / len(shown))
        if worst < threshold:
            self._end(grant, "QUALIA", f"калибровка: точность {worst:.0%}")
        else:
            self.journal.append(Opened(grant))
        return worst

    # --- OPEN ---

    async def gather_ready(self, grant: GrantKey) -> None:
        """Спросить готовность у всех одновременно. Она годится на один допуск."""
        terms = self._live_grant(grant).terms
        members = sorted(terms.members)
        answers = await asyncio.gather(*(self._links[w].adapter.ready(terms) for w in members))
        if self.journal.grants[grant].ended is None:
            self._ready[grant] = {w for w, ok in zip(members, answers, strict=True) if ok}

    def admit(
        self,
        grant: GrantKey,
        act_id: str,
        channel: str,
        *,
        parent: ActKey | None = None,
        gain: float | None = None,
        scene_event_id: str | None = None,
        via: SpaceRef | None = None,
    ) -> ActRecord:
        """Проверить всё и записать ADMIT одним неделимым действием.

        Повтор с теми же параметрами возвращает прежнее решение.
        """
        record = self.journal.grants.get(grant)
        if record is None:
            raise self._denied(Denial.UNKNOWN_GRANT, None, str(grant))
        terms = record.terms
        key = ActKey(terms.session_id, terms.space.generation, act_id)
        known_parent = self.journal.acts.get(parent) if parent else None
        shown_as = terms.shown_as(channel)
        act = Act(
            key=key,
            space=terms.space,
            grant=grant,
            mode=terms.mode,
            source=terms.source,
            participants=terms.members if terms.mode is Mode.SYNAPSIS else terms.receivers,
            channel=channel,
            root=known_parent.act.root if known_parent else parent or key,
            parent=parent,
            scene_event_id=scene_event_id,
            gain=gain,
            shown_as=shown_as if shown_as != channel else None,
        )
        if via is not None and via != terms.space:
            raise self._denied(Denial.WRONG_SPACE, terms, f"запрос из {via}")
        if (existing := self.journal.acts.get(key)) is not None:
            if existing.act != act:
                raise self._denied(Denial.ACT_CONFLICT, terms, str(key))
            return existing
        self._check_admissible(record, act)
        self._ready.pop(grant, None)
        self.journal.append(Admitted(act, self.clock.now))
        return self.journal.acts[key]

    async def carry_out(self, key: ActKey) -> ActRecord:
        """Допустить всех участников одновременно и собрать квитанции."""
        record = self.journal.acts[key]
        if record.dispatched:
            raise self._denied(Denial.REPLAY, self.journal.grants[record.act.grant].terms, str(key))
        self._check_in_force(self.journal.grants[record.act.grant])
        source = self._links[record.act.source].adapter
        try:
            sample = source.capture(record.act.channel)
        except NothingToShare as missing:
            self._refused(missing)
            raise
        deadline = sample.duration_ms + self._patience_ms
        in_flight = self._in_flight.setdefault(key.session_id, set())

        async def involve(who: str) -> None:
            if key.session_id in self.journal.ending:
                return  # сеанс закрылся раньше, чем доставка началась
            self.journal.append(Dispatched(key, who))
            delivery = asyncio.create_task(self._links[who].deliver(record.act, sample))
            in_flight.add(delivery)
            try:
                # Закрытие транспорта отменяет доставку, и ждать её больше незачем.
                await asyncio.wait({delivery}, timeout=deadline / 1000)
            finally:
                in_flight.discard(delivery)
                arrived = delivery.done() and not delivery.cancelled()
                delivery.cancel()
            if arrived:  # иначе исход у этого участника неизвестен
                self._note_receipt(record, delivery.result())

        await asyncio.gather(*(involve(who) for who in sorted(record.act.participants)))
        return record

    async def share(self, grant: GrantKey, act_id: str, channel: str, **origin: Any) -> ActRecord:
        """Обычный путь одного акта: готовность, допуск, исполнение."""
        await self.gather_ready(grant)
        record = self.journal.grants.get(grant)
        # До записи ADMIT: иначе угасшее ощущение оставило бы акт в вечном IN_DOUBT.
        if record and not self._links[record.terms.source].adapter.holds(channel):
            raise self._refused(NothingToShare(
                f"{record.terms.source} сейчас не испытывает {channel}", audience=[record.terms.source]
            ))  # fmt: skip
        return await self.carry_out(self.admit(grant, act_id, channel, **origin).act.key)

    async def query(self, key: ActKey) -> Outcome:
        """Уточнить судьбу акта у тех, чья квитанция пропала. Ощущение не повторяется."""
        record = self.journal.acts[key]
        missing = [
            who
            for who in sorted(record.act.participants)
            if record.status_of(who) is ReceiptStatus.UNKNOWN and who in self._links
        ]
        answers = await asyncio.gather(
            *(self._links[who].status(key, record.act.grant) for who in missing)
        )
        for receipt in answers:
            self._note_receipt(record, receipt)
        return record.outcome

    # --- DRAINING / CLOSED ---

    async def revoke(self, grant: GrantKey, by: str, reason: str = "отзыв") -> None:
        """Отозвать согласие. Запись в журнале появляется раньше любого ожидания."""
        record = self.journal.grants[grant]
        if by not in record.terms.members:
            raise self._denied(Denial.NOT_A_SUBJECT, record.terms, by)
        self._end(grant, by, reason)
        await asyncio.gather(
            *(self._links[w].halt(grant) for w in record.terms.members if w in self._links)
        )

    async def leave(self, ref: SpaceRef, who: str) -> None:
        """Выйти из сцены и всех её договоров, не дожидаясь остальных."""
        space = self._directory.recall(ref)  # выйти можно и из закрытой сцены
        if space is not None and who in space.members:
            space.leave(who)
        self._registry.disconnect(ref, who)
        mine = [
            key
            for key, record in self.journal.grants.items()
            if record.terms.space == ref and who in record.terms.members and record.ended is None
        ]
        if who in self._links:
            for key in mine:
                self._links[who].adapter.halt(key)  # собственный адаптер останавливается сразу
        await asyncio.gather(*(self.revoke(key, who) for key in mine))

    async def drain(self, session_id: str, reason: str) -> None:
        """Завершить один сеанс: новых актов нет, начатые останавливаются, затем закрыть транспорт.

        Другие сеансы той же сцены продолжаются. Повторный вызов ничего не меняет.
        """
        grants = self.journal.session(session_id)
        if not grants:
            raise self._denied(Denial.UNKNOWN_GRANT, None, session_id)
        if session_id in self.journal.ending:
            return
        self.journal.append(SessionDraining(session_id, reason))
        self._stop_session(session_id, "сеанс завершён")  # причину знает только ведущий
        await asyncio.gather(
            *(self._links[w].halt(g.terms.key)
              for g in grants for w in sorted(g.terms.members) if w in self._links)
        )
        if in_flight := self._in_flight.get(session_id):
            await asyncio.wait(set(in_flight), timeout=self._patience_ms / 1000)
        self._close_transport(session_id)

    def _space_closed(self, space: NullSpace) -> None:
        """Сцены больше нет: закрыть все её сеансы, ни у кого ничего не спрашивая."""
        if space.integrity is Integrity.COLLAPSED:
            self._registry.lose_track(space.ref)
        grants = [r for r in self.journal.grants.values() if r.terms.space == space.ref]
        for session_id in sorted({r.terms.session_id for r in grants}):
            self._stop_session(session_id, "сцена недоступна")
            self._close_transport(session_id)
        for record in grants:
            for who in record.terms.members & self._links.keys():
                # Потерю среды адаптер замечает сам, связь с координатором для этого не нужна.
                self._links[who].adapter.halt(record.terms.key)

    def _stop_session(self, session_id: str, reason: str) -> None:
        """Закрыть договоры сеанса и отменить акты, которых никто ещё не получил."""
        for grant in self.journal.session(session_id):
            self._end(grant.terms.key, "QUALIA", reason)
        for key, record in self.journal.acts.items():
            if key.session_id == session_id and not record.dispatched and not record.withdrawn:
                self.journal.append(Withdrawn(key))

    def _close_transport(self, session_id: str) -> None:
        if self.journal.ending.get(session_id) is SessionPhase.CLOSED:
            return
        self.journal.append(SessionClosed(session_id))
        for delivery in tuple(self._in_flight.pop(session_id, ())):
            delivery.cancel()

    async def recheck(self, ref: SpaceRef) -> None:
        """Заново спросить согласие по открытым договорам сцены. Молчание и отказ их закрывают."""

        async def confirm(record: GrantRecord) -> None:
            terms = record.terms
            space = self._directory.find(ref)
            if space is None or not terms.members <= space.members:
                self._end(terms.key, "QUALIA", "участник вышел из сцены")
            elif not terms.valid_from <= self.clock.now < terms.valid_until:
                self._end(terms.key, "QUALIA", "срок истёк")
            else:
                await self._ask_consent(terms, lambda given: self._check_consent(terms, given))

        await asyncio.gather(*(
            confirm(r) for r in tuple(self.journal.grants.values())
            if r.terms.space == ref and r.opened and r.ended is None
        ))  # fmt: skip

    def report(self, session_id: str, incident: Incident) -> None:
        """Зарегистрировать инцидент. Его первое действие вступает в силу немедленно."""
        self.journal.append(IncidentRaised(session_id, incident))

    # --- наблюдение ---

    def phase(self, session_id: str) -> SessionPhase | None:
        """Фаза сеанса. ``None``: действующего договора сейчас нет."""
        if ending := self.journal.ending.get(session_id):
            return ending
        live = [r for r in self.journal.session(session_id) if r.ended is None]
        if any(r.opened for r in live):
            return SessionPhase.OPEN
        if any(r.consents == r.terms.members for r in live):
            return SessionPhase.CALIBRATING
        return SessionPhase.NEGOTIATING if live else None

    def session_open(self, ref: SpaceRef) -> bool:
        """Есть ли у этой сцены незакрытые договоры."""
        return any(
            r.terms.space == ref and r.ended is None for r in self.journal.grants.values()
        )

    def pending_acts(self, ref: SpaceRef) -> int:
        """Сколько актов сцены остались с неизвестным исходом."""
        return sum(
            r.outcome is Outcome.IN_DOUBT
            for r in self.journal.acts.values()
            if self.journal.grants[r.act.grant].terms.space == ref
        )

    def review(self, ref: SpaceRef) -> Review:
        """Что можно делать с остатком среды. Права удалять у координатора нет."""
        snapshot = self._registry.snapshot(
            ref, pending_acts=self.pending_acts(ref), session_open=self.session_open(ref)
        )
        return review(snapshot, self._registry.version(ref))

    def act_json(self, key: ActKey) -> dict[str, Any]:
        """Запись об акте в формате §6.4."""
        record = self.journal.acts[key]
        act = record.act
        return {
            "session_id": key.session_id,
            "generation": key.generation,
            "grant_id": act.grant.grant_id,
            "revision": act.grant.revision,
            "scene_event_id": act.scene_event_id,
            "act_id": key.act_id,
            "root_act_id": act.root.act_id,
            "parent_act_id": act.parent.act_id if act.parent else None,
            "admit_index": record.admit_index,
            "admitted_at": record.admitted_at,
            "receipts": {w: record.status_of(w).value for w in sorted(act.participants)},
            "outcome": record.outcome.value,
            "payload_stored": False,
        }

    # --- внутреннее ---

    def _refused(self, error: NullSpaceError) -> NullSpaceError:
        self.on_refusal.emit(error)
        return error

    def _denied(self, reason: Denial, terms: Terms | None, detail: str = "") -> QualiaDenied:
        """Подготовить отказ для ``raise`` и сообщить о нём. В журнал QUALIA он не входит."""
        error = QualiaDenied(
            reason,
            detail,
            grant=terms.key if terms else None,
            audience=terms.members if terms else (),
        )
        self._refused(error)
        return error

    def _live_grant(self, grant: GrantKey) -> GrantRecord:
        record = self.journal.grants.get(grant)
        if record is None:
            raise self._denied(Denial.UNKNOWN_GRANT, None, str(grant))
        if record.ended is not None:
            raise self._denied(Denial.ENDED, record.terms, record.ended)
        return record

    def _require_open_space(self, terms: Terms) -> NullSpace:
        """Найти экземпляр договора и убедиться, что в нём ещё можно начинать акты."""
        space = self._directory.find(terms.space)
        if space is None or space.access is Access.CLOSED:
            raise self._denied(Denial.WRONG_SPACE, terms, str(terms.space))
        if space.access is Access.ISOLATED:
            raise self._denied(Denial.ISOLATED, terms, str(terms.space))
        return space

    def _check_in_force(self, record: GrantRecord) -> None:
        """Условия, без которых нельзя ни допускать акт, ни начинать допущенный."""
        terms = record.terms
        self._require_open_space(terms)
        if terms.session_id in self.journal.ending:
            raise self._denied(Denial.SESSION_CLOSED, terms, terms.session_id)
        if record.ended is not None:
            raise self._denied(Denial.ENDED, terms, record.ended)
        if terms.clock_epoch != self.clock.epoch:
            raise self._denied(Denial.CLOCK_LOST, terms, terms.clock_epoch)
        if not terms.valid_from <= self.clock.now < terms.valid_until:
            raise self._denied(Denial.EXPIRED, terms, f"сейчас {self.clock.now}")
        for incident in self.journal.incidents.get(terms.session_id, ()):
            if terms.level in RESPONSES[incident].blocks:
                raise self._denied(Denial.INCIDENT, terms, incident.value)

    def _check_admissible(self, record: GrantRecord, act: Act) -> None:
        terms = record.terms
        self._check_in_force(record)
        if not record.opened:
            raise self._denied(Denial.NOT_OPEN, terms)
        space = self._require_open_space(terms)
        if not terms.members <= space.members:
            raise self._denied(Denial.WRONG_SPACE, terms, str(terms.space))
        if strangers := space.members - terms.scene_members:
            raise self._denied(Denial.UNDECLARED_WITNESS, terms, ", ".join(sorted(strangers)))
        if act.channel not in terms.scope:
            raise self._denied(Denial.OUT_OF_SCOPE, terms, act.channel)
        if record.spent >= terms.max_acts:
            raise self._denied(Denial.LIMIT, terms)
        if self._ready.get(act.grant, set()) != terms.members:
            raise self._denied(Denial.NOT_READY, terms)
        chain = self.journal.ancestry(act)
        for guard in self._guards:
            if objection := guard(chain):
                raise self._denied(Denial.GUARD, terms, objection)

    def _end(self, grant: GrantKey, by: str, reason: str) -> None:
        self._ready.pop(grant, None)
        if self.journal.grants[grant].ended is None:
            self.journal.append(Ended(grant, by, reason))

    def _note_receipt(self, record: ActRecord, receipt: Receipt | None) -> None:
        """Записать новое свидетельство. Окончательный ответ не переписывается."""
        if receipt is None or record.status_of(receipt.by) is not ReceiptStatus.UNKNOWN:
            return
        if receipt != record.receipts.get(receipt.by):
            self.journal.append(Received(record.act.key, receipt))


__all__ = [
    "EDEN",
    "FLN_04",
    "SERPENT",
    "AdmissionGuard",
    "Coordinator",
    "Denial",
    "QualiaDenied",
    "Runtime",
    "SubjectAdapter",
]
