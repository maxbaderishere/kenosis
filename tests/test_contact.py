"""Ковчег у каждого «Я» и прослойка между человеком и искусственным разумом."""

import pytest

from conftest import COLD, Shore
from kenosis.learning.neural import NervousSystem, NeuralInterface, map_nerve
from kenosis.learning.sensorium import CHANNELS, learned_sensoria
from kenosis.providence.core import Providence
from kenosis.providence.inferno import Inferno
from kenosis.qualia.adapter import Percept
from kenosis.qualia.journal import Opened
from kenosis.qualia.terms import Outcome
from kenosis.space import NoSemanticLink
from kenosis.subject import Subject
from kenosis.world import World

SURF = "auditory.surf"


def interface(person: int, mapped: int | None = None) -> NeuralInterface:
    nerves = NervousSystem(person)
    source = nerves if mapped is None else NervousSystem(mapped)
    return NeuralInterface(nerves, map_nerve(source), learned_sensoria()["IMPLANT"])


# --- Ковчег ---


def test_every_subject_has_its_own_ark():
    one, other = Subject("HUMAN"), Subject("PROVIDENCE")
    assert one.ark is one.ark and one.ark is not other.ark
    with pytest.raises(AttributeError):
        one.ark = other.ark
    assert Providence(other, Inferno()).ark is other.ark  # второго «Я» у неё не появляется


def test_name_without_ark_does_not_open_null_space(live):
    async def play():
        s = Shore()
        before = s.space.events
        with pytest.raises(NoSemanticLink):
            s.space.enter("LLM", None)
        assert s.space.members == {"G", "P", "L"}
        assert s.space.events == before  # никто ничего не увидел

    live(play)


# --- прослойка ---


@pytest.mark.parametrize("person", range(5))
def test_human_and_machine_understand_each_other(person):
    human, machine = interface(person), learned_sensoria()["PROVIDENCE"]
    for speaker, listener in ((human, machine), (machine, human)):
        shown = [Percept(c, s) for c in CHANNELS for s in (0.3, 0.5, 0.7, 0.9)]
        heard = [listener.reconstruct(speaker.encode(p)) for p in shown]
        right = [(a, b) for a, b in zip(shown, heard, strict=True) if a.channel == b.channel]
        assert len(right) >= 0.95 * len(shown)
        assert sum(abs(a.intensity - b.intensity) for a, b in right) / len(right) < 0.1


def test_same_feeling_never_sounds_the_same_in_a_nerve():
    nerves = NervousSystem(1)
    cold = Percept(COLD, 0.8)
    assert (nerves.fire(cold) != nerves.fire(cold)).any()


@pytest.mark.parametrize("source, listener, channel", [("H", "P", COLD), ("P", "H", SURF)])
def test_human_shares_with_machine_through_ordinary_protocol(live, source, listener, channel):
    async def play():
        world = World()
        adapters = {
            "H": world.subject("H", sensorium=interface(1)),
            "P": world.subject("P", sensorium=learned_sensoria()["PROVIDENCE"]),
        }
        space = world.directory.open("OCEAN")
        world.enter(space, "H", "P")
        grant = await world.open(world.terms(space, source, "HP", channel))
        adapters[source].hold(channel, 0.8)
        record = await world.coordinator.share(grant, "A-1", channel)
        assert record.outcome is Outcome.RECEIPTS_COMPLETE
        felt = adapters[listener].subject.biography[-1]
        assert (felt.recognised, felt.source, felt.author) == (channel, source, listener)
        assert felt.intensity == pytest.approx(0.8, abs=0.2)

    live(play)


@pytest.mark.parametrize("source", ["H", "P"])
def test_foreign_nerve_map_is_caught_by_calibration(live, source):
    async def play():
        world = World()
        world.subject("H", sensorium=interface(1, mapped=2))
        world.subject("P", sensorium=learned_sensoria()["PROVIDENCE"])
        space = world.directory.open("OCEAN")
        world.enter(space, "H", "P")
        grant = await world.open(world.terms(space, source, "HP", COLD))
        journal = world.coordinator.journal
        assert "калибровка" in str(journal.grants[grant].ended)
        assert not any(isinstance(entry, Opened) for entry in journal.entries)

    live(play)
