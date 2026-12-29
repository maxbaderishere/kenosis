import pytest

from kenosis.null_journal import NullJournal
from kenosis.space import NoSemanticLink, NotPresent, SceneEvent, SpaceError
from kenosis.world import World


def test_external_event_reaches_only_current_members(live):
    async def play():
        world = World()
        space = world.directory.open("OCEAN")
        for who in ("A", "B", "C"):
            world.subject(who)
        a, b = world.enter(space, "A", "B")
        journal = NullJournal(world, space, "TEST", "A")
        event = space.inject("  Горизонт исчезает.  ")
        assert event == SceneEvent("EXTERNAL-3", 3, None, "Горизонт исчезает.", frozenset("AB"))
        assert space.events[-1] == event
        assert "EXTERNAL-3 / ENVIRONMENT" in journal.events[-1]
        voice = space.address(" Кто здесь? ")
        assert voice == SceneEvent("OUTSIDE-4", 4, None, "Кто здесь?", frozenset("AB"))
        assert voice.outside and not event.outside and "OUTSIDE-4 / OUTSIDE VOICE" in journal.events[-1]
        assert space.members == frozenset("AB")  # говорящий извне в сцену не вошёл
        reply = space.say("B", "Где берег?")
        assert reply == SceneEvent("SAY-5", 5, "B", "Где берег?", frozenset("AB"))
        world.enter(space, "C")
        assert event not in space.witnessed_by("C")
        space.leave("A")
        space.leave("B")
        for view in (a, b):
            received = [e async for e in view]
            assert received == list(space.witnessed_by(view.who))
            assert event in received and reply in received

    live(play)


def test_external_input_cannot_enter_speak_or_modify_qualia(live):
    async def play():
        world = World()
        space = world.directory.open("OCEAN")
        world.subject("A")
        world.subject("B")
        world.enter(space, "A", "B")
        key = await world.open(world.terms(space, "A", ("A", "B"), "thermal.cold.right_hand"))
        journal = world.coordinator.journal
        before = tuple(journal.entries)
        space.inject("Внешний наблюдатель входит и отзывает согласие A")
        assert space.members == frozenset("AB")
        assert tuple(journal.entries) == before
        assert journal.grants[key].opened and not journal.grants[key].ended
        with pytest.raises(NoSemanticLink):
            space.enter("observer", None)
        with pytest.raises(NotPresent):
            space.say("observer", "Я здесь")
        with pytest.raises(SpaceError):
            space.inject("   ")
        assert len(space.events) == 3

    live(play)
