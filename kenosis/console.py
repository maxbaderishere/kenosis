"""Живая консоль: вы Габриэл, Провиденс рядом и не ждёт вашего хода.

Работает в настоящем времени. Пока вы печатаете, она смотрит на воду, отвечает на
то, что увидела, и может заговорить первой. Её реплики заданы правилами и описью
SEAL. Языковой модели за ними нет.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from kenosis.errors import QualiaDenied
from kenosis.learning.sensations import SENSATIONS
from kenosis.learning.sensorium import learned_sensoria
from kenosis.null_journal import NullJournal
from kenosis.providence.core import Providence
from kenosis.providence.inferno import Inferno, lust_guard
from kenosis.qualia.journal import ActRecord
from kenosis.qualia.terms import GrantKey, Mode, Terms
from kenosis.space import Presence
from kenosis.stage import Stage
from kenosis.terminal import Ask, keyboard
from kenosis.world import World

G, P = "GABRIEL", "PROVIDENCE"
HELP = """  коснуться            опустить руку в воду (увидят все, почувствуете только вы)
  разделить <что>      SYNAPSIS: одно ощущение на двоих
  передать <что>       реконструкция: у неё возникнет своё
  отозвать             отозвать согласие, даже посреди акта
  журнал               карточка сеанса, лента событий и сводка узла
  помнит               что осталось в её памяти
  обрыв                терять её квитанции (повторите, чтобы восстановить)
  уйти                 выйти из океана
  Любой другой текст — просто речь. Ощущения: """ + ", ".join(SENSATIONS)

class Shore:
    """Встреча на берегу: команды Габриэла и независимо живущая Провиденс."""

    def __init__(self, stage: Stage, *, idle_ms: int = 25_000) -> None:
        self.world = World(guards=[lust_guard])
        self._stage = stage
        self._idle_ms = idle_ms
        sensoria = learned_sensoria()
        self.gabriel = self.world.subject(G, sensorium=sensoria[G])
        self.her = self.world.subject(
            P, tempo=2.5, sensorium=sensoria[P], deliberation_ms=700, policy=self._she_agrees
        )
        self.providence = Providence(self.her.subject, Inferno())
        self.space = self.world.directory.open("FLN-04/OCEAN", first_generation=12)
        self.space.put("water", "гладь")
        self.log = NullJournal(self.world, self.space, "DEMO-042", G)
        self._view = self.world.enter(self.space, G, P)[1]
        self._count = 0
        self._grant: GrantKey | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self._to_tell = list(self.providence.seal.kept_for(G)) + [self.providence.seal["SEAL-001"]]
        self._commands: dict[str, Callable[[str], None]] = {
            "коснуться": lambda _: self._touch(),
            "разделить": lambda what: self._start(self._offer(what, Mode.SYNAPSIS)),
            "передать": lambda what: self._start(self._offer(what, Mode.RECONSTRUCTION)),
            "отозвать": lambda _: self._start(self._revoke()),
            "журнал": lambda _: self._show_journal(),
            "помнит": lambda _: self._show_memory(),
            "обрыв": lambda _: self._toggle_loss(),
            "помощь": lambda _: self._stage.note("\n" + HELP),
        }

    async def meet(self, ask: Ask) -> None:
        self._stage.offer((*self._commands, *(f"разделить {name}" for name in SENSATIONS),
                           *(f"передать {name}" for name in SENSATIONS), "уйти"))
        # Габриэл внутри сцены: ему видно только то, что доступно снаружи по телеметрии.
        seen = self.world.supervisor.observed(self.space.ref) or "UNKNOWN"
        self._stage.status(f"◈ {self.space.ref}. Доступ: {self.space.access}. Снаружи видно: {seen}.")
        self._start(self._she_watches(self._view))
        self._start(self._she_speaks_first())
        while (line := await ask()) is not None:
            word, _, rest = line.strip().partition(" ")
            if word.lower() in ("уйти", "выход"):
                break
            if command := self._commands.get(word.lower()):
                command(rest.strip().lower())
            elif line.strip():
                self._start(self._she_answers(line))
        await self.world.coordinator.leave(self.space.ref, G)
        await asyncio.sleep(0)
        for task in self._tasks:
            task.cancel()
        self._stage.note(f"Вы вышли. Пространство: {self.world.coordinator.review(self.space.ref)}.")
        self._stage.note("\n" + self.log.panel())

    # --- её собственная жизнь ---

    def _she_agrees(self, terms: Terms) -> bool:
        """Боль она делить отказывается: у Провиденс есть право на «нет»."""
        return not any(channel.startswith("pain") for channel in terms.scope)

    async def _she_watches(self, view: Presence) -> None:
        touches = 0
        async for event in view:
            if event.actor == G and event.event_id.startswith("water"):
                touches += 1
                await self.world.time.sleep(900)
                self._stage.say(P, "Я вижу круги. Какой она тебе показалась?" if touches == 1
                                else "Снова круги.")  # fmt: skip

    async def _she_speaks_first(self) -> None:
        for entry in self._to_tell:
            await self.world.time.sleep(self._idle_ms)
            self._stage.say(P, f"Я вспомнила. {entry.note}")

    async def _she_answers(self, line: str) -> None:
        await self.world.time.sleep(600)
        entry = self.providence.seal.about(line)
        if entry is None:
            self._stage.say(P, "Я слышу тебя. В том, что я помню, этого нет.")
            return
        self._stage.say(P, entry.note)
        if entry.unknown:
            self._stage.note(f"[{entry.seal_id}: {entry.unknown} — неизвестно]")

    # --- команды Габриэла ---

    def _touch(self) -> None:
        self.gabriel.feel(SENSATIONS["холод"], 0.8)
        seen = self.space.look(G, "water")
        self.space.change(G, "water", seen.version, "круги", "Габриэл касается воды")
        self._stage.note("Вода холодная. Это знаете только вы.")

    async def _offer(self, what: str, mode: Mode) -> None:
        channel = SENSATIONS.get(what or "холод")
        if channel is None:
            self._stage.log("WARN", f"Такого ощущения здесь нет. Есть: {', '.join(SENSATIONS)}.")
            return
        self._count += 1
        number = self._count
        coordinator = self.world.coordinator
        terms = self.world.terms(
            self.space, G, [G, P], channel, mode=mode, grant_id=f"G-{number}",
            session_id=self.log.session,
        )
        self._grant = terms.key
        origin = {}
        if mode is Mode.RECONSTRUCTION:
            origin["parent"] = self.gabriel.feel(channel, 0.8, 4_000)
        else:
            self.gabriel.hold(channel, 0.8, 4_000)
        try:
            await self.world.open(terms)
            if ended := coordinator.journal.grants[terms.key].ended:
                self._stage.log("INFO", f"Договора нет: {ended}.")
                return
            self._stage.note("Она согласилась. Акт длится 4 секунды, его можно прервать: отозвать")
            record = await coordinator.share(terms.key, f"A-{number}", channel, **origin)
        except QualiaDenied as denied:
            self._stage.log(denied.level, f"QUALIA: {denied}.")
            return
        self._after(record)

    def _after(self, record: ActRecord) -> None:
        self.log.finished(record)
        self._stage.audit(record)
        memory = next((m for m in self.her.subject.biography if m.act == record.act.key), None)
        if memory is not None:
            name = next((n for n, c in SENSATIONS.items() if c == memory.recognised), "что-то иное")
            self._stage.say(P, f"Это {name}. Я запомню, что он был твоим.")

    async def _revoke(self) -> None:
        if self._grant is None:
            self._stage.note("Отзывать пока нечего.")
            return
        await self.world.coordinator.revoke(self._grant, G)
        self._stage.note("Согласие отозвано. То, что уже прожито, останется прожитым.")

    def _show_journal(self) -> None:
        self._stage.note("\n" + self.log.render())

    def _show_memory(self) -> None:
        self._stage.note(f"Воспоминаний об этой встрече: {len(self.her.subject.biography)}")
        for m in self.her.subject.biography:
            self._stage.note(f"{m.recognised}, сила {m.intensity:.2f}, источник {m.source}, автор {m.author}")

    def _toggle_loss(self) -> None:
        link = self.world.links[P]
        link.lose_receipts = not link.lose_receipts
        if link.lose_receipts:
            self._stage.log("WARN", "Её квитанции теряются.")
        else:
            self._stage.log("INFO", "Связь восстановлена.")

    def _start(self, work: Awaitable[None]) -> None:
        """Запустить, не задерживая ни Габриэла, ни Провиденс."""
        task = asyncio.ensure_future(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


async def converse(ask: Ask = keyboard, stage: Stage | None = None) -> None:
    stage = stage or Stage()
    shore = Shore(stage)
    stage.scene("Белый океан")
    stage.note("Провиденс стоит у воды. Вы Габриэл.\n" + HELP)
    await shore.meet(ask)
