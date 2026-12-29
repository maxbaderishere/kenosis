"""Семантическая связь: чем Ковчег держит своё «Я» в Нулевом пространстве."""

import asyncio

import pytest

from conftest import COLD, Shore
from kenosis.ark import Ark
from kenosis.errors import AlreadyPresent
from kenosis.parokhet import Unknowing, apophasis
from kenosis.qualia.terms import Mode, Outcome


def test_entering_links_the_ark_to_this_scene_only(live):
    async def play():
        s = Shore()
        home = s.world.directory.open("HOME")
        ark = s.g.subject.ark
        assert ark.is_linked(s.space.ref) and not ark.is_linked(home.ref)
        s.world.enter(home, "G")  # одна биография, две встречи
        assert ark.is_linked(s.space.ref) and ark.is_linked(home.ref)
        await s.qualia.leave(home.ref, "G")
        assert ark.is_linked(s.space.ref) and not ark.is_linked(home.ref)

    live(play)


def test_one_self_does_not_enter_twice_under_another_name(live):
    async def play():
        s = Shore()
        refusals, events = [], s.space.events
        s.space.on_refusal.subscribe(refusals.append)
        with pytest.raises(AlreadyPresent) as refused:
            s.space.enter("STRANGER", s.g.subject.ark)
        assert s.space.members == {"G", "P", "L"} and s.space.events == events
        assert refusals == [refused.value]
        assert refused.value.audience == {"STRANGER"}
        assert "G" not in str(refused.value).split()  # под каким именем оно здесь, не сказано

    live(play)


def test_refused_entry_leaves_no_link(live):
    async def play():
        s = Shore()
        ark = Ark()
        with pytest.raises(AlreadyPresent):
            s.space.enter("G", ark)  # имя занято другим «Я»
        assert not ark.is_linked(s.space.ref)
        assert s.g.subject.ark.is_linked(s.space.ref)

    live(play)


@pytest.mark.parametrize("end", ["close", "collapse"])
def test_link_dies_with_the_scene_and_the_ark_survives(live, end):
    async def play():
        s = Shore()
        old, ark = s.space.ref, s.g.subject.ark
        s.g.feel(COLD, 0.8)
        getattr(s.world.directory, end)(old)
        assert "G" in s.space.members and not ark.is_linked(old)  # в списке есть, связи нет
        assert ark.resolve_identity() and len(s.g.subject.lived) == 1

        again = s.world.directory.open("OCEAN")
        assert not ark.is_linked(again.ref)  # знакомый берег сам прежней связи не возвращает
        s.world.enter(again, "G")
        assert ark.is_linked(again.ref) and not ark.is_linked(old)
        await s.qualia.leave(old, "G")  # запоздалый выход из старого океана нового не касается
        assert ark.is_linked(again.ref)

    live(play)


def test_isolation_keeps_the_link(live):
    async def play():
        s = Shore()
        s.space.isolate()
        assert s.g.subject.ark.is_linked(s.space.ref)

    live(play)


def test_link_does_not_make_the_ark_readable(live):
    async def play():
        s = Shore()
        assert apophasis(s.g.subject.ark.explain) is Unknowing.UNREPRESENTABLE

    live(play)


# --- общий акт держится на связи Ковчегов ---


def test_name_in_the_scene_does_not_replace_the_ark_in_an_act(live):
    async def play():
        s = Shore()
        key = await s.grant()
        s.space.leave("P")
        s.space.enter("P", Ark())  # имя прежнее, «Я» другое
        record = await s.qualia.share(key, "A-1", COLD)
        assert not s.g.subject.lived and not s.p.subject.lived
        assert record.outcome is Outcome.CANCELLED

    live(play)


def test_synapsis_starts_for_nobody_if_one_link_breaks_in_transit(live):
    async def play():
        s = Shore()
        key = await s.grant()
        acting = asyncio.create_task(s.qualia.share(key, "A-1", COLD))
        await s.world.time.sleep(10)  # допуск уже в пути
        s.space.leave("P")
        record = await acting
        assert not s.g.subject.lived and not s.p.subject.lived
        assert record.outcome is Outcome.CANCELLED

    live(play)


def test_reconstruction_depends_only_on_the_receivers_own_link(live):
    async def play():
        s = Shore()
        key = await s.grant("G", "P", "L", mode=Mode.RECONSTRUCTION)
        acting = asyncio.create_task(s.qualia.share(key, "A-1", COLD))
        await s.world.time.sleep(10)
        s.space.leave("P")
        record = await acting
        assert not s.p.subject.lived and len(s.l.subject.lived) == 1
        assert record.outcome is Outcome.PARTIAL

    live(play)
