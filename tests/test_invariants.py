"""Инварианты I1–I10 из §8.1 и порядок событий из §6.3."""

import asyncio
import json
from dataclasses import replace

import pytest

from conftest import COLD, Shore
from kenosis.qualia.audit import misattributed, soul_seconds
from kenosis.qualia.coordinator import Denial, QualiaDenied
from kenosis.qualia.realm import MirrorRealm, SynapticRealm
from kenosis.qualia.terms import (
    ActKey, Consent, Mode, Outcome, QLevel, ReceiptStatus, Terms, TermsError,
)  # fmt: skip
from kenosis.registry import Review


def denied(reason: Denial):
    return pytest.raises(QualiaDenied, check=lambda e: e.reason is reason)


def test_i1_old_grant_does_not_open_recreated_ocean(live):
    async def play():
        s = Shore()
        key = await s.grant()
        await s.qualia.gather_ready(key)
        s.world.directory.close(s.space.ref)
        again = s.world.directory.open("OCEAN")
        assert again.ref.generation == 13
        s.world.enter(again, "G", "P")
        with denied(Denial.WRONG_SPACE):
            s.qualia.admit(key, "A-1", COLD)

    live(play)


def test_i2_consent_for_two_does_not_fit_three(live):
    async def play():
        s = Shore()
        two, three = s.terms("G", "P"), s.terms("G", "P", "L")
        assert two.revision == three.revision  # номер редакции одинаков, договоры разные
        s.qualia.propose(three)
        with denied(Denial.CONSENT_MISMATCH):
            s.qualia.accept(three.key, Consent("G", two.digest))

    live(play)


def test_i3_depth_does_not_widen_scope(live):
    async def play():
        s = Shore()
        with pytest.raises(TermsError):
            s.world.terms(s.space, "G", ["G", "P"], "memory.childhood")
        key = await s.grant()
        await s.qualia.gather_ready(key)
        with denied(Denial.OUT_OF_SCOPE):
            s.qualia.admit(key, "A-1", "pain.sharp")
        with denied(Denial.RUNTIME):
            s.qualia.propose(s.world.terms(s.space, "G", ["G", "P"], "affect.joy",
                                           level=QLevel.AFFECTIVE, grant_id="G-9"))  # fmt: skip

    live(play)


def test_i4_readiness_dies_with_revocation(live):
    async def play():
        s = Shore()
        key = await s.grant()
        await s.qualia.gather_ready(key)
        await s.qualia.revoke(key, "G")
        with denied(Denial.ENDED):
            s.qualia.admit(key, "A-1", COLD)

    live(play)


def test_i5_lost_receipt_is_never_replayed(live):
    async def play():
        s = Shore()
        key = await s.grant()
        s.world.links["P"].lose_receipts = True
        record = await s.qualia.share(key, "A-1", COLD)
        assert record.outcome is Outcome.IN_DOUBT
        assert s.qualia.admit(key, "A-1", COLD) is record  # повтор запроса — то же решение
        with denied(Denial.REPLAY):
            await s.qualia.carry_out(record.act.key)
        with denied(Denial.ACT_CONFLICT):
            s.qualia.admit(key, "A-1", COLD, scene_event_id="other")
        assert await s.qualia.query(record.act.key) is Outcome.RECEIPTS_COMPLETE
        assert len(s.p.subject.lived) == 1

    live(play)


def test_i6_exit_waits_for_nobody(live):
    async def play():
        s = Shore()
        key = await s.grant()
        s.g.hold(COLD, 0.8, duration_ms=60_000)
        act = asyncio.create_task(s.qualia.share(key, "A-1", COLD))
        await s.world.time.sleep(500)
        s.world.links["P"].down = True  # второй недоступен
        before = s.world.time.now
        leaving = asyncio.create_task(s.qualia.leave(s.space.ref, "G"))
        await asyncio.sleep(0)
        assert "G" not in s.space.members and s.world.time.now == before
        await leaving
        record = await act
        assert record.status_of("G") is ReceiptStatus.APPLIED
        assert record.status_of("P") is ReceiptStatus.UNKNOWN

    live(play)


def test_i6_subject_stops_without_coordinator(live):
    async def play():
        s = Shore()
        key = await s.grant()
        await s.qualia.gather_ready(key)
        s.p.stop()  # координатор об этом не знает и допускает акт
        record = await s.qualia.carry_out(s.qualia.admit(key, "A-1", COLD).act.key)
        assert record.status_of("P") is ReceiptStatus.NOT_APPLIED
        assert not s.p.subject.lived and not s.g.subject.lived  # в одиночку акт не начинается

    live(play)


def test_i7_i8_empty_connections_do_not_free_context(live):
    async def play():
        s = Shore()
        for who in "GPL":
            await s.qualia.leave(s.space.ref, who)
        assert s.qualia.review(s.space.ref) is Review.REVIEW_ONLY
        s.world.registry.online = False
        assert s.world.registry.candidates(s.space.ref) is None
        assert s.qualia.review(s.space.ref) is Review.HOLD
        s.world.registry.online = True
        s.world.registry.observe_context(s.space.ref, "left", responds=True)
        assert s.qualia.review(s.space.ref) is Review.PROTECT

    live(play)


def test_i9_journals_of_two_worlds_are_identical(live):
    async def play():
        async def world(realm):
            s = Shore(realm=realm)
            await s.qualia.share(await s.grant(), "A-1", COLD)
            shared = s.g.subject.lived[0].phenomenon is s.p.subject.lived[0].phenomenon
            return s.qualia.journal.entries, shared

        one, really = await world(SynapticRealm)
        two, mirrored = await world(MirrorRealm)
        assert one == two
        assert (really, mirrored) == (True, False)

    live(play)


def test_i10_source_and_author_of_memory_differ(live):
    async def play():
        s = Shore()
        await s.qualia.share(await s.grant(), "A-1", COLD)
        his, hers = s.g.subject.biography[0], s.p.subject.biography[0]
        assert (his.author, his.source) == ("G", "G")
        assert (hers.author, hers.source) == ("P", "G")
        assert not misattributed(hers, s.qualia.journal)
        assert misattributed(replace(hers, source="P"), s.qualia.journal)

    live(play)


# --- одновременность ---


@pytest.mark.parametrize("slow_ms", [20, 300, 900])
def test_common_act_starts_at_one_instant(live, slow_ms):
    async def play():
        s = Shore()
        s.world.links["P"].latency_ms = slow_ms
        await s.qualia.share(await s.grant(), "A-1", COLD)
        assert s.g.subject.lived[0].onset == s.p.subject.lived[0].onset

    live(play)


def test_no_common_present_means_nobody_felt_it_alone(live):
    async def play():
        s = Shore()
        s.world.links["P"].latency_ms = 3_000  # дальше окна общего настоящего
        record = await s.qualia.share(await s.grant(), "A-1", COLD)
        assert record.outcome is Outcome.IN_DOUBT
        assert not s.g.subject.lived and not s.p.subject.lived

    live(play)


def test_members_deliberate_in_parallel(live):
    async def play():
        s = Shore()
        s.g.deliberation_ms = s.p.deliberation_ms = 1_000
        await s.qualia.negotiate(s.terms())
        assert s.world.time.now == 1_000  # а не 2000

    live(play)


def test_one_apple_two_hands(live):
    async def play():
        s = Shore()
        s.space.put("apple", "стол")

        async def grab(who):
            seen = s.space.look(who, "apple")
            await s.world.time.sleep(10)
            s.space.change(who, "apple", seen.version, who, "берёт")

        results = await asyncio.gather(grab("G"), grab("P"), return_exceptions=True)
        assert sorted(r is None for r in results) == [False, True]

    live(play)


# --- договор и срок ---


def test_silence_is_not_consent(live):
    async def play():
        s = Shore()
        s.p.deliberation_ms = 10**9
        assert not await s.qualia.negotiate(s.terms())

    live(play)


def test_window_is_half_open_and_scene_pause_does_not_extend_it(live):
    async def play():
        s = Shore()
        key = await s.grant(max_acts=5)
        s.space.clock.pause()
        until = s.qualia.journal.grants[key].terms.valid_until
        await s.qualia.gather_ready(key)
        await s.world.time.sleep(until - s.qualia.clock.now)
        with denied(Denial.EXPIRED):
            s.qualia.admit(key, "A-1", COLD)

    live(play)


def test_restart_kills_grant_even_if_numbers_match(live):
    async def play():
        s = Shore()
        key = await s.grant()
        terms = s.qualia.journal.grants[key].terms
        s.world.restart_coordinator("E2", start=terms.valid_from + 1)
        await s.qualia.gather_ready(key)
        with denied(Denial.CLOCK_LOST):
            s.qualia.admit(key, "A-1", COLD)

    live(play)


def test_new_witness_needs_new_revision(live):
    async def play():
        s = Shore()
        key = await s.grant()
        s.world.subject("X")
        s.world.enter(s.space, "X")
        await s.qualia.gather_ready(key)
        with denied(Denial.UNDECLARED_WITNESS):
            s.qualia.admit(key, "A-1", COLD)

    live(play)


def test_crash_between_feeling_and_record_stays_unknown(live):
    async def play():
        s = Shore()
        s.p.crash_before_record = True
        record = await s.qualia.share(await s.grant(), "A-1", COLD)
        assert await s.qualia.query(record.act.key) is Outcome.IN_DOUBT
        assert len(s.p.subject.lived) == 1

    live(play)


def test_soul_seconds_seven_or_unknown(live):
    async def play():
        s = Shore()
        record = await s.qualia.share(await s.grant(), "A-1", COLD)
        time = soul_seconds([record])
        assert (time.acts, time.participants, time.total) == (1, 2, 7.0)

        silent = Shore()
        silent.world.subject("M", tempo=None)
        silent.world.enter(silent.space, "M")
        record = await silent.qualia.share(await silent.grant("G", "M"), "A-1", COLD)
        time = soul_seconds([record])
        assert (time.known, time.total) == (2.0, None)

    live(play)


SPEC_REQUEST = json.loads("""{
  "profile": "SYNAPSIS-DRAFT-1", "space_id": "FLN-04/OCEAN", "generation": 12,
  "session_id": "DEMO-042", "scene_members": ["GABRIEL", "PROVIDENCE", "LUCIFER"],
  "grant_id": "G-7", "revision": 3, "mode": "SYNAPSIS", "level": "Q-1", "source": "GABRIEL",
  "members": ["GABRIEL", "PROVIDENCE"], "scope": ["thermal.cold.right_hand"],
  "consents": [{"by": "GABRIEL", "role": "source_and_participant", "revision": 3}],
  "clock": "coordinator_monotonic_ms", "valid_from": 12000, "valid_until": 20000,
  "max_acts": 1, "record_payload": false, "replay": false}""")


def test_spec_request_is_accepted_as_written():
    terms = Terms.from_json(SPEC_REQUEST, "E1")
    assert terms.valid_until - terms.valid_from == 8_000
    assert terms.receivers == {"PROVIDENCE"}


@pytest.mark.parametrize("change", [
    {"level": "Q-5"}, {"level": "Q-0"}, {"clock": "scene"}, {"record_payload": True},
    {"replay": True}, {"source": "LUCIFER"}, {"scope": []}, {"valid_until": 12000},
])  # fmt: skip
def test_forbidden_requests(change):
    with pytest.raises(TermsError):
        Terms.from_json(SPEC_REQUEST | change, "E1")


def test_act_record_has_spec_fields(live):
    async def play():
        s = Shore()
        s.world.links["P"].lose_receipts = True
        record = await s.qualia.share(await s.grant(), "A-17", COLD, scene_event_id="WAVE-91")
        shown = s.qualia.act_json(record.act.key)
        assert list(shown) == [
            "session_id", "generation", "grant_id", "revision", "scene_event_id", "act_id",
            "root_act_id", "parent_act_id", "admit_index", "admitted_at", "receipts", "outcome",
            "payload_stored",
        ]  # fmt: skip
        assert shown["receipts"] == {"G": "APPLIED", "P": "UNKNOWN"}
        assert shown["outcome"] == "IN_DOUBT"

    live(play)


def test_payload_never_reaches_journal(live):
    async def play():
        s = Shore()
        s.g.hold(COLD, 0.4242)
        await s.qualia.share(await s.grant(), "A-1", COLD)
        assert "0.4242" not in repr(s.qualia.journal.entries)
        assert "0.42" not in repr(s.g.capture(COLD))

    live(play)


def test_reconstruction_keeps_causal_link(live):
    async def play():
        s = Shore()
        own = s.g.feel(COLD, 0.8)
        key = await s.grant(mode=Mode.RECONSTRUCTION)
        record = await s.qualia.share(key, "A-1", COLD, parent=own)
        assert record.act.participants == {"P"} and record.act.root == own
        assert isinstance(own, ActKey)
        assert s.g.subject.lived[-1].phenomenon is not s.p.subject.lived[-1].phenomenon

    live(play)


def test_permanent_doubt_holds_space_forever(live):
    """Следствие §6.4 и §8.2: неустранимое сомнение навсегда оставляет HOLD."""

    async def play():
        s = Shore()
        s.p.crash_before_record = True
        record = await s.qualia.share(await s.grant(), "A-1", COLD)
        for who in "GPL":
            await s.qualia.leave(s.space.ref, who)
        await s.world.time.sleep(10**9)
        assert await s.qualia.query(record.act.key) is Outcome.IN_DOUBT
        assert s.qualia.review(s.space.ref) is Review.HOLD

    live(play)
