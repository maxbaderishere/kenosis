"""Ведущий: внешний наблюдатель, который знает правду о сцене и ведёт свой журнал.

Он задаёт условия испытания: Завеса выдержала воздействие, LΩ попала в среду,
пропала телеметрия. Реплика, согласие и Q-5 сами этих событий не порождают. Кроме ведущего,
их вызывает только завершённый акт вскрытия Ковчега (``kenosis.observe.opening``).
Содержимого Ковчега ведущий не получает и не создаёт, ему известен только сам факт.

Голоса и журналы участников этот журнал не видят. Он живёт дольше сцены.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass

from kenosis.clocks import WorldTime, stamp
from kenosis.errors import Level
from kenosis.parokhet import VeilEvent
from kenosis.qualia.coordinator import Coordinator
from kenosis.qualia.journal import (
    Admitted, Entry, Imposed, IncidentRaised, Journal, Received, SessionClosed, SessionDraining,
    Withdrawn,
)  # fmt: skip
from kenosis.qualia.terms import ActKey, Outcome, ReceiptStatus
from kenosis.space import Access, Integrity, NullSpace, SceneObject, SpaceDirectory, SpaceRef

INFO = "INFO"


@dataclass(frozen=True, slots=True)
class Record:
    """Строка внешнего журнала. Ключ — экземпляр, сеанс, акт и номер события.

    ``at`` отсчитывается по внешним часам мира, а не по часам сцены: те останавливаются вместе с
    ней, а журнал ведущего продолжается.
    """

    number: int
    at: int  # внешние часы с начала испытания
    level: str
    space: SpaceRef
    message: str
    session_id: str | None = None
    act_id: str | None = None

    def __str__(self) -> str:
        subject = " ".join(p for p in (self.act_id, self.message) if p)
        told = " / ".join(p for p in (self.session_id, subject) if p)
        return f"{stamp(self.at)}   [{self.level}]   {told}"


class Supervisor:
    """Ведущий: стоит вне сцены и единственный знает о ней правду.

    Он не субъект: у него нет Ковчега, присутствия и записи в реестре, поэтому в общих актах он не
    участвует. Через него происходит то, чего участники сделать не могут:

    * ``force_attempt`` — Завеса выдержала воздействие, закончился один сеанс;
    * ``aletheia`` — LΩ попала в среду, экземпляр разрушен;
    * ``telemetry_lost`` и ``telemetry_restored`` — снаружи сцену перестали и снова стали видеть;
    * ``attest`` — у предмета нашлись две версии под одним номером;
    * ``restore`` — сцену сверили, согласия спросили заново, и она снова открыта.

    ``observed`` возвращает то, что видно по телеметрии. Разрушение и пропавшая связь выглядят
    снаружи одинаково, поэтому в обоих случаях ответ — ``None``, «неизвестно».
    """

    def __init__(
        self, time: WorldTime, directory: SpaceDirectory, coordinator: Coordinator
    ) -> None:
        self._time = time
        self._directory = directory
        self._records: list[Record] = []
        self._dark: set[SpaceRef] = set()  # экземпляры, чья телеметрия пропала
        self.watch(coordinator)
        directory.closed.subscribe(self._space_closed)

    def watch(self, coordinator: Coordinator) -> None:
        """Следить за этим координатором. Журнал прежнего после перезапуска не читается."""
        self._coordinator = coordinator
        journal = coordinator.journal
        journal.on_entry.subscribe(lambda entry: self._entry(journal, entry))

    # --- события Завесы ---

    async def force_attempt(self, ref: SpaceRef, session_id: str | None = None) -> None:
        """Завеса выдержала принудительное воздействие. Завершается один затронутый сеанс.

        Сцена цела, другие сеансы продолжаются. Повторные попытки урона не накапливают.
        Без ``session_id`` договора нет, и свою беседу завершает вызывающий.
        """
        self._require_known(ref)
        self._note(Level.CRITICAL, ref, f"{VeilEvent.FORCE_ATTEMPT} / Veil held", session_id)
        if session_id is not None:
            await self._coordinator.drain(session_id, "принудительное воздействие на Завесу")
        self._note(INFO, ref, f"Context review / {self._coordinator.review(ref)}", session_id)

    def aletheia(self, ref: SpaceRef, *, after_ms: int = 0) -> None:
        """LΩ попала в среду. В тот же шаг наступает APOCALYPSIS (референс, §7).

        Раскрытие, назначенное заранее, опережает любой допуск того же такта.
        """
        space = self._require_known(ref)
        if after_ms <= 0 or space.access is Access.CLOSED:
            self._apocalypsis(ref)
            return
        space.ordain_collapse(self._time.now + after_ms)
        asyncio.get_running_loop().call_later(after_ms / 1000, self._apocalypsis, ref)

    def _apocalypsis(self, ref: SpaceRef) -> None:
        if self._directory.find(ref) is None:
            return  # уже закрыто: раскрывать негде
        self._note(
            Level.CRITICAL, ref,
            f"SIMULATOR ONLY / {VeilEvent.ALETHEIA} / {VeilEvent.APOCALYPSIS}",
        )  # fmt: skip
        self._directory.collapse(ref)
        self._note(Level.ERROR, ref, "Scene clock unavailable / Cause UNKNOWN")
        for key, record in self._coordinator.journal.acts.items():
            if record.act.space == ref and record.outcome is Outcome.IN_DOUBT:
                self._note(Level.WARN, ref, f"{Outcome.IN_DOUBT} / Replay blocked", act=key)
        self._note(Level.WARN, ref, f"Context review / {self._coordinator.review(ref)}")

    # --- наблюдаемая целостность ---

    def observed(self, ref: SpaceRef) -> Integrity | None:
        """Что видно снаружи по телеметрии. ``None``: неизвестно, и разрушение видно так же."""
        space = self._directory.recall(ref)
        if space is None or ref in self._dark or space.integrity is Integrity.COLLAPSED:
            return None
        return space.integrity

    def dark(self, ref: SpaceRef) -> bool:
        """Пропала ли телеметрия этого экземпляра."""
        return ref in self._dark

    def telemetry_lost(self, ref: SpaceRef) -> None:
        """Телеметрия пропала. Сцена изолируется до проверки, но разрушенной не объявляется."""
        space = self._require_known(ref)
        if space.access is Access.CLOSED or ref in self._dark:
            return
        self._dark.add(ref)
        space.isolate()
        self._note(Level.WARN, ref, "Telemetry lost / Integrity UNKNOWN / Space ISOLATED")

    def telemetry_restored(self, ref: SpaceRef) -> None:
        """Телеметрия вернулась. Изоляцию снимает только ``restore``."""
        self._require_known(ref)
        if ref in self._dark:
            self._dark.discard(ref)
            self._note(INFO, ref, "Telemetry restored / Verification required")

    def attest(self, ref: SpaceRef, claimed: SceneObject) -> bool:
        """Сверить со сценой подтверждённую извне версию объекта. ``False``: сцена расколота."""
        consistent = self._require_known(ref).attest(claimed)
        if not consistent:
            self._note(
                Level.CRITICAL, ref,
                f"{claimed.object_id.upper()} version {claimed.version} conflict"
                " / DEGRADED / Space ISOLATED",
            )  # fmt: skip
        return consistent

    async def restore(self, ref: SpaceRef, agreed: Mapping[str, str] | None = None) -> bool:
        """Сверить изолированную сцену, заново проверить разрешения и открыть её.

        ``agreed`` задаёт согласованное состояние спорных объектов. Если его нет хотя бы
        для одного, сверка невозможна и экземпляр закрывается. Без телеметрии
        проверять нечем, и сцена остаётся изолированной.
        """
        space = self._require_known(ref)
        if space.access is not Access.ISOLATED or ref in self._dark:
            return False
        agreed = agreed or {}
        if space.conflicts - agreed.keys():
            self._note(Level.ERROR, ref, "Reconciliation impossible")
            self._directory.close(ref)
            return False
        for object_id in sorted(space.conflicts):
            space.reconcile(object_id, agreed[object_id])
        await self._coordinator.recheck(ref)
        # Пока шёл опрос, сцена могла разрушиться, расколоться снова или замолчать.
        if space.access is not Access.ISOLATED or space.conflicts or ref in self._dark:
            return False
        space.reopen()
        self._note(INFO, ref, "State reconciled / INTACT / Space OPEN")
        return True

    def card(self, ref: SpaceRef) -> str:
        """Карточка экземпляра для ведущего: что есть на самом деле и что видно снаружи."""
        space = self._require_known(ref)
        rows = {
            "ACCESS": space.access,
            "INTEGRITY": space.integrity,
            "OBSERVED INTEGRITY": self.observed(ref) or "UNKNOWN",
            "CONFLICTS": ", ".join(sorted(space.conflicts)).upper() or "NONE",
            "PRESENT": ", ".join(sorted(space.members)).upper() or "NONE",
            "CONTEXT REVIEW": self._coordinator.review(ref),
        }
        return "\n".join([
            f"NULL SPACE / {ref.space_id} / GENERATION {ref.generation}",
            *(f"{label + ':':26}{value}" for label, value in rows.items()),
        ])

    # --- внешний журнал ---

    def remark(self, ref: SpaceRef, message: str, session_id: str | None = None, *,
               level: Level | None = None) -> None:
        """Записать то, что видно только снаружи. Участники этого не узнают."""
        self._note(INFO if level is None else level, ref, message, session_id)

    def records(self, ref: SpaceRef) -> tuple[Record, ...]:
        """Записи об этом экземпляре по порядку."""
        return tuple(r for r in self._records if r.space == ref)

    def render(self, ref: SpaceRef) -> str:
        """Внешний журнал экземпляра целиком, с заголовком."""
        listed = self.records(ref)
        sessions = sorted({r.session_id for r in listed if r.session_id})
        title = " / ".join(p for p in ("SUPERVISOR", " + ".join(sessions), str(ref)) if p)
        return "\n".join([title, *map(str, listed)])

    def _entry(self, journal: Journal, entry: Entry) -> None:
        if journal is not self._coordinator.journal:
            return
        match entry:
            case Admitted(act, _):
                self._note(INFO, act.space, "admitted", act=act.key)
            case Imposed(grant):
                terms = journal.grants[grant].terms
                self._note(
                    Level.CRITICAL, terms.space,
                    f"SIMULATOR ONLY / {grant.grant_id} / {terms.level} IMPOSED / NO CONSENT",
                    grant.session_id,
                )  # fmt: skip
            case IncidentRaised(session_id, incident):
                if grants := journal.session(session_id):
                    self._note(Level.WARN, grants[0].terms.space, f"Incident / {incident}", session_id)
            case Withdrawn(key):
                self._note(INFO, journal.acts[key].act.space, "withdrawn", act=key)
            case Received(key, receipt):
                level = Level.WARN if receipt.status is ReceiptStatus.UNKNOWN else INFO
                self._note(
                    level, journal.acts[key].act.space, f"/ {receipt.by.upper()} / {receipt.status}", act=key
                )
            case SessionDraining(session_id, _):
                space = journal.session(session_id)[0].terms.space
                self._note(INFO, space, "Session draining / New acts blocked", session_id)
            case SessionClosed(session_id):
                space = journal.session(session_id)[0].terms.space
                self._note(INFO, space, "Transport closed", session_id)

    def _space_closed(self, space: NullSpace) -> None:
        if space.integrity is not Integrity.COLLAPSED:
            self._note(INFO, space.ref, f"Space CLOSED / {space.integrity}")

    def _note(
        self, level: str, ref: SpaceRef, message: str,
        session_id: str | None = None, *, act: ActKey | None = None,
    ) -> None:  # fmt: skip
        self._records.append(Record(
            len(self._records) + 1, self._time.now, str(level), ref, message,
            act.session_id if act else session_id, act.act_id if act else None,
        ))  # fmt: skip

    def _require_known(self, ref: SpaceRef) -> NullSpace:
        space = self._directory.recall(ref)
        if space is None:
            raise LookupError(f"{ref}: такого экземпляра не было")
        return space
