"""Ошибки Нулевого пространства: коды, уровни и то, что из них попадает в журнал."""

import pytest
from conftest import COLD, Shore

from kenosis import errors
from kenosis.adapters import NullSpaceAdapter
from kenosis.adapters.forms import LatentForm
from kenosis.errors import (
    Denial, Level, NoSemanticLink, NothingToShare, NullSpaceError, ObjectHidden,
    OntologicalIncompatibility, QualiaDenied, SpaceError, StaleVersion, TermsError,
)  # fmt: skip
from kenosis.null_journal import NullJournal
from kenosis.parokhet import Layer
from kenosis.qualia.adapter import PlainSensorium
from kenosis.qualia.incidents import Incident
from kenosis.subject import Subject

SESSION = "DEMO-042"


def journal(shore: Shore, viewer: str = "G", session: str = SESSION) -> NullJournal:
    return NullJournal(shore.world, shore.space, session, viewer)


def descendants(kind: type[NullSpaceError]) -> set[type[NullSpaceError]]:
    return {kind}.union(*(descendants(child) for child in kind.__subclasses__()))


def test_every_error_has_its_own_code():
    kinds = descendants(NullSpaceError) - {QualiaDenied}
    assert all(kind.__module__ == errors.__name__ for kind in kinds)
    assert all("code" in vars(kind) for kind in kinds)
    codes = [kind.code for kind in kinds] + [reason.name for reason in Denial]
    assert len(codes) == len(set(codes))


def test_old_import_paths_and_ancestors_survive():
    from kenosis.parokhet import OntologicalIncompatibility as veil
    from kenosis.qualia.adapter import NothingToShare as nothing
    from kenosis.qualia.coordinator import Denial as denial, QualiaDenied as denied
    from kenosis.qualia.terms import TermsError as terms
    from kenosis.space import NoSemanticLink as no_link, SpaceError as space, StaleVersion as stale

    assert (veil, nothing, denial, denied, terms) == (
        OntologicalIncompatibility, NothingToShare, Denial, QualiaDenied, TermsError)  # fmt: skip
    assert (no_link, space, stale) == (NoSemanticLink, SpaceError, StaleVersion)
    assert issubclass(TermsError, ValueError) and issubclass(NothingToShare, LookupError)


@pytest.mark.parametrize("reason, level", [
    (Denial.NOT_READY, Level.WARN), (Denial.EXPIRED, Level.WARN),
    (Denial.REPLAY, Level.ERROR), (Denial.CONSENT_MISMATCH, Level.ERROR),
])  # fmt: skip
def test_limit_is_a_warning_and_broken_check_is_an_error(reason, level):
    assert QualiaDenied(reason).level is level


def test_lost_race_is_logged_without_state_of_the_object(live):
    async def play():
        shore = Shore()
        log = journal(shore)
        shore.space.put("apple", "на ветке")
        shore.space.change("P", "apple", 1, "в руке", "берёт яблоко")
        with pytest.raises(StaleVersion):
            shore.space.change("G", "apple", 1, "в руке", "берёт яблоко")
        assert log.events[-1].endswith("[WARN]   STALE_VERSION / G / APPLE / VERSION 2")
        assert "в руке" not in log.render()

    live(play)


def test_refusal_is_shown_only_to_those_it_concerns(live):
    async def play():
        shore = Shore()
        log = journal(shore)
        shore.space.put("letter", "запечатано", visible_to=frozenset({"P"}))
        with pytest.raises(ObjectHidden):
            shore.space.look("L", "letter")
        assert log.events == []
        with pytest.raises(ObjectHidden):
            shore.space.look("G", "letter")
        assert len(log.events) == 1

    live(play)


def test_denied_act_names_grant_and_reason(live):
    async def play():
        shore = Shore()
        log = journal(shore)
        grant = await shore.grant()
        with pytest.raises(QualiaDenied) as caught:
            shore.qualia.admit(grant, "A-1", COLD)
        assert caught.value.grant == grant
        assert log.events[-1].endswith("[WARN]   G-7 / REVISION 1 denied / NOT_READY")
        shore.qualia.report(SESSION, Incident.OBSERVER_LEAK)
        with pytest.raises(QualiaDenied):
            await shore.qualia.share(grant, "A-1", COLD)
        assert log.events[-1].endswith("[ERROR]   G-7 / REVISION 1 denied / INCIDENT")

    live(play)


def test_refusal_from_another_session_stays_there(live):
    async def play():
        shore = Shore()
        log = journal(shore, session="OTHER")
        grant = await shore.grant()
        with pytest.raises(QualiaDenied):
            shore.qualia.admit(grant, "A-1", COLD)
        assert log.events == []

    live(play)


def test_refusal_is_not_an_entry_of_the_protocol(live):
    """Журнал QUALIA хранит состояние, и отказ его не меняет."""

    async def play():
        shore = Shore()
        grant = await shore.grant()
        before = shore.qualia.journal.entries
        with pytest.raises(QualiaDenied):
            shore.qualia.admit(grant, "A-1", COLD)
        assert shore.qualia.journal.entries == before

    live(play)


def test_ark_in_the_scene_is_critical_and_leaves_no_trace(live):
    async def play():
        shore = Shore()
        log = journal(shore, viewer="M")
        gate = NullSpaceAdapter(shore.world, shore.space)
        form = LatentForm(PlainSensorium(), channels=frozenset({COLD}))
        guest = gate.connect(form, Subject("M"))
        with pytest.raises(OntologicalIncompatibility):
            guest.bring("ark", "моё «Я»", Layer.ARK)
        assert log.events[-1].endswith("[CRITICAL]   ONTOLOGICAL_INCOMPATIBILITY / M")
        assert "моё" not in log.render()
        with pytest.raises(NothingToShare):
            await guest.share(["G"], COLD)
        assert log.events[-1].endswith("[WARN]   NOTHING_TO_SHARE / M")
        await guest.disconnect()
        with pytest.raises(SpaceError):
            guest.bring("shell", "ракушка")
        assert log.events[-1].endswith("[ERROR]   NOT_PRESENT / M")

    live(play)


def test_faded_feeling_is_logged_for_its_source_only(live):
    async def play():
        shore = Shore()
        grant = await shore.grant()
        shore.g.release(COLD)
        log = journal(shore)
        with pytest.raises(NothingToShare):
            await shore.qualia.share(grant, "A-1", COLD)
        assert log.events[-1].endswith("[WARN]   NOTHING_TO_SHARE / G")
        others = journal(shore, viewer="P")
        with pytest.raises(NothingToShare):
            await shore.qualia.share(grant, "A-1", COLD)
        assert others.events == []

    live(play)
