"""Завеса: предел понимания, принудительная попытка и раскрытие (референс, §7)."""

from __future__ import annotations

import asyncio

from kenosis.errors import QualiaDenied, SpaceClosed
from kenosis.parokhet import apophasis
from kenosis.qualia.terms import ActKey
from kenosis.scenarios.protocol import COLD, OCEAN, cast, ocean
from kenosis.scenarios.registry import scenario
from kenosis.stage import Stage
from kenosis.space import NullSpace
from kenosis.world import World


def _state(stage: Stage, world: World, space: NullSpace) -> None:
    observed = world.supervisor.observed(space.ref) or "UNKNOWN"
    stage.note(
        f"{space.ref}: доступ {space.access}, снаружи видно {observed},"
        f" остаток {world.coordinator.review(space.ref)}."
    )


@scenario("veil", "Завеса: попытка, раскрытие и новый океан (§7)")
async def veil(stage: Stage) -> None:
    world = World()
    gabriel, _, lucifer, _ = cast(world, "GABRIEL", "PROVIDENCE", "LUCIFER", "METATRON")
    world.subject("JOAO")
    space, home = ocean(world), world.directory.open("HOME")
    world.enter(space, "GABRIEL", "PROVIDENCE", "LUCIFER", "METATRON")
    world.enter(home, "JOAO")
    gabriel.hold(COLD, 0.8)
    lucifer.hold(COLD, 0.6)
    a, b = await asyncio.gather(
        world.open(world.terms(space, "GABRIEL", ["GABRIEL", "PROVIDENCE"], COLD,
                               session_id="TEST-A", max_acts=2, lifetime_ms=60_000)),
        world.open(world.terms(space, "LUCIFER", ["LUCIFER", "METATRON"], COLD,
                               session_id="TEST-B", max_acts=2, lifetime_ms=60_000)),
    )  # fmt: skip

    stage.scene("Предел понимания")
    stage.note(f"Габриэл объясняет свой Ковчег. Ответ Завесы: {apophasis(gabriel.subject.ark.explain)}.")
    _state(stage, world, space)

    stage.scene("Принудительная попытка: Завеса выдержала")
    await world.supervisor.force_attempt(space.ref, "TEST-A")
    try:
        await world.coordinator.share(a, "A-1", COLD)
    except QualiaDenied as denied:
        stage.note(f"Сеанс TEST-A: {denied}.")
    record = await world.coordinator.share(b, "B-1", COLD)
    stage.note(f"Сеанс TEST-B в том же океане продолжается: {record.outcome}.")
    _state(stage, world, space)

    stage.scene("ALETHEIA во время акта")
    world.supervisor.aletheia(space.ref, after_ms=500)
    record = await world.coordinator.share(b, "B-2", COLD)
    stage.note(f"Акт B-2: {record.outcome}. Повторять его нельзя.")
    try:
        space.say("GABRIEL", "Ты ещё видишь движение?")
    except SpaceClosed as closed:
        stage.note(f"Последняя реплика не прозвучала: {closed}.")
    _state(stage, world, space)
    home.say("JOAO", "Здесь всё по-прежнему.")
    _state(stage, world, home)

    stage.scene("После разрыва")
    outcome = await world.coordinator.query(ActKey("TEST-B", space.ref.generation, "B-2"))
    stage.note(f"Поздние квитанции уточнили старый акт: {outcome}. Ощущение не повторялось.")
    again = world.directory.open(OCEAN)
    world.enter(again, "LUCIFER", "METATRON")
    try:
        await world.coordinator.carry_out(world.coordinator.admit(b, "B-3", COLD).act.key)
    except QualiaDenied as denied:
        stage.note(f"Прежний договор в {again.ref}: {denied}.")

    stage.scene("Журнал ведущего")
    for line in world.supervisor.render(space.ref).splitlines():
        stage.note(line)
