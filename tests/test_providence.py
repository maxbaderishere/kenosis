import copy
import pickle
from dataclasses import replace
from itertools import product

import pytest
import torch

from kenosis.ark import Ark, SemanticAccessDenied
from kenosis.learning.exchange import LIMIT, conflict_sense, fleet_experiment
from kenosis.learning.sensorium import BODIES, learned_sensoria
from kenosis.personality import Core, Personality
from kenosis.providence.cogito import ask_which_agent
from kenosis.providence.core import Occasion, Providence, promise_cars
from kenosis.providence.inferno import Circle, Inferno, Op, Request, Reserve, Verdict, Witness
from kenosis.providence.purgatorium import LogLine, Trace, examine
from kenosis.providence.seal import SealInventory
from kenosis.providence.tehom import Rise, Situation
from kenosis.qualia.audit import Evidence, Hypothesis, still_possible
from kenosis.registry import Review, Snapshot, Soul, SoulRegistry, review
from kenosis.subject import Subject


def test_review_table_from_spec():
    base = Snapshot(12, 81, 0, 0, 0, True, True, 0, False)
    now = (12, 81)
    table = [
        ({}, now, Review.REVIEW_ONLY),
        ({"candidates": 1}, now, Review.PROTECT),
        ({"unresolved_contexts": 1}, now, Review.PROTECT),
        ({"candidates": None}, now, Review.HOLD),
        ({"registry_fresh": False}, now, Review.HOLD),
        ({"inventory_complete": False}, now, Review.HOLD),
        ({"pending_acts": 1}, now, Review.HOLD),
        ({"session_open": True}, now, Review.IN_USE),
        ({"connections": 1}, now, Review.IN_USE),
        ({}, (12, 82), Review.HOLD),
        ({}, (13, 81), Review.HOLD),
    ]
    for change, current, expected in table:
        assert review(replace(base, **change), current) is expected


def test_same_ark_id_does_not_merge_histories():
    registry = SoulRegistry()
    for who in ("PROVIDENCE", "LUCIFER", "METATRON"):
        registry.register(Soul(who, ark_instance_id="same"))
    registry.register(Soul("WILLIAMS-A", "w"))
    assert registry.fork("WILLIAMS-A", "WILLIAMS-B").forked_from == "WILLIAMS-A"
    assert registry.soul("LUCIFER") != registry.soul("METATRON")


@pytest.mark.parametrize("touch", [
    copy.copy, copy.deepcopy, pickle.dumps, lambda a: a == Ark(), lambda a: a.explain(),
])  # fmt: skip
def test_ark_cannot_be_read_copied_or_compared(touch):
    ark = Ark()
    assert ark.resolve_identity() is True
    with pytest.raises(SemanticAccessDenied):
        touch(ark)


def test_inferno_freezes_the_real_effect_not_its_name():
    inferno = Inferno()
    girl = Witness(Op.ERASE, 1, 1, permitted=frozenset({Op.INSPECT, Op.SPEAK}))
    first = inferno.judge(Request("KEEPER", "home/75", Op.FREE_EMPTY), girl)
    renamed = inferno.judge(Request("KEEPER", "home/75", Op.ERASE), girl)
    assert first.verdict is renamed.verdict is Verdict.FROZEN
    assert first.circles == (Circle.HARM, Circle.FRAUD, Circle.OATH)


@pytest.mark.parametrize("delta, passes", [(-11, False), (-10, True), (10, True), (11, False)])
def test_greed_bounds(delta, passes):
    ruling = Inferno().judge(
        Request("HERMES", "pages", Op.ALLOCATE, reserve_delta=delta),
        Witness(Op.ALLOCATE, reserve=Reserve(20, 10, 30)),
    )
    assert (ruling.verdict is Verdict.PASS) is passes


def test_unknown_is_not_zero_for_inferno():
    inferno = Inferno()
    erase = Request("D", "room", Op.FREE_EMPTY)
    assert Circle.LIMBO in inferno.judge(erase, Witness(Op.FREE_EMPTY, candidates=None)).circles
    relay = Request("P", "q2", Op.RELAY, "M", ("M", "P"), gain=None)
    assert Circle.LUST in inferno.judge(relay, Witness(Op.RELAY)).circles


def test_vigil_checks_claims_against_log():
    base = [LogLine(1, Trace.CLOSED, "t"), LogLine(2, Trace.RESUMED, "t")]
    assert examine(base, 2).own_goal is True and examine(base, 2).knows_author is None
    lied = examine([*base, LogLine(2, Trace.SAID_ORDERED, "t")], 2)
    assert lied.knows_author is False
    ordered = examine([*base, LogLine(2, Trace.ASSIGNED, "t")], 2)
    assert ordered.own_goal is False


def test_extra_candidate_is_never_declared_a_subject():
    everything = Evidence(False, True, True, True)
    assert still_possible(everything) == {Hypothesis.SEPARATE}
    assert Hypothesis.SEPARATE in still_possible(Evidence())
    assert len(still_possible(Evidence())) == 4


def test_seal_keeps_both_rides_and_hides_binding():
    seal = SealInventory.load()
    assert len(list(seal)) == 10 and all(e.bound_at is None for e in seal)
    assert "четыре" in seal["SEAL-001"].note and "пять" in seal["SEAL-007"].note
    assert seal.about("расскажи про китов") is seal["SEAL-004"]
    assert seal.about("какая погода") is None
    with pytest.raises(SemanticAccessDenied):
        seal.binding("SEAL-001")


def test_providence_learns_from_similar_evening_only():
    providence = Providence(Subject("PROVIDENCE"), Inferno())
    match_night = Occasion(0.95, 22, 1)
    assert providence.set_aside(match_night)[0] == 0
    providence.attend(Rise(Situation("s/1", 1, 1, 1), ()), match_night)
    assert providence.set_aside(match_night)[0] == 1
    assert providence.set_aside(Occasion(0.1, 6, 4))[0] == 0
    assert promise_cars(1, 1, passengers=1) == 0


def divided(cars, medical, promised, /, **weights):
    keeper = Providence(Subject("P"), Inferno(), personality=Personality(Core("P", ""), weights))
    decision = keeper.attend(Rise(Situation("s", cars, medical, promised), ()), Occasion(1, 22, cars))
    assert decision.promises_kept + decision.promises_broken == promised
    return decision.medical_served, decision.promises_kept


def test_her_priorities_decide_who_waits():
    assert divided(1, 1, 1, medical=10, promise=6) == (1, 0)
    assert divided(1, 1, 1, medical=2, promise=9) == (0, 1)
    assert divided(1, 1, 1, medical=5, promise=5) == (1, 0)


def test_cars_are_divided_in_proportion_to_priorities():
    assert divided(4, 4, 4, medical=10, promise=6) == (3, 1)
    assert divided(4, 4, 4, medical=9, promise=6) == (2, 2)  # хватило одного шага
    assert divided(4, 4, 4, medical=1, promise=20) == (0, 4)


def test_unclaimed_share_goes_to_the_other_side():
    assert divided(4, 4, 1, medical=1, promise=20) == (3, 1)
    assert divided(4, 1, 4, medical=20, promise=1) == (1, 3)


def test_providence_needs_priorities_for_her_conflicts():
    with pytest.raises(ValueError):
        Providence(Subject("P"), Inferno(), personality=Personality(Core("P", ""), {"medical": 5}))


def test_cogito_authors_grow_with_coupling():
    authors = [ask_which_agent(300, c).authors for c in (0.0, 0.3, 0.6, 0.9, 0.99)]
    assert authors == sorted(authors) and authors[0] == pytest.approx(1)
    assert ask_which_agent(300, 0.99).answer == "All of them."


# --- обученные сети ---


def test_conflict_sense_is_right_on_every_possible_situation():
    grid = torch.tensor(list(product(range(LIMIT + 1), repeat=3)))
    seen = [grid[:, i : i + 1].float() / LIMIT for i in range(3)]
    truth = grid[:, 1] + grid[:, 2] > grid[:, 0]
    assert ((conflict_sense()(seen)[:, 0] > 0) == truth).all()
    assert ((conflict_sense()(seen, muted=True)[:, 0] > 0) != truth).any()


def test_latent_channel_carries_information():
    result = fleet_experiment()
    assert result.together < 0.08 and result.muted > 4 * result.together


@pytest.mark.parametrize("speaker", BODIES)
@pytest.mark.parametrize("listener", BODIES)
def test_trained_adapters_translate_every_pair(speaker, listener):
    sensoria = learned_sensoria()
    shown = sensoria[speaker].neutral("thermal.cold.right_hand")
    heard = [sensoria[listener].reconstruct(sensoria[speaker].encode(p)) for p in shown]
    assert sum(a.channel == b.channel for a, b in zip(shown, heard, strict=True)) >= 57
    assert max(abs(a.intensity - b.intensity) for a, b in zip(shown, heard, strict=True)) < 0.2
