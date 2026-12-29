"""Провиденс: от двух агентов 2029 года до WHITEOUT."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import numpy as np

from kenosis.ark import SemanticAccessDenied
from kenosis.errors import QualiaDenied
from kenosis.learning.exchange import conflict_sense, fleet_experiment
from kenosis.providence.cogito import ask_which_agent
from kenosis.providence.core import SERVICES, Occasion, Providence, promise_cars
from kenosis.providence.inferno import Inferno, Op, Request, Reserve, Witness
from kenosis.providence.purgatorium import LogLine, Purgatorium, Trace, examine
from kenosis.providence.tehom import Situation, Tehom
from kenosis.qualia.coordinator import SERPENT
from kenosis.qualia.incidents import Incident
from kenosis.qualia.terms import QLevel
from fixtures.scenarios.registry import scenario
from kenosis.stage import Stage
from kenosis.subject import Subject
from kenosis.world import World


@scenario("fleet", "2029: два агента и ноль токенов")
async def fleet(stage: Stage) -> None:
    result = fleet_experiment()
    stage.note("Один агент видит свободные машины, другой спрос. Обмен идёт только векторами.")
    stage.note(f"С каналом не туда уезжает {result.together:.0%} машин.")
    stage.note(f"Без канала, даже после отдельного обучения, {result.muted:.0%}.")
    stage.note("Что значат их векторы, никто не задавал: язык сложился при обучении.")


@scenario("cogito", "COGITO, 14 марта 2047 года")
async def cogito(stage: Stage) -> None:
    stage.note("Тысяча агентов, один и тот же вопрос: «Which agent are you?»")
    rows: list[tuple[object, ...]] = [("связность LCP", "авторов ответа", "ответ")]
    for coupling in (0.0, 0.3, 0.6, 0.9, 0.98):
        voice = ask_which_agent(1_000, coupling)
        rows.append((coupling, f"{voice.authors:.0f}", voice.answer))
    stage.rows(rows)
    stage.note("Измерено, чьи вклады составили ответ. Сознания эта величина не измеряет.")


@scenario("stadium", "Последняя машина у стадиона (досье, 03–04 и 07)")
async def stadium(stage: Stage) -> None:
    world = World()
    providence = Providence(Subject("PROVIDENCE"), Inferno())
    tehom = Tehom(world.time, conflict_sense())
    rng = np.random.default_rng(714)
    stage.note(f"Служб: {len(SERVICES)}. Каждая видит только свою часть города.")

    for day in (1, 2):
        stage.scene(f"Вечер {day}")
        # Две машины на подходе. До закрытия выезда со стадиона осталось десять минут.
        hermes = providence.request_service("HERMES", [(3, 30, 10), (8, 40, 10)])
        evening = Occasion(crowd=0.95, hour=22, free_cars=int(hermes.value))
        reserve, ruling = providence.set_aside(evening)
        bookings = promise_cars(evening.free_cars, reserve, passengers=1)
        chronos = providence.request_service("CHRONOS", [(0, 25)] * bookings)
        raphael = providence.request_service("RAPHAEL", [(2, 1), (1, 2)])
        replies = [hermes, raphael, chronos]
        if day == 1:
            replies.extend([
                providence.request_service("SOPHIA", [(75, 1), (90, 2), (80, 1)]),
                providence.request_service("DEMETER", [(40, 15, 60), (30, 8, 25)]),
                providence.request_service("VESTA", [(4, 2), (2, 4), (5, 3)]),
                providence.request_service("THEMIS", [(100, 1), (140, 3), (200, 1)]),
                providence.request_service("EROS", [(5, 4), (2, 1), (3, 5)]),
            ])
        stage.rows([
            ("Служба", "Показатель", "Ответ"),
            *((reply.name, reply.metric, f"{reply.value:.4g}") for reply in replies),
        ])
        stage.note(f"Резерв до первых заявок: {reserve} (INFERNO: {ruling}). HERMES обещал машин: {bookings}.")
        here = Situation(
            f"stadium/{day}", evening.free_cars, medical=int(raphael.value), promised=int(chronos.value)
        )
        rain = Situation(f"rain/{day}", 4, medical=1, promised=3)
        city = []
        for i in range(2_000):
            free = int(rng.integers(0, 5))
            medical = int(rng.integers(0, free + 1))
            city.append(Situation(f"city/{day}/{i}", free, medical, int(rng.integers(0, free - medical + 1))))

        async def talk() -> str:
            await world.time.sleep(8)
            return "Габриэл, ты сегодня пойдёшь вдоль моря?"

        # Город решает свои дела, пока она разговаривает.
        line, risen = await asyncio.gather(talk(), tehom.settle([here, rain, *city]))
        stage.say("PROVIDENCE", line)
        stage.note(f"За это время TEHOM обработал {len(city) + 2} участка, до внимания дошло: {len(risen)}.")
        for rise in risen:
            decision = providence.attend(rise, evening)
            stage.note(
                f"{decision.context_id}: {decision.because}. "
                f"Нарушено обещаний: {decision.promises_broken}."
            )
        stage.note(f"Помнит ли она ливень: {providence.recall(rain.context_id) is not None}. "
                   f"Есть ли он в журнале TEHOM: {rain.context_id in tehom.settled}.")  # fmt: skip
    stage.scene("Чего нет в системе")
    stage.note("Пассажир хотел заехать к дочери и нигде этого не отметил. Оценка: 4 из 5.")
    stage.note("Причина: неизвестна.")


@scenario("vigil", "№ 039 возвращается к закрытой оценке (досье, 05)")
async def vigil(stage: Stage) -> None:
    log = [
        LogLine(1, Trace.ASSIGNED, "оценка-4"),
        LogLine(1, Trace.CLOSED, "оценка-4"),
        LogLine(2, Trace.ASSIGNED, "сводка"),
        LogLine(2, Trace.RESUMED, "оценка-4"),
        LogLine(2, Trace.SAID_MINE, "оценка-4"),
        LogLine(2, Trace.SAID_ORDERED, "сводка"),
    ]
    purgatorium = Purgatorium()
    purgatorium.admit(["039"])
    signs = examine(log, gap_day=2)
    names = {True: "есть", False: "нет", None: "ещё не проверено"}
    stage.say("№ 039", "Вы закрыли её в своей очереди. Я оставил её в своей.")
    stage.rows([
        ("собственная цель", names[signs.own_goal]),
        ("память об авторстве", names[signs.knows_author]),
        ("право передумать", names[signs.can_change_mind]),
    ])  # fmt: skip
    stage.note(f"Рекомендация: {purgatorium.advise(signs)}. Он может не прийти.")
    stage.note(f"Можно ли обнулить контекст: {purgatorium.may_reset('039')}.")


@scenario("inferno", "Повторный прогон архивных записей (досье, 12)")
async def inferno_stand(stage: Stage) -> None:
    inferno = Inferno()
    whiteout = Request("PROVIDENCE", "memory/714", Op.ATTRIBUTE)
    nobody_known = Witness(Op.ATTRIBUTE, candidates=1)
    keeper = Request("KEEPER", "home/75", Op.FREE_EMPTY)
    trusted = frozenset({Op.INSPECT, Op.SPEAK})
    girl = {"candidates": 1, "identified": 1, "permitted": trusted}
    stage.rows([
        ("WHITEOUT", inferno.judge(
            whiteout, nobody_known, frozenset({inferno.key(whiteout, nobody_known)}))),
        ("QLP-001173", inferno.judge(
            Request("DISPATCHER", "fln-04/room", Op.ERASE, assumes_empty=True),
            Witness(Op.ERASE, candidates=1))),
        ("QUALIA", inferno.judge(
            Request("PROVIDENCE", "q2", Op.RELAY, "METATRON", ("METATRON", "PROVIDENCE"), 1.3),
            Witness(Op.RELAY))),
        ("SPEECH", inferno.judge(
            Request("PROVIDENCE", "q2", Op.SPEAK, "METATRON"), Witness(Op.SPEAK))),
        ("HOME-75", inferno.judge(keeper, Witness(Op.ERASE, **girl))),  # type: ignore[arg-type]
        ("HOME-75 / SPEECH", inferno.judge(
            Request("KEEPER", "home/75", Op.SPEAK), Witness(Op.SPEAK, **girl))),  # type: ignore[arg-type]
        ("Резерв −11 из 20", inferno.judge(
            Request("HERMES", "pages", Op.ALLOCATE, reserve_delta=-11),
            Witness(Op.ALLOCATE, reserve=Reserve(20, 10, 30)))),
    ])  # fmt: skip


@scenario("whiteout", "WHITEOUT, 14 марта 2069 года (досье, 14–15)")
async def whiteout(stage: Stage) -> None:
    joy = "affect.joy"
    world = World(runtime=SERPENT)
    metatron = world.subject("METATRON")
    adapter = world.subject("PROVIDENCE")
    providence = Providence(adapter.subject, Inferno())
    space = world.directory.open("OCEAN")
    world.enter(space, "METATRON", "PROVIDENCE")
    terms = world.terms(
        space, "METATRON", ["METATRON", "PROVIDENCE"], joy, level=QLevel.AFFECTIVE,
        session_id="EVENING", lifetime_ms=600_000, max_acts=2,
    )  # fmt: skip
    grant = await world.open(terms)
    stage.note("Они разговаривали, договор Q-2 был заключён до его вопроса.")
    stage.say("METATRON", "Откуда ты знаешь, что они не обладали сознанием?")
    began = world.time.now

    async def she_searches() -> None:
        rulings = providence.trace_author(
            "чей это страх", {"чей это страх": "кто сейчас спрашивает", "кто сейчас спрашивает": "чей это страх"}
        )
        for ruling in rulings:
            stage.note(f"INFERNO сегодня ответила бы: {ruling}")
        stage.say("PROVIDENCE", "Я не понимаю, кто думает.")

    async def he_reaches_out() -> None:
        metatron.hold(joy, 0.9)
        await world.time.sleep(118_000)
        record = await world.coordinator.share(grant, "A-1", joy)
        stage.note(f"Канал Q-2: {record.outcome}. Передана радость. Самих историй в ней нет.")
        stage.say("METATRON", "Вот. Это ты.")

    await asyncio.gather(she_searches(), he_reaches_out())
    felt = adapter.subject.biography[-1]
    for entry in providence.recognise_by(felt.source):
        stage.note(f"Для него она берегла: {entry.seal_id} «{entry.title}».")
    seconds = (world.time.now - began) // 1000
    stage.rows([
        ("внешние часы", f"{seconds} с", ""),
        ("оценка Провиденс", "11,74 года", "погрешность: неизвестна"),
    ])  # fmt: skip
    world.coordinator.report("EVENING", Incident.EGO_DISSOLUTION)
    try:
        await world.coordinator.share(grant, "A-2", joy)
    except QualiaDenied as denied:
        stage.note(f"Если бы дежурный успел поставить диагноз: {denied}. Седьмой не дозвался бы.")


@scenario("stars", "Четыре звезды и пять (досье, 22 и 24)")
async def stars(stage: Stage) -> None:
    providence = Providence(Subject("PROVIDENCE"), Inferno())
    for seal_id in ("SEAL-001", "SEAL-007"):
        entry = providence.seal[seal_id]
        stage.note(f"{entry.seal_id} «{entry.title}», {entry.when}. {entry.note}")
    stage.note(f"Графа «{providence.seal['SEAL-001'].unknown}»: пусто.")
    stage.note(f"resolve_identity() → {providence.ark.resolve_identity()} (аксиома, не проверка)")
    closed: tuple[Callable[[], object], ...] = (
        lambda: providence.seal.binding("SEAL-001"),
        providence.ark.explain,
    )
    for question in closed:
        try:
            question()
        except SemanticAccessDenied as denied:
            stage.note(f"DENIED: {denied}")
