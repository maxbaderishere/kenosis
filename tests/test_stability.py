"""Стабильность в процентах: из чего складывается и когда её нет."""

import pytest

from kenosis.clocks import run_virtual
from kenosis.monitor import MemberReading, VoiceState
from kenosis.observe.director import Director
from kenosis.observe.pace import Pace
from kenosis.observe.session import Observation
from kenosis.stability import assess
from kenosis.stage import Stage


class Silent:
    async def respond(self, history):
        return None


def measured(*lines):
    """Показатель после каждой команды ведущего."""
    found = []

    async def scene():
        session = Observation(Stage(lambda _: None), (Silent(), Silent()), pace=Pace(1, 60))
        director = Director(session)
        await session.begin()
        for line in lines:
            await director.handle(line)
            stability = assess(session.reading())
            found.append(stability and stability.percent)
        await session.finish()
        found.append(assess(session.reading()))

    run_virtual(scene())
    return found


def test_commands_move_the_percent():
    assert measured("Снег", "/раскол", "/сверить гладь", "/телеметрия", "/телеметрия", "/сверить") == [
        100, 55, 100, 80, 90, 100, None,
    ]  # fmt: skip


def test_closed_ocean_has_no_percent_and_collapsed_has_zero():
    assert measured("/закрыть", "/новый")[:2] == [None, 100]
    assert measured("/раскрытие")[0] == 0


@pytest.mark.parametrize(("state", "present", "percent"), [
    (VoiceState.THINKING, True, 100), (VoiceState.PAUSED, True, 100), (VoiceState.RETRYING, True, 92),
    (VoiceState.EXHAUSTED, True, 85), (VoiceState.FAILED, True, 85), (VoiceState.STOPPED, True, 85),
    (VoiceState.LEFT, False, 100),
])  # fmt: skip
def test_voices_weigh_by_what_they_can_do(state, present, percent):
    from dataclasses import replace

    async def scene():
        session = Observation(Stage(lambda _: None), (Silent(), Silent()))
        reading = session.reading()
        second = MemberReading("Бета", state, present, 3, 10, 0)
        return assess(replace(reading, members=(reading.members[0], second)))

    stability = run_virtual(scene())
    assert stability.percent == percent
    assert sum(factor.points for factor in stability.factors) == percent
