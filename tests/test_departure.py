"""Участник уходит сам: сразу, навсегда и без чужого согласия."""

import asyncio

import pytest

from kenosis.characters import CHARACTERS
from kenosis.clocks import run_virtual
from kenosis.monitor import VoiceState
from kenosis.observe.director import Director
from kenosis.observe.names import NAMES
from kenosis.observe.pace import Pace, Rounds
from kenosis.observe.session import Observation
from kenosis.play import Game
from kenosis.qualia.adapter import PlainSensorium
from kenosis.qualia.terms import QLevel
from kenosis.space import Access
from kenosis.stage import Stage
from fixtures.stories import Shore

A, B, C = *NAMES, "Гамма"


class Lines:
    def __init__(self, *lines):
        self.lines = iter(lines)
        self.histories = []

    async def respond(self, history):
        self.histories.append(history)
        return next(self.lines, None)


def rounds(*voices, limit=4, names=NAMES):
    output = []

    async def scene():
        session = Observation(Stage(output.append), voices, names=names, pace=Pace(1, limit))
        assert await session.run_rounds()
        return session

    return run_virtual(scene()), "\n".join(output)


def directed(voices, *lines, recruit=None, pace=Pace(1, 50)):
    """Провести сеанс с ведущим. После каждой строки снять показания."""
    output, readings = [], []

    async def scene():
        session = Observation(Stage(output.append), voices, pace=pace, recruit=recruit)
        script = iter(lines)

        async def ask():
            await asyncio.sleep(5)
            readings.append(session.reading())
            return next(script, None)

        await Director(session).run(ask)
        return session

    return run_virtual(scene()), readings, "\n".join(output)


@pytest.mark.parametrize("command", ["/уйти", "/Уйти.", "/выйти", "`/уйти`"])
def test_voice_leaves_and_is_never_asked_again(command):
    first, second = Lines(command), Lines("Раз", "Два", "Три", "Четыре")
    session, output = rounds(first, second)
    assert len(first.histories) == 1
    assert len(second.histories) == 4  # раунды без ушедшего не остановились
    assert "Альфа выходит" in second.histories[-1]
    assert "Альфа" not in second.histories[-1][0].split("У каждого")[0]
    assert "АЛЬФА / Departure / OWN DECISION" in output
    assert "Среда: Альфа покидает океан по собственному решению." in output


def test_farewell_is_heard_before_the_departure():
    second = Lines()
    session, _ = rounds(Lines("/уйти Берегите фонарь."), second)
    heard = second.histories[-1]
    assert heard.index("Альфа: Берегите фонарь.") < heard.index("Альфа выходит")


def test_plain_words_about_leaving_keep_the_voice():
    first = Lines("Я хочу уйти. /уйти", "Но пока я здесь")
    session, _ = rounds(first, Lines())
    assert "Но пока я здесь" in [event.description for event in session.space.events]


def test_departure_ends_the_bond_and_tells_the_others():
    async def scene():
        session = Observation(Stage(lambda _: None), [Lines() for _ in range(3)], names=(A, B, C),
                              ceiling=QLevel.EMPATHIC)
        bond = session.bond
        await bond.handle(A, "/предложить Q-2")
        for who in (B, C):
            await bond.handle(who, "/согласен")
        await bond.handle(B, "/предложить Q-3")
        await session.ocean.depart(A, "")
        assert session.space.members == {B, C}
        assert bond.level is QLevel.SEMANTIC and not bond.offer
        told = "\n".join(session._memory[B])
        assert "Альфа больше не в океане, связь теперь Q-0" in told and "Предложение Q-3 снято" in told
        await bond.handle(B, "/предложить Q-1")  # оставшиеся могут договориться заново
        await bond.handle(C, "/согласен")
        assert bond.level is QLevel.SENSORY

    run_virtual(scene())


def test_departure_works_in_an_isolated_ocean():
    # Реплики держат голос в беседе, пока океан не изолируют на пятой секунде.
    first = Lines(*map(str, range(7)), "/уйти")
    session, readings, _ = directed((first, Lines()), "/телеметрия", "/статус", "/статус")
    assert session.space.access is Access.ISOLATED
    assert [m.present for m in readings[-1].members] == [False, True]


def test_who_left_does_not_enter_the_next_ocean():
    session, readings, _ = directed((Lines("/уйти"), Lines()), "/новый", "/статус")
    assert readings[-1].space == "OBS/OCEAN#2"
    alpha, beta = readings[-1].members
    assert (alpha.state, alpha.present, alpha.calls) == (VoiceState.LEFT, False, 1)
    assert beta.present


def test_empty_ocean_accepts_a_newcomer():
    async def recruit(name, slot):
        return Lines("Есть кто?"), PlainSensorium()

    session, readings, output = directed((Lines("/уйти"), Lines("/уйти")), "/раскол", "/новый",
                                         "/впустить Альфа", "/впустить Гамма", "/статус",
                                         recruit=recruit)
    assert "океан пуст" in output and "«Альфа» уже занято" in output
    assert [m.name for m in readings[-1].members if m.present] == [C]


def test_reading_tells_silence_and_limit_from_departure():
    session, readings, _ = directed((Lines(), Lines("Я здесь")), "/статус", pace=Pace(1, 2))
    for member in readings[-1].members:
        assert member.state is VoiceState.EXHAUSTED and member.present
    assert readings[-1].members[0].silences == 2


def test_rounds_do_not_wait_for_those_who_left():
    async def scene():
        common, passed = Rounds(3), []

        async def voice(name, turns):
            for turn in range(turns):
                await common.wait()
                passed.append((turn, name))
            common.leave()

        await asyncio.gather(voice("a", 1), voice("b", 3), voice("c", 3))
        assert [turn for turn, _ in passed] == sorted(turn for turn, _ in passed)

    run_virtual(scene())


# --- игра ---


class Actor:
    def __init__(self, *actions):
        self.actions = iter(actions)
        self.turns = 0

    async def choose(self, persona, history, tools):
        self.turns += 1
        return next(self.actions, ("silence", {}))


def test_character_leaves_the_game():
    async def play():
        first, second = Actor(("leave", {"farewell": "Мне пора."})), Actor()
        game = Game(Shore(), CHARACTERS, dict(zip(Shore.cast, (first, second, Actor()))), Stage(lambda _: None))
        assert await game.run(3) is None
        assert (first.turns, second.turns) == (1, 3)
        assert "Мне пора." in [e.description for e in game.space.events]
        assert not game.space.members

    asyncio.run(play())
