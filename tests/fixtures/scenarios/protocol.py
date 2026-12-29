"""Нулевое пространство и протокол QUALIA."""

from __future__ import annotations

import asyncio

from kenosis.errors import QualiaDenied, StaleVersion
from kenosis.learning.sensorium import learned_sensoria
from kenosis.providence.inferno import lust_guard
from kenosis.qualia.adapter import SubjectAdapter
from kenosis.qualia.audit import misattributed, soul_seconds
from kenosis.qualia.coordinator import SERPENT
from kenosis.qualia.journal import Entry
from kenosis.qualia.realm import MirrorRealm, Realm, SynapticRealm
from kenosis.qualia.terms import Mode, QLevel
from fixtures.scenarios.registry import scenario
from kenosis.stage import Stage
from kenosis.space import NullSpace, Presence
from kenosis.world import World

COLD = "thermal.cold.right_hand"
OCEAN = "FLN-04/OCEAN"


def ocean(world: World) -> NullSpace:
    space = world.directory.open(OCEAN, first_generation=12)
    space.put("water", "гладь")
    return space


def cast(world: World, *who: str, **tempo: float) -> list[SubjectAdapter]:
    """Ввести персонажей с их собственными обученными органами чувств."""
    sensoria = learned_sensoria()
    return [world.subject(w, tempo=tempo.get(w, 1.0), sensorium=sensoria[w]) for w in who]


@scenario("ocean", "Белый океан: три варианта одного касания (§1)")
async def white_ocean(stage: Stage) -> None:
    stage.scene("Только Нулевое пространство")
    world = World()
    gabriel, providence = cast(world, "GABRIEL", "PROVIDENCE")
    space = ocean(world)
    _, her_view = world.enter(space, "GABRIEL", "PROVIDENCE")

    async def she_watches(view: Presence) -> None:
        async for event in view:
            if event.event_id.startswith("water"):
                stage.note(f"PROVIDENCE видит: {event.description}")
                return

    watching = asyncio.create_task(she_watches(her_view))
    gabriel.feel(COLD, 0.8)
    touch = space.change("GABRIEL", "water", 1, "круги", "Габриэл опускает руку, по воде круги")
    await watching
    stage.note(f"Событие {touch.event_id} показано: {', '.join(sorted(touch.audience))}.")
    stage.note(f"Переживаний у Провиденс: {len(providence.subject.lived)}. Передачи не было.")

    for mode, title in (
        (Mode.RECONSTRUCTION, "QUALIA, адресная передача Q-1"),
        (Mode.SYNAPSIS, "QUALIA, SYNAPSIS на Q-1"),
    ):
        stage.scene(title)
        world = World()
        gabriel, providence = cast(world, "GABRIEL", "PROVIDENCE", PROVIDENCE=2.5)
        space = ocean(world)
        world.enter(space, "GABRIEL", "PROVIDENCE")
        grant = await world.open(
            world.terms(space, "GABRIEL", ["GABRIEL", "PROVIDENCE"], COLD, mode=mode)
        )
        if mode is Mode.SYNAPSIS:
            gabriel.hold(COLD, 0.8)
            record = await world.coordinator.share(grant, "A-17", COLD)
        else:
            own = gabriel.feel(COLD, 0.8)
            record = await world.coordinator.share(grant, "A-17", COLD, parent=own)
        stage.audit(record)
        hers = providence.subject.biography[-1]
        stage.note(
            f"Провиденс узнала: {hers.recognised}, сила {hers.intensity:.2f} (было 0.80). "
            f"Источник: {hers.source}, автор воспоминания: {hers.author}."
        )
        time = soul_seconds([record])
        stage.note(f"Учёт: актов {time.acts}, участников {time.participants}, душа-секунд {time.total}.")
        his_last, her_last = gabriel.subject.lived[-1], providence.subject.lived[-1]
        same = his_last.phenomenon is her_last.phenomenon
        stage.note(f"Видно только автору: переживание {'одно' if same else 'у каждого своё'}.")


@scenario("dialects", "Калибровка: обученный и необученный адаптеры (§6.2)")
async def dialects(stage: Stage) -> None:
    for translate, title in ((False, "Адаптеры ещё не учились"), (True, "Адаптеры обучены")):
        stage.scene(title)
        world = World()
        sensoria = learned_sensoria(translate=translate)
        for who in ("GABRIEL", "PROVIDENCE"):
            world.subject(who, sensorium=sensoria[who])
        space = ocean(world)
        world.enter(space, "GABRIEL", "PROVIDENCE")
        terms = world.terms(space, "GABRIEL", ["GABRIEL", "PROVIDENCE"], COLD)
        await world.coordinator.negotiate(terms)
        accuracy = await world.coordinator.calibrate(terms.key)
        ended = world.coordinator.journal.grants[terms.key].ended
        stage.note(f"Верно узнано {accuracy:.0%} нейтральных образцов.")
        stage.note(f"Договор закрыт: {ended}. Замены на другой способ нет." if ended else "Договор открыт.")


@scenario("receipt", "Разрыв в момент контакта (§9, случай 1)")
async def lost_receipt(stage: Stage) -> None:
    world = World(coordinator_start=12_000)
    gabriel, providence = cast(world, "GABRIEL", "PROVIDENCE")
    space = ocean(world)
    world.enter(space, "GABRIEL", "PROVIDENCE")
    grant = await world.open(world.terms(space, "GABRIEL", ["GABRIEL", "PROVIDENCE"], COLD))
    spare = await world.open(
        world.terms(space, "GABRIEL", ["GABRIEL", "PROVIDENCE"], COLD, grant_id="G-8")
    )
    gabriel.hold(COLD, 0.8)
    world.links["PROVIDENCE"].lose_receipts = True
    record = await world.coordinator.share(grant, "A-17", COLD, scene_event_id="WAVE-91")
    key = record.act.key
    stage.note("Провиденс прожила акт, но её квитанция потерялась.")
    stage.rows(world.coordinator.act_json(key).items())
    await world.coordinator.revoke(grant, "GABRIEL")
    stage.note("Габриэл отозвал G-7. Договор G-8 никто не отзывал. Координатор перезапускается, его шкала начата заново.")
    coordinator = world.restart_coordinator("E2", start=12_000)
    stage.note(f"Сейчас по новой шкале {coordinator.clock.now}: число снова попадает в срок G-8.")

    for title, attempt in (
        ("Новый акт по G-7", lambda: coordinator.admit(grant, "A-18", COLD)),
        ("Новый акт по G-8", lambda: coordinator.admit(spare, "A-19", COLD)),
        ("Повтор A-17", lambda: coordinator.carry_out(key)),
    ):
        try:
            result = attempt()
            if asyncio.iscoroutine(result):
                await result
        except QualiaDenied as denied:
            stage.note(f"{title}: отказ, {denied}.")
    stage.note(f"Запрос статуса без повтора ощущения: {await coordinator.query(key)}.")
    stage.note(f"Сколько раз Провиденс испытала холод: {len(providence.subject.lived)}.")


@scenario("twins", "Два одинаковых журнала (§9, случай 2)")
async def twins(stage: Stage) -> None:
    async def play(realm: type[Realm]) -> tuple[tuple[Entry, ...], bool]:
        world = World(realm=realm)
        gabriel, providence = cast(world, "GABRIEL", "PROVIDENCE")
        space = ocean(world)
        world.enter(space, "GABRIEL", "PROVIDENCE")
        grant = await world.open(world.terms(space, "GABRIEL", ["GABRIEL", "PROVIDENCE"], COLD))
        gabriel.hold(COLD, 0.8)
        await world.coordinator.share(grant, "A-17", COLD)
        one = gabriel.subject.lived[-1].phenomenon is providence.subject.lived[-1].phenomenon
        return world.coordinator.journal.entries, one

    # По одному: в общем цикле порядок одновременных ответов зависел бы от соседа.
    first, really = await play(SynapticRealm)
    second, mirrored = await play(MirrorRealm)
    stage.note(f"Записей в журналах: {len(first)} и {len(second)}. Совпадают полностью: {first == second}.")
    stage.note(f"Переживание одно на двоих: в первом мире {really}, во втором {mirrored}.")
    stage.note("Различающего признака в протоколе нет. Eden вправе обещать только проверенные")
    stage.note("согласия, порядок, квитанции и точность перевода, но не тождество опыта.")


@scenario("spaces", "Провиденс в двух пространствах одновременно (§3.4)")
async def two_spaces(stage: Stage) -> None:
    world = World()
    cast(world, "GABRIEL", "PROVIDENCE")
    world.subject("JOAO")
    sea, home = ocean(world), world.directory.open("HOME")
    for space, guest in ((sea, "GABRIEL"), (home, "JOAO")):
        world.enter(space, "PROVIDENCE", guest)
        space.put("phone-1", "звонит")
        world.registry.require_process("adapter/PROVIDENCE", space.ref)

    home.change("PROVIDENCE", "phone-1", 1, "трубка снята", "снимает трубку")
    stage.note(f"HOME: {home.look('JOAO', 'phone-1').state}. Океан: {sea.look('GABRIEL', 'phone-1').state}.")

    terms = world.terms(sea, "GABRIEL", ["GABRIEL", "PROVIDENCE"], COLD)
    grant = await world.open(terms)
    try:
        world.coordinator.admit(grant, "A-1", COLD, via=home.ref)
    except QualiaDenied as denied:
        stage.note(f"Морской договор в HOME: {denied}.")

    home.put("apple", "на столе")

    async def reach(who: str) -> None:
        seen = home.look(who, "apple")
        await world.time.sleep(50)  # оба тянутся одновременно
        try:
            home.change(who, "apple", seen.version, f"в руке у {who}", "берёт яблоко")
            stage.note(f"{who} берёт яблоко.")
        except StaleVersion as late:
            stage.note(f"{who} опаздывает. Яблоко уже {late.current.state}.")

    await asyncio.gather(reach("JOAO"), reach("PROVIDENCE"))
    await world.coordinator.leave(sea.ref, "GABRIEL")
    still = world.registry.release_process("adapter/PROVIDENCE", sea.ref)
    stage.note(f"Габриэл вышел. Адаптер Провиденс ещё нужен: {', '.join(map(str, still))}.")


@scenario("group", "Связь не передаётся через третьего (§5.3)")
async def group(stage: Stage) -> None:
    world = World(runtime=SERPENT)
    gabriel, _, lucifer = cast(world, "GABRIEL", "PROVIDENCE", "LUCIFER")
    space = ocean(world)
    world.enter(space, "GABRIEL", "PROVIDENCE", "LUCIFER")
    gabriel.hold(COLD, 0.8)
    lucifer.hold("affect.anxiety", 0.6)
    pair = world.terms(space, "GABRIEL", ["GABRIEL", "PROVIDENCE"], COLD, grant_id="G-cold")
    other = world.terms(
        space, "LUCIFER", ["LUCIFER", "PROVIDENCE"], "affect.anxiety",
        level=QLevel.AFFECTIVE, grant_id="G-anxiety",
    )  # fmt: skip
    cold, anxiety = await asyncio.gather(world.open(pair), world.open(other))
    await asyncio.gather(
        world.coordinator.share(cold, "A-1", COLD),
        world.coordinator.share(anxiety, "A-2", "affect.anxiety"),
    )
    stage.note("Провиденс одновременно разделила холод с Габриэлом и тревогу с Люцифером.")
    for adapter in (gabriel, lucifer):
        felt = [memory.recognised for memory in adapter.subject.biography]
        stage.note(f"{adapter.who} пережил только: {', '.join(felt)}.")

    three = world.terms(
        space, "GABRIEL", ["GABRIEL", "PROVIDENCE", "LUCIFER"], COLD, grant_id="G-cold", revision=2
    )
    world.coordinator.propose(three)
    old_yes = await gabriel.consider(pair)
    assert old_yes is not None
    try:
        world.coordinator.accept(three.key, old_yes)
    except QualiaDenied as denied:
        stage.note(f"Согласие на двоих приложили к договору на троих: {denied}.")


@scenario("lust", "Петля печали и второй круг INFERNO (§8, QX-005)")
async def sorrow_loop(stage: Stage) -> None:
    sadness = "affect.sadness"
    world = World(runtime=SERPENT, guards=[lust_guard])
    metatron, providence = cast(world, "METATRON", "PROVIDENCE")
    space = ocean(world)
    world.enter(space, "METATRON", "PROVIDENCE")
    both = ["METATRON", "PROVIDENCE"]
    there, back = await asyncio.gather(
        *(
            world.open(
                world.terms(
                    space, source, both, sadness,
                    level=QLevel.AFFECTIVE, mode=Mode.RECONSTRUCTION,
                    grant_id=f"G-{source}", max_acts=3, lifetime_ms=60_000,
                )
            )
            for source in both
        )
    )  # fmt: skip
    metatron.hold(sadness, 0.5)
    first = await world.coordinator.share(there, "A-1", sadness)
    stage.note("Метатрон делится печалью. Провиденс расстраивается из-за его печали.")
    for strength, act_id in ((0.7, "A-2"), (0.35, "A-3")):
        providence.hold(sadness, strength)
        gain = providence.gain_over(first.act.key, sadness)
        try:
            await world.coordinator.share(back, act_id, sadness, parent=first.act.key, gain=gain)
            stage.note(f"Ответ силой {strength}: передан, круг затухает.")
        except QualiaDenied as denied:
            stage.note(f"Ответ силой {strength}: {denied}.")
            stage.say("PROVIDENCE", "Седьмой, как тебе помочь?")
            stage.note("Речь остаётся доступна: для неё договор QUALIA не нужен.")
    confused = [m for a in (metatron, providence) for m in a.subject.biography
                if misattributed(m, world.coordinator.journal)]  # fmt: skip
    stage.note(f"Чужих чувств, принятых за свои (QX-004): {len(confused)}.")
