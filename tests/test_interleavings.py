"""Перебор всех порядков: что бы ни случилось раньше, инварианты держатся."""

import asyncio
from itertools import product

import pytest

from conftest import COLD, Shore
from kenosis.clocks import run_virtual
from kenosis.qualia.coordinator import QualiaDenied
from kenosis.qualia.journal import Admitted, Ended

STEPS = ("share", "again", "revoke_g", "leave_p", "stop_p", "lose", "restart", "query")
DEPTH = 4


async def run_sequence(steps: tuple[str, ...], pause_ms: int) -> None:
    s = Shore()
    key = await s.grant(max_acts=1)
    background: list[asyncio.Task[object]] = []

    async def attempt(work):
        try:
            await work
        except QualiaDenied:
            pass

    for step in steps:
        q = s.qualia
        if step == "share":
            background.append(asyncio.create_task(attempt(q.share(key, "A-1", COLD))))
        elif step == "again":
            background.append(asyncio.create_task(attempt(q.share(key, "A-2", COLD))))
        elif step == "revoke_g":
            background.append(asyncio.create_task(attempt(q.revoke(key, "G"))))
        elif step == "leave_p" and "P" in s.space.members:
            background.append(asyncio.create_task(q.leave(s.space.ref, "P")))
        elif step == "stop_p":
            s.p.stop()
        elif step == "lose":
            s.world.links["P"].lose_receipts = True
        elif step == "restart":
            s.world.restart_coordinator("E2")
        elif step == "query":
            for act in list(q.journal.acts):
                background.append(asyncio.create_task(q.query(act)))
        await s.world.time.sleep(pause_ms)
    await asyncio.gather(*background)

    journal = s.qualia.journal
    ended_at = [i for i, e in enumerate(journal.entries) if isinstance(e, Ended)]
    admitted_at = [i for i, e in enumerate(journal.entries) if isinstance(e, Admitted)]
    assert len(admitted_at) <= 1  # лимит договора
    assert not ended_at or all(i < ended_at[0] for i in admitted_at)  # I4
    for a in (s.g, s.p):
        assert len(a.subject.lived) <= 1  # I5: ощущение не повторяется
    assert len(s.g.subject.lived) == len(s.p.subject.lived)  # вместе или никак
    if s.g.subject.lived:
        assert s.g.subject.lived[0].onset == s.p.subject.lived[0].onset


@pytest.mark.parametrize("pause_ms", [0, 15, 30, 700])
def test_every_order_keeps_invariants(pause_ms):
    async def play():
        for steps in product(STEPS, repeat=DEPTH):
            try:
                await run_sequence(steps, pause_ms)
            except AssertionError as err:
                raise AssertionError(f"{steps} при паузе {pause_ms} мс") from err

    run_virtual(play())
