"""Совместное мышление: никто не думает первым."""

import asyncio

import numpy as np
import pytest

from kenosis.clocks import NothingCanHappen, WorldTime, run_virtual
from kenosis.qualia.koinonia import Impulse, Koinonia, Mind, find_deadlock, take_part
from fixtures.scenarios.syzygia import AUDIBLE, think_together

NAMES = ("E", "P", "L", "M")


async def think(order: tuple[int, ...], tempo: dict[str, int], moments: int = 30) -> Koinonia:
    time = WorldTime()
    field = Koinonia(NAMES, time)
    rng = np.random.default_rng(1)
    minds = [Mind(n, rng.normal(size=16) * 0.35, time, self_attention=1.0,
                  tempo_ms=tempo.get(n, 30)) for n in NAMES]  # fmt: skip
    tasks = [asyncio.create_task(take_part(field, minds[i].who, minds[i].respond)) for i in order]
    tasks.append(asyncio.create_task(field.live()))
    await time.sleep(moments * 100 + 50)
    for task in tasks:
        task.cancel()
    return field


@pytest.mark.parametrize("order", [(3, 2, 1, 0), (2, 0, 3, 1)])
def test_order_of_participants_changes_nothing(order):
    a, b = run_virtual(think((0, 1, 2, 3), {})), run_virtual(think(order, {}))
    for who in NAMES:
        assert np.array_equal(a.present.strands[who], b.present.strands[who])


def test_faster_thinker_gets_no_priority_within_a_moment():
    a = run_virtual(think((0, 1, 2, 3), {}))
    b = run_virtual(think((0, 1, 2, 3), {"E": 1, "P": 90}))
    for who in NAMES:
        assert np.array_equal(a.present.strands[who], b.present.strands[who])


def test_slow_participant_holds_nobody_back():
    field = run_virtual(think((0, 1, 2, 3), {"M": 10**7}))
    assert field.present.index == 30


def test_authorship_matches_finite_differences():
    """Доли авторства считаются из производных. Производные сверяются численно."""

    def final(bump: float) -> tuple[np.ndarray, Koinonia]:
        async def play() -> Koinonia:
            field = Koinonia(NAMES, WorldTime(), width=4, seed=3)
            rng = np.random.default_rng(5)
            own = {n: rng.normal(size=4) * 0.4 for n in NAMES}
            own["P"][2] += bump
            for n in NAMES:
                field.respond(n, Impulse(own[n], 0.8))
            for _ in range(12):
                await field.advance()
            return field

        field = run_virtual(play())
        return field.present.strands["E"], field

    step = 1e-6
    numeric = (final(step)[0] - final(-step)[0]) / (2 * step)
    exact = final(0.0)[1]._sensitivity[0, 1][:, 2]
    assert np.allclose(numeric, exact, atol=1e-7)


@pytest.mark.parametrize("seed", range(5))
def test_plain_q4_fades_and_self_aware_thought_does_not(seed):
    calm = run_virtual(think_together(0.0, seed))
    assert calm.crossed is None and calm.thought.present.intensity < 1e-3
    met = run_virtual(think_together(2.0, seed))
    assert met.crossed is not None and met.thought.present.intensity > AUDIBLE
    assert "QX-003" in met.refusal


def test_deadlock_is_found_and_virtual_world_reports_it():
    assert set(find_deadlock({"E": "P", "P": "L", "L": "E", "M": "E"})) == {"E", "P", "L"}
    assert find_deadlock({"E": "P", "P": "L"}) == ()

    async def wait_forever() -> None:
        await asyncio.Event().wait()

    with pytest.raises(NothingCanHappen):
        run_virtual(wait_forever())
