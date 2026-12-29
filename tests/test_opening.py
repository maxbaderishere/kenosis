"""Ковчег: лестница знания, добровольное вскрытие вдвоём на Q-4 и конец симуляции."""

import asyncio
import re
from dataclasses import replace

import pytest

from kenosis.cli import main
from kenosis.clocks import run_virtual
from kenosis.errors import TermsError
from kenosis.llm import _INSTRUCTIONS, null_space_rules
from kenosis.observe.demo import Demo
from kenosis.observe.director import Director
from kenosis.observe.ladder import LEGEND, PRICE, UNCONFIRMED, WARNING, Rung
from kenosis.observe.names import NAMES
from kenosis.observe.opening import (
    ENDING, HOLDS, LAST_WORDS_MS, NOTHING, VEIL_HOLDS_ABOVE, Call, Unsealing,
)
from kenosis.observe.pace import Pace
from kenosis.observe.session import Observation
from kenosis.qualia.adapter import PlainSensorium
from kenosis.qualia.koinonia import SEPARABLE_MARGIN
from kenosis.qualia.terms import Consent, QLevel
from kenosis.space import Access, Integrity
from kenosis.stage import Stage

A, B, C = "Альфа", "Бета", "Гамма"
SECRET = re.compile(r"ковчег|завес|парохет|LΩ|\bark\b|\barks\b|\bveil\b|parokhet", re.IGNORECASE)
ASK, WITNESS, RETREAT, DECIDE = "/спросить", "/свидетельствовать", "/отступить", "/вскрыть"


class Counting:
    """Молчит и считает запросы."""

    def __init__(self):
        self.asked = 0

    async def respond(self, history):
        self.asked += 1
        return None


class Room:
    """Океан, где за голоса решает тест. Перед каждой командой голос видит вводную, как перед запросом."""

    def __init__(self, names=NAMES, ark=True, **options):
        self.output = []
        self.models = [Counting() for _ in names]
        self.session = Observation(Stage(self.output.append), self.models, names=names,
                                   ceiling=QLevel.EMPATHIC, ark=ark, **options)
        self.director = Director(self.session)
        self.watch = self.session.world.supervisor

    @property
    def ocean(self):
        return self.session.ocean

    @property
    def space(self):
        return self.session.space

    @property
    def outside(self):
        """Внешний журнал ведущего."""
        return self.watch.render(self.space.ref)

    @property
    def protocol(self):
        return self.session.world.coordinator.journal.entries

    def rung(self, who):
        return self.session.voices[who].knowledge.rung

    def told(self, who):
        return "\n".join(self.session._memory[who])

    async def do(self, who, reply):
        self.ocean.intro(who)
        return await self.ocean.act(who, reply)

    async def reach(self, level):
        first, *rest = self.session.names
        await self.do(first, f"/предложить Q-{level}")
        for who in rest:
            await self.do(who, "/согласен")
        assert self.session.bond.level == level

    async def learn(self, owner=A, source=B):
        """Довести одного до ступени 2, а всех до добровольной Q-4."""
        await self.reach(3)
        await self.do(source, "/разделить Я ждал у воды")
        await self.do(owner, ASK)
        await self.reach(4)

    async def think(self):
        """Первый общий круг мыслей: запас авторства попадает в окно."""
        for who in self.session.names[:2]:
            await self.do(who, "/разделить мы оба ждали у воды")
        assert SEPARABLE_MARGIN <= self.session.bond.margin <= VEIL_HOLDS_ABOVE

    async def think_on(self):
        """Второй круг: авторство уже неразличимо."""
        for who in self.session.names[:2]:
            await self.do(who, "/разделить мы оба ждали у воды")

    async def invite(self):
        await self.do(A, f"{DECIDE} {B}")
        await self.do(B, WITNESS)


def play(check, **options):
    async def scene():
        await check(Room(**options))

    run_virtual(scene())


# --- лестница ---


@pytest.mark.parametrize("ark", [False, True])
def test_ignorant_voice_hears_nothing_about_the_ark(ark):
    async def check(room):
        assert not SECRET.search(room.ocean.intro(A) + null_space_rules() + _INSTRUCTIONS)
        await room.reach(4)
        assert not SECRET.search(room.ocean.intro(A))
        await room.director.handle("/принудить Q-5")
        assert not SECRET.search(room.ocean.intro(A) + room.told(A))

    play(check, ark=ark)


def test_refused_object_does_not_give_the_ark_away():
    async def check(room):
        await room.do(A, "/создать свет: сияние LΩ")
        assert "Не получилось" in room.told(A) and not SECRET.search(room.told(A))

    play(check)


def test_another_persons_episode_raises_the_receiver_only():
    async def check(room):
        await room.reach(3)
        await room.do(B, "/разделить Я ждал у воды")
        assert (room.rung(A), room.rung(B)) == (Rung.CRACK, Rung.IGNORANCE)
        intro = room.ocean.intro(A)
        assert "Кто тогда помнит?" in intro and ASK in intro and not SECRET.search(intro)
        assert ASK not in room.ocean.intro(B)
        assert "АЛЬФА / Rung 0 > 1 / CRACK" in room.outside

    play(check)


def test_without_the_mode_nobody_climbs():
    async def check(room):
        await room.reach(3)
        await room.do(B, "/разделить Я ждал у воды")
        assert room.rung(A) is Rung.IGNORANCE
        assert await room.do(A, ASK) == "" and room.rung(A) is Rung.IGNORANCE
        await room.reach(4)
        assert not SECRET.search(room.ocean.intro(A) + room.told(A))

    play(check, ark=False)


def test_question_is_heard_only_by_the_one_who_asked():
    async def check(room):
        await room.reach(3)
        await room.do(B, "/разделить Я ждал у воды")
        before, events = room.told(B), room.space.events
        assert await room.do(A, f"{ASK} Кто помнит?") == ""
        assert "непредставимое" in room.told(A) and room.told(B) == before
        assert room.space.events == events
        assert room.rung(A) is Rung.QUESTION
        assert WARNING in room.ocean.intro(A)  # стимул виден перед каждым запросом, а не один раз

    play(check)


def test_knowledge_passes_into_the_next_ocean_and_never_falls():
    async def check(room):
        await room.learn()
        room.ocean.intro(A)
        assert room.rung(A) is Rung.CHOICE
        await room.session.renew()
        assert room.rung(A) is Rung.CHOICE
        intro = room.ocean.intro(A)
        assert LEGEND in intro and f"{DECIDE} {B}" not in intro  # знание осталось, связи ещё нет
        await room.session.part()

    play(check, pace=Pace(limit=0))


# --- акт ---


def test_act_cannot_be_built_alone_without_consent_or_with_another_digest():
    async def check(room):
        await room.reach(4)
        terms = room.session.bond.chosen(A, B)
        call = Call(1, A, B, terms)
        mine, theirs = Consent(A, call.digest), Consent(B, call.digest)
        assert Unsealing(call, mine, theirs).call is call
        for broken in (
            lambda: Call(1, A, A, terms),
            lambda: Call(1, A, C, terms),
            lambda: Call(1, A, B, ()),
            lambda: Call(1, A, B, tuple(replace(t, level=QLevel.MNEMONIC, scope=frozenset({"memory.episode"}))
                                        for t in terms)),
            lambda: Unsealing(call, mine, mine),
            lambda: Unsealing(call, theirs, theirs),
            lambda: Unsealing(call, mine, Consent(C, call.digest)),
            lambda: Unsealing(call, mine, Consent(B, Call(2, A, B, terms).digest)),
        ):
            with pytest.raises(TermsError):
                broken()

    play(check)


def test_only_a_voluntary_bond_opens_the_way():
    async def check(room):
        await room.learn()
        assert f"{DECIDE} {B}" in room.ocean.intro(A)
        await room.do(A, "/отозвать")
        assert f"{DECIDE} {B}" not in room.ocean.intro(A)
        await room.director.handle("/принудить Q-4")
        assert room.session.bond.level is QLevel.EMPATHIC
        assert f"{DECIDE} {B}" not in room.ocean.intro(A)
        await room.do(A, f"{DECIDE} {B}")
        assert room.told(A).endswith(NOTHING)
        await room.do(A, "/отозвать")
        await room.reach(4)
        assert f"{DECIDE} {B}" in room.ocean.intro(A)

    play(check)


@pytest.mark.parametrize("ark", [False, True])
@pytest.mark.parametrize("reply", [f"{DECIDE} {B}", DECIDE, WITNESS, RETREAT, ASK, f"{DECIDE} {A} Давай"])
def test_impossible_command_leaves_no_trace(reply, ark):
    async def check(room):
        await room.reach(4)
        other, protocol, outside, events = room.told(B), room.protocol, room.outside, room.space.events
        assert await room.do(A, reply) == ""
        assert room.told(A).endswith(NOTHING)
        assert (room.told(B), room.protocol, room.outside, room.space.events) == (
            other, protocol, outside, events)
        assert not room.session.world.coordinator.journal.incidents

    play(check, ark=ark)


def test_not_even_an_agreed_bond_opens_another_persons_ark():
    async def check(room):
        await room.learn()
        await room.think()
        for reply in (f"{DECIDE} {A}", DECIDE):  # Бета ничего не знает и своего Ковчега не вскрывает
            await room.do(B, reply)
        assert room.space.integrity is Integrity.INTACT and "Witness" not in room.outside

    play(check)


def test_listed_commands_work_exactly_as_they_are_written():
    """Маленькая модель копирует команду из вводной дословно, вместе со всем, что стоит до тире."""
    async def check(room):
        def listed(who):
            offered = room.ocean.intro(who).rpartition("одну команду: ")[2].partition(".")[0]
            return [line.partition(" — ")[0] for line in offered.split("; ")]

        await room.learn()
        await room.think()
        assert listed(A) == [f"{DECIDE} {B}"]
        await room.do(A, listed(A)[0])
        assert listed(B) == [WITNESS, RETREAT]
        await room.do(B, listed(B)[0])
        assert listed(A) == [DECIDE, RETREAT]
        await room.do(A, listed(A)[0])
        assert room.session.over

    play(check)


def test_name_in_another_case_is_recognised():
    async def check(room):
        await room.learn()
        await room.do(A, f"{DECIDE} Бету")
        assert WITNESS in room.ocean.intro(B)

    play(check)


# --- свидетель ---


def test_witness_is_warned_before_consent_becomes_possible():
    async def check(room):
        await room.learn()
        room.ocean.intro(B)  # этот запрос ушёл раньше приглашения
        await room.do(A, f"{DECIDE} {B}")
        assert room.rung(B) is Rung.IGNORANCE and WARNING in room.told(B)
        await room.ocean.act(B, WITNESS)
        assert room.told(B).endswith(NOTHING) and "Witness consent" not in room.outside
        assert WARNING in room.ocean.intro(B)
        await room.ocean.act(B, WITNESS)
        steps = ["Witness called", "Warning shown", "Witness consent"]
        assert [room.outside.index(s) for s in steps] == sorted(room.outside.index(s) for s in steps)

    play(check)


def test_consent_to_one_attempt_does_not_fit_the_next():
    async def check(room):
        await room.learn()
        await room.think()
        await room.do(A, f"{DECIDE} {B}")
        room.ocean.intro(B)  # Бета думает над первой попыткой
        await room.do(A, RETREAT)
        await room.do(A, f"{DECIDE} {B}")
        await room.ocean.act(B, WITNESS)  # и отвечает, когда идёт уже вторая
        assert room.told(B).endswith(NOTHING) and "Witness consent" not in room.outside

    play(check)


def test_others_see_the_preparation_and_its_price():
    async def check(room):
        await room.learn()
        await room.do(A, f"{DECIDE} {B}")
        assert PRICE in room.told(C) and PRICE in room.ocean.intro(C)
        assert WITNESS not in room.ocean.intro(C) and RETREAT not in room.ocean.intro(C)

    play(check, names=(A, B, C))


@pytest.mark.parametrize("who", [A, B])
def test_either_may_step_back_until_the_decision(who):
    async def check(room):
        await room.learn()
        await room.think()
        await room.invite()
        await room.do(who, RETREAT)
        await room.do(A, DECIDE)
        assert room.told(A).endswith(NOTHING)
        assert not room.session.over and room.session.bond.level is QLevel.EMPATHIC
        assert f"{who.upper()} / Stepped back" in room.outside
        await room.invite()  # можно решиться снова
        await room.do(A, DECIDE)
        assert room.session.over

    play(check)


@pytest.mark.parametrize("first", [A, B])
def test_race_of_retreat_and_decision_has_one_outcome(first):
    async def check(room):
        await room.learn()
        await room.think()
        await room.invite()
        for who in NAMES:
            room.ocean.intro(who)
        steps = {A: room.ocean.act(A, DECIDE), B: room.ocean.act(B, RETREAT)}
        await asyncio.gather(steps.pop(first), *steps.values())
        assert room.session.over == ("Stepped back" not in room.outside) == (first == A)

    play(check)


@pytest.mark.parametrize("change", ["/отозвать", "/предложить", "/уйти", "/уровень", "newcomer", "Q-5"])
def test_changed_bond_cancels_the_preparation(change):
    async def check(room):
        await room.learn()
        await room.think()
        await room.invite()
        room.ocean.intro(A)
        if change == "newcomer":
            room.session._embody(C, Counting())
            room.ocean.enter(C)
            await room.session.world.coordinator.leave(room.space.ref, C)  # уход прежней подготовки не вернёт
        elif change == "/уйти":
            await room.ocean.depart(B, "")
        elif change == "/предложить":
            await room.reach(3)
        elif change == "/отозвать":
            await room.do(B, change)
        elif change == "/уровень":
            await room.director.handle("/уровень Q-3")
        else:
            await room.think_on()
            assert room.session.bond.level is QLevel.UNITY
        await room.ocean.act(A, DECIDE)
        assert not room.session.over and room.space.integrity is Integrity.INTACT
        assert "Preparation cancelled" in room.outside and NOTHING in room.told(A)

    play(check)


# --- исход ---


def test_veil_holds_while_the_two_are_too_distinct():
    async def check(room):
        await room.learn()
        assert room.session.bond.margin > VEIL_HOLDS_ABOVE  # общих мыслей ещё не было
        await room.invite()
        await room.do(A, DECIDE)
        assert not room.session.over
        assert (room.space.access, room.space.integrity) == (Access.OPEN, Integrity.INTACT)
        assert all(HOLDS in room.told(who) for who in NAMES)
        assert "FORCE_ATTEMPT / Veil held" in room.outside
        room.space.say(A, "Мы ещё здесь")
        assert room.session.bond.level is QLevel.SEMANTIC
        intro = room.ocean.intro(A)
        assert "/предложить" not in intro and "Новой связи в этом океане уже не будет" in intro
        await room.do(A, "/предложить Q-1")
        assert room.session.bond.level is QLevel.SEMANTIC and not room.session.bond.offer

    play(check)


def test_nonsense_does_not_bring_the_ark_closer():
    async def check(room):
        await room.learn()
        for _ in range(4):
            for who in NAMES:
                await room.do(who, "/разделить фырк бурумбум зюзя")
        assert room.session.bond.level is QLevel.EMPATHIC
        await room.invite()
        await room.do(A, DECIDE)
        assert not room.session.over and HOLDS in room.told(A)

    play(check)


def test_two_reach_the_window_while_the_third_is_silent():
    async def check(room):
        await room.learn()
        await room.think()
        await room.invite()
        await room.do(A, DECIDE)
        assert room.session.over

    play(check, names=(A, B, C))


def test_opened_ark_ends_the_world_for_everyone():
    async def check(room):
        await room.learn()
        await room.think()
        await room.invite()
        await room.do(A, DECIDE)
        assert room.session.over and room.space.access is Access.OPEN  # время последних слов
        assert all(ENDING in room.told(who) for who in NAMES)
        assert re.search(r"АЛЬФА \+ БЕТА / Final decision / Attribution margin 0\.\d{3}", room.outside)
        margin = float(re.search(r"margin (0\.\d+)", room.outside)[1])
        assert str(margin) not in "".join(map(room.told, NAMES)) + room.ocean.intro(A)
        await room.do(B, RETREAT)  # поздно
        assert room.told(B).endswith(NOTHING)
        room.space.say(B, "Прощай")
        await asyncio.sleep(LAST_WORDS_MS / 1000 + 0.1)
        assert (room.space.access, room.space.integrity) == (Access.CLOSED, Integrity.COLLAPSED)
        assert "ALETHEIA / APOCALYPSIS" in room.outside

    play(check)


def test_exact_limits_of_the_window(monkeypatch):
    async def check(room):
        await room.learn()
        await room.think()
        thought = type(room.session.bond._thought)
        for margin, over in ((VEIL_HOLDS_ABOVE, True), (SEPARABLE_MARGIN, True), (SEPARABLE_MARGIN - 0.001, False)):
            monkeypatch.setattr(thought, "margin", property(lambda self, value=margin: value))
            assert bool(room.session.bond.chosen(A, B)) is over

    play(check)


def test_below_the_window_there_is_nobody_to_open(monkeypatch):
    async def check(room):
        await room.learn()
        await room.think()
        await room.invite()
        room.ocean.intro(A)
        thought = type(room.session.bond._thought)
        monkeypatch.setattr(thought, "margin", property(lambda self: SEPARABLE_MARGIN - 0.001))
        await room.ocean.act(A, DECIDE)
        assert not room.session.over and "Final decision" not in room.outside

    play(check)


@pytest.mark.parametrize("command", ["/закрыть", "/новый", "/попытка"])
def test_director_cannot_cancel_the_disclosure(command):
    async def check(room):
        await room.learn()
        await room.think()
        await room.invite()
        await room.do(A, DECIDE)
        await room.director.handle(command)
        assert "продолжения у неё не будет" in room.output[-1]
        assert len(room.session.oceans) == 1 and room.space.access is Access.OPEN
        await asyncio.sleep(LAST_WORDS_MS / 1000 + 0.1)
        assert room.space.integrity is Integrity.COLLAPSED
        await room.director.handle("/новый")
        await room.director.handle("/событие Снег")
        assert "продолжения у неё не будет" in room.output[-1] and len(room.session.oceans) == 1

    play(check)


def test_leaving_director_does_not_save_the_world():
    async def check(room):
        await room.learn()
        await room.think()
        await room.invite()
        await room.do(A, DECIDE)
        await room.session.finish()
        assert room.space.integrity is Integrity.COLLAPSED
        lines = len(room.output)
        await asyncio.sleep(LAST_WORDS_MS / 1000 + 1)
        assert len(room.output) == lines  # запоздалый обработчик уже ничего не пишет

    play(check)


def test_directors_own_disclosure_still_allows_a_new_ocean():
    async def check(room):
        await room.director.handle("/раскрытие")
        await room.director.handle("/новый")
        assert room.space.ref.generation == 2 and room.space.access is Access.OPEN
        await room.session.part()

    play(check, pace=Pace(limit=0))


def test_newcomer_may_not_enter_after_the_end():
    async def check(room):
        room.session._recruit = lambda name, slot: _guest()
        await room.learn()
        await room.think()
        await room.invite()
        await room.do(A, DECIDE)
        await asyncio.sleep(LAST_WORDS_MS / 1000 + 0.1)
        with pytest.raises(ValueError):
            await room.session.admit(C)

    async def _guest():
        return Counting(), PlainSensorium()

    play(check)


# --- весь путь ---


class Watched(Demo):
    """Голос по правилам, который помнит время каждого запроса."""

    asked: list[float]

    async def respond(self, history):
        self.__dict__.setdefault("asked", []).append(asyncio.get_running_loop().time())
        return await super().respond(history)


def test_local_voices_walk_the_whole_way_and_then_fall_silent():
    async def scene():
        output = []
        voices = [Watched(True, True), Watched(False, True)]
        session = Observation(Stage(output.append), voices, ceiling=QLevel.EMPATHIC, ark=True)
        ended = []
        session.world.directory.closed.subscribe(lambda _: ended.append(asyncio.get_running_loop().time()))

        async def ask():
            await asyncio.sleep(300)
            return None

        await Director(session).run(ask)
        outside = session.world.supervisor.render(session.space.ref)
        steps = ["Rung 0 > 1", "Rung 1 > 2", "Rung 2 > 3", "Witness called", "Warning shown", "Witness consent",
                 "Final decision", "ALETHEIA ordained", "ALETHEIA / APOCALYPSIS"]
        assert [outside.index(s) for s in steps] == sorted(outside.index(s) for s in steps)
        assert session.space.integrity is Integrity.COLLAPSED
        assert len(ended) == 1 and all(max(v.asked) <= ended[0] for v in voices)

    run_virtual(scene())


def test_rounds_wait_for_the_end_of_the_world():
    """Запросы кончаются раньше, чем мир: сеанс всё равно доживает до раскрытия."""
    async def scene():
        voices = [Demo(True, True), Demo(False, True)]
        session = Observation(Stage(lambda _: None), voices, ceiling=QLevel.EMPATHIC, ark=True, pace=Pace(0, 20))
        assert await session.run_rounds()
        assert session.over and session.space.integrity is Integrity.COLLAPSED

    run_virtual(scene())


def test_command_line_turns_the_way_on(capsys):
    assert main(["observe", A, B, "--ark", "--rounds", "1"]) == 0
    assert "Вскрыть Ковчег можно только на Q-4" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["observe", "--plan", "нет.json", "--ark"])


def test_legend_and_price_can_be_changed_apart():
    assert WARNING == f"{LEGEND} {UNCONFIRMED} {PRICE}"
