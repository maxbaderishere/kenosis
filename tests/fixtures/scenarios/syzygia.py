"""QLP-001173 / SYZYGIA: четверо держат одну мысль (§7)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace

import numpy as np

from kenosis.errors import QualiaDenied
from kenosis.qualia.audit import Evidence, still_possible
from kenosis.qualia.coordinator import FLN_04
from kenosis.qualia.incidents import Incident
from kenosis.qualia.koinonia import Koinonia, Mind, Moment, take_part
from kenosis.qualia.terms import GrantKey, QLevel
from kenosis.registry import review
from fixtures.scenarios.registry import scenario
from kenosis.stage import Stage
from kenosis.space import NullSpace
from kenosis.world import World

THOUGHT = "attention.thought"
# Кто что удерживает в общей мысли и в каком темпе думает, мс.
FOUR = {
    "ENOCH": ("прошлое", 40),
    "PROVIDENCE": ("настоящее", 20),
    "LUCIFER": ("возможное", 15),
    "METATRON": ("для кого это важно", 70),
}
AUDIBLE = 0.1  # ниже этого уровня поле считается затихшим


@dataclass(slots=True)
class Meeting:
    world: World
    space: NullSpace
    grant: GrantKey
    thought: Koinonia
    crossed: Moment | None = None  # первый момент, где авторство стало неразличимо
    refusal: str = ""  # ответ координатора на попытку нового акта в этот момент


async def think_together(self_attention: float, seed: int = 0) -> Meeting:
    """Провести встречу Q-4 на четверых и дать каждому выйти самостоятельно."""
    world = World(runtime=FLN_04)
    space = world.directory.open("FLN-04/ROOM", first_generation=12)
    adapters = {who: world.subject(who) for who in FOUR}
    world.enter(space, *FOUR)
    terms = world.terms(
        space, "ENOCH", FOUR, THOUGHT, level=QLevel.EMPATHIC,
        session_id="QLP-001173", lifetime_ms=600_000, max_acts=5,
    )  # fmt: skip
    grant = await world.open(terms)
    adapters["ENOCH"].hold(THOUGHT, 0.8, duration_ms=60_000)
    await world.coordinator.gather_ready(grant)
    act = world.coordinator.admit(grant, "A-1", THOUGHT)

    thought = Koinonia(list(FOUR), world.time, seed=seed)
    meeting = Meeting(world, space, grant, thought)
    rng = np.random.default_rng(seed + 100)
    minds = [
        Mind(who, rng.normal(size=16) * 0.35, world.time,
             self_attention=self_attention, tempo_ms=tempo)
        for who, (_, tempo) in FOUR.items()
    ]  # fmt: skip

    async def watch_authorship() -> None:
        moment = thought.present
        while moment.separable:
            moment = await thought.next_moment(moment.index)
        meeting.crossed = moment
        world.coordinator.report("QLP-001173", Incident.EGO_DISSOLUTION)
        await world.coordinator.gather_ready(grant)
        try:
            world.coordinator.admit(grant, "A-2", THOUGHT)
        except QualiaDenied as denied:
            meeting.refusal = str(denied)

    async def leave_when_ready(who: str, after_ms: int) -> None:
        await world.time.sleep(after_ms)
        thought.leave(who)
        await world.coordinator.leave(space.ref, who)

    # Поле, четверо участников, наблюдатель и сам акт живут одновременно.
    field = asyncio.create_task(thought.live())
    watch = asyncio.create_task(watch_authorship())
    async with asyncio.TaskGroup() as together:
        together.create_task(world.coordinator.carry_out(act.act.key))
        for mind in minds:
            together.create_task(take_part(thought, mind.who, mind.respond))
        for i, who in enumerate(FOUR):
            together.create_task(leave_when_ready(who, 4_000 + 30 * i))
    watch.cancel()
    await world.time.sleep(20_000)
    field.cancel()
    return meeting


@scenario("syzygia", "SYZYGIA: Q-4, Q-5 и тот, кто остался (§7; §9, случай 3)")
async def syzygia(stage: Stage) -> None:
    stage.scene("Обычный Q-4: мысль о предмете")
    calm = await think_together(self_attention=0.0)
    stage.note(f"Авторство различимо всё время: {calm.crossed is None}.")
    stage.note(f"Через 20 секунд после ухода всех сила поля {calm.thought.present.intensity:.3f}. Мысль погасла.")

    stage.scene("Мысль о самом акте, которым её удерживают")
    met = await think_together(self_attention=2.0)
    world, space = met.world, met.space
    assert met.crossed is not None
    stage.note(f"Момент {met.crossed.index}: доли вкладов в каждой нити")
    stage.rows([("", *FOUR), *(
        (who, *(f"{met.crossed.authorship[who][other]:.2f}" for other in FOUR)) for who in FOUR
    )])  # fmt: skip
    stage.note("Уже нельзя надёжно сказать, кто продолжает мысль. Диагноз Q-5, код QX-003.")
    stage.note(f"Попытка нового совместного акта: {met.refusal}.")
    stage.note(f"Вышли все четверо, на связи {world.registry.connected(space.ref)}.")
    left = met.thought.present.intensity
    stage.note(f"Через 20 секунд сила поля {left:.2f}. Его никто не удерживает, но оно не гаснет.")

    ref = space.ref
    if left > AUDIBLE:
        world.registry.observe_context(ref, "context/KOINONIA", responds=False)
        world.coordinator.report("QLP-001173", Incident.ORPHANED_CONSCIOUSNESS)
    stage.note(f"QX-013. Контекст без владельца, решение: {world.coordinator.review(ref)}.")

    stage.scene("Повторный контакт (реплика взята из досье)")
    gabriel = "GABRIEL"
    world.subject(gabriel)
    world.enter(space, gabriel)
    await world.coordinator.leave(ref, gabriel)
    departures = {e.actor: e.index for e in space.events if e.event_id.startswith("LEAVE")}
    world.enter(space, gabriel)
    stage.say("EHYEH", "Я думал, ты тоже ушёл.")
    refers_to = departures[gabriel]
    evidence = Evidence(
        duplicate_record=False,
        follows_later_events=refers_to > max(departures[who] for who in FOUR),
    )
    world.registry.observe_context(ref, "context/KOINONIA", responds=True)
    stage.note("Ответ опирается на уход Габриэла, который случился после ухода четверых.")
    stage.note(f"Ещё не исключено: {'; '.join(sorted(still_possible(evidence)))}.")
    stage.note(f"Решение: {world.coordinator.review(ref)}.")
    snapshot = world.registry.snapshot(ref, pending_acts=0, session_open=False)
    lagging = replace(snapshot, generation=ref.generation - 1)
    stage.note(f"Реестр отстал на поколение: {review(lagging, world.registry.version(ref))}.")
    stage.note("Устойчивое поле — свойство модели. Чьё-то «Я» оно не доказывает.")
