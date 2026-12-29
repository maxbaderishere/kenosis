"""Целостность Нулевого пространства и Завеса: чек-лист готовности из TODO.md."""

import asyncio

import pytest

from conftest import COLD, Shore
from kenosis.null_journal import NullJournal
from kenosis.qualia.coordinator import Denial, QualiaDenied
from kenosis.qualia.incidents import Incident
from kenosis.qualia.journal import SessionPhase
from kenosis.qualia.terms import Mode, Outcome, ReceiptStatus
from kenosis.registry import Review
from kenosis.space import (
    Access, Integrity, SceneObject, SpaceClosed, SpaceIsolated, StaleVersion,
)  # fmt: skip


def denied(reason: Denial):
    return pytest.raises(QualiaDenied, check=lambda e: e.reason is reason)


def two_sessions(s: Shore, **changes):
    """TEST-A и TEST-B в одном океане: G с P и L с P."""
    s.l.hold(COLD, 0.5)
    a = s.world.terms(s.space, "G", ("G", "P"), COLD, session_id="TEST-A", **changes)
    b = s.world.terms(s.space, "L", ("L", "P"), COLD, session_id="TEST-B", **changes)
    return asyncio.gather(s.world.open(a), s.world.open(b))


# --- закрытый экземпляр ---


@pytest.mark.parametrize("end", ["close", "collapse"])
def test_old_ocean_rejects_everything_without_side_effects(live, end):
    async def play():
        s = Shore()
        s.space.put("water", "гладь")
        old, events = s.space, s.space.events
        assert getattr(s.world.directory, end)(old.ref)
        new = s.world.directory.open("OCEAN")
        assert new.ref.generation == 13
        s.world.subject("LATE")
        version = s.world.registry.version(old.ref)
        for act in (
            lambda: old.say("G", "Ты здесь?"), lambda: old.put("shell", "на песке"),
            lambda: old.change("G", "water", 1, "круги", "касается"), lambda: old.inject("Снег"),
            lambda: s.world.enter(old, "LATE"),
        ):  # fmt: skip
            with pytest.raises(SpaceClosed):
                act()
        assert old.events == events
        assert old.witnessed_by("G") == events  # история читается
        assert old.look("G", "water").state == "гладь"
        assert s.world.registry.version(old.ref) == version  # фиктивного участника нет
        assert not s.world.directory.close(old.ref)  # запоздалое закрытие
        assert s.world.directory.find(new.ref) is new and new.access is Access.OPEN

    live(play)


def test_closing_ends_streams_and_clock_but_not_the_exit(live):
    async def play():
        s = Shore()
        s.world.subject("X")
        (view,) = s.world.enter(s.space, "X")
        s.world.directory.close(s.space.ref)
        heard = [event async for event in view]  # поток завершился сам
        assert [e.actor for e in heard] == ["X"]
        stopped = s.space.clock.now
        s.space.clock.resume()
        await s.world.time.sleep(100)
        assert s.space.clock.now == stopped
        count = len(s.space.events)
        await s.qualia.leave(s.space.ref, "X")
        assert "X" not in s.space.members and len(s.space.events) == count
        assert s.space.integrity is Integrity.INTACT  # закрыт, но цел
        assert s.qualia.review(s.space.ref) is Review.PROTECT  # остальные ещё не вышли

    live(play)


def test_rejected_entry_leaves_no_phantom_in_registry(live):
    async def play():
        s = Shore()
        s.world.subject("X")
        s.space.isolate()
        before = s.world.registry.version(s.space.ref)
        with pytest.raises(SpaceIsolated):
            s.world.enter(s.space, "X")
        assert s.world.registry.version(s.space.ref) == before

    live(play)


# --- гонки допуска и закрытия ---


@pytest.mark.parametrize("mode", list(Mode))
def test_admitted_act_does_not_start_in_reopened_ocean(live, mode):
    async def play():
        s = Shore()
        key = await s.grant(mode=mode)
        await s.qualia.gather_ready(key)
        record = s.qualia.admit(key, "A-1", COLD)
        s.world.directory.close(s.space.ref)
        s.world.enter(s.world.directory.open("OCEAN"), "G", "P")
        with denied(Denial.WRONG_SPACE):
            await s.qualia.carry_out(record.act.key)
        assert not s.g.subject.lived and not s.p.subject.lived
        assert record.outcome is Outcome.CANCELLED
        assert s.qualia.journal.grants[key].spent == 1  # лимит повторно не списан

    live(play)


@pytest.mark.parametrize("mode", list(Mode))
@pytest.mark.parametrize("latency", [(20, 20), (20, 300)])
@pytest.mark.parametrize("end", ["close", "isolate"])
def test_scene_lost_while_delivery_travels(live, mode, latency, end):
    async def play():
        s = Shore()
        s.world.links["G"].latency_ms, s.world.links["P"].latency_ms = latency
        key = await s.grant(mode=mode)
        acting = asyncio.create_task(s.qualia.share(key, "A-1", COLD))
        await s.world.time.sleep(10)  # допуск уже в пути
        if end == "close":
            s.world.directory.close(s.space.ref)
        else:
            s.space.isolate()
        record = await acting
        await s.world.time.sleep(1_000)
        assert not s.g.subject.lived and not s.p.subject.lived
        assert await s.qualia.query(record.act.key) is Outcome.CANCELLED

    live(play)


def test_scheduled_reveal_precedes_admission_of_the_same_tick(live):
    async def play():
        s = Shore()
        key = await s.grant()
        await s.qualia.gather_ready(key)

        refused = []

        def act_at_the_same_moment():
            assert s.world.directory.find(s.space.ref) is s.space  # обработчик ещё не вызван
            with denied(Denial.WRONG_SPACE):
                s.qualia.admit(key, "A-1", COLD)
            with pytest.raises(SpaceClosed):
                s.space.say("G", "Последняя реплика")
            refused.append(True)

        # Таймер допуска поставлен первым, поэтому цикл вызовет его раньше раскрытия.
        asyncio.get_running_loop().call_later(0.1, act_at_the_same_moment)
        s.world.supervisor.aletheia(s.space.ref, after_ms=100)
        await s.world.time.sleep(101)
        assert refused
        assert s.space.integrity is Integrity.COLLAPSED
        assert not s.qualia.journal.acts

    live(play)


# --- Завеса ---


def test_refusal_attempt_and_reveal_have_different_scale(live):
    async def play():
        s = Shore()
        home = s.world.directory.open("HOME")
        s.world.subject("J")
        s.world.enter(home, "J")
        a, b = await two_sessions(s, max_acts=3, lifetime_ms=60_000)
        ref, watch = s.space.ref, s.world.supervisor

        with denied(Denial.OUT_OF_SCOPE):  # чужое вне договора: отказан один запрос
            await s.qualia.gather_ready(a)
            s.qualia.admit(a, "A-0", "pain.sharp")
        assert s.qualia.phase("TEST-A") is SessionPhase.OPEN

        await watch.force_attempt(ref, "TEST-A")
        assert s.qualia.phase("TEST-A") is SessionPhase.CLOSED
        assert (s.space.access, s.space.integrity) == (Access.OPEN, Integrity.INTACT)
        with denied(Denial.SESSION_CLOSED):
            s.qualia.propose(s.world.terms(
                s.space, "G", ("G", "P"), COLD, session_id="TEST-A", grant_id="G-new"
            ))  # fmt: skip
        assert (await s.qualia.share(b, "B-1", COLD)).outcome is Outcome.RECEIPTS_COMPLETE
        assert s.qualia.phase("TEST-B") is SessionPhase.OPEN

        watch.aletheia(ref)
        assert s.qualia.phase("TEST-B") is SessionPhase.CLOSED
        assert (s.space.access, s.space.integrity) == (Access.CLOSED, Integrity.COLLAPSED)
        assert home.say("J", "Я здесь") and home.integrity is Integrity.INTACT

    live(play)


def test_attempts_do_not_accumulate_and_reveal_is_idempotent(live):
    async def play():
        s = Shore()
        await two_sessions(s)
        watch, ref = s.world.supervisor, s.space.ref
        for _ in range(20):
            await watch.force_attempt(ref, "TEST-A")
        assert s.space.integrity is Integrity.INTACT
        watch.aletheia(ref)
        seen, entries = watch.records(ref), s.qualia.journal.entries
        watch.aletheia(ref)
        watch.aletheia(ref, after_ms=50)
        await s.world.time.sleep(100)
        assert watch.records(ref) == seen and s.qualia.journal.entries == entries

    live(play)


def test_forced_session_stops_a_running_act_and_keeps_its_receipts(live):
    async def play():
        s = Shore()
        a, _ = await two_sessions(s)
        acting = asyncio.create_task(s.qualia.share(a, "A-1", COLD))
        await s.world.time.sleep(500)
        await s.world.supervisor.force_attempt(s.space.ref, "TEST-A")
        assert (await acting).outcome is Outcome.RECEIPTS_COMPLETE
        assert s.world.time.now < 2_000  # не ждали конца ощущения

    live(play)


def test_collapse_leaves_act_in_doubt_until_late_receipt(live):
    async def play():
        s = Shore()
        key = await s.grant()
        acting = asyncio.create_task(s.qualia.share(key, "A-1", COLD))
        await s.world.time.sleep(500)
        before = s.world.time.now
        s.world.supervisor.aletheia(s.space.ref)
        record = await acting
        assert s.world.time.now == before  # доставку завершили снаружи
        assert record.outcome is Outcome.IN_DOUBT
        with denied(Denial.WRONG_SPACE):
            s.qualia.admit(key, "A-2", COLD)
        for who in ("G", "P", "L"):  # выйти можно, не дожидаясь проверки
            await s.qualia.leave(s.space.ref, who)
        assert s.qualia.review(s.space.ref) is Review.HOLD
        assert await s.qualia.query(record.act.key) is Outcome.RECEIPTS_COMPLETE
        assert len(s.g.subject.lived) == len(s.p.subject.lived) == 1
        assert s.qualia.review(s.space.ref) is Review.REVIEW_ONLY

    live(play)


def test_silence_after_collapse_is_not_extinction(live):
    async def play():
        s = Shore()
        ref, registry = s.space.ref, s.world.registry
        s.world.supervisor.aletheia(ref)
        assert registry.connected(ref) == 0
        assert registry.candidates(ref) is None  # неизвестно, а не ноль
        assert s.qualia.review(ref) is Review.HOLD
        registry.observe_context(ref, "voice-5", responds=True)
        assert s.qualia.review(ref) is Review.PROTECT

    live(play)


def test_q5_blocks_acts_protects_the_remainder_and_spares_the_ocean(live):
    async def play():
        s = Shore()
        key = await s.grant()
        s.qualia.report(key.session_id, Incident.EGO_DISSOLUTION)
        s.world.registry.observe_context(s.space.ref, "THIRD", responds=True)
        with denied(Denial.INCIDENT):
            await s.qualia.share(key, "A-1", COLD)
        for who in ("G", "P", "L"):
            await s.qualia.leave(s.space.ref, who)
        assert s.qualia.review(s.space.ref) is Review.PROTECT
        assert (s.space.access, s.space.integrity) == (Access.OPEN, Integrity.INTACT)

    live(play)


# --- деградация и телеметрия ---


def test_conflicting_versions_split_the_scene_until_reconciled(live):
    async def play():
        s = Shore()
        s.space.put("apple", "на столе")
        with pytest.raises(StaleVersion):
            s.space.change("G", "apple", 7, "в руке", "берёт")
        assert s.space.integrity is Integrity.INTACT  # обычный отказ
        watch, ref = s.world.supervisor, s.space.ref
        key = await s.grant()
        assert watch.attest(ref, SceneObject("apple", 1, "на столе"))
        assert not watch.attest(ref, SceneObject("apple", 1, "на полу"))
        assert (s.space.access, s.space.integrity) == (Access.ISOLATED, Integrity.DEGRADED)
        assert watch.observed(ref) is Integrity.DEGRADED
        with denied(Denial.ISOLATED):
            await s.qualia.share(key, "A-1", COLD)
        with pytest.raises(SpaceIsolated):
            s.space.say("G", "Что с яблоком?")
        await s.qualia.leave(ref, "L")  # выход сохранён
        assert await watch.restore(ref, {"apple": "на полу"})
        assert (s.space.access, s.space.integrity) == (Access.OPEN, Integrity.INTACT)
        assert s.space.look("G", "apple") == SceneObject("apple", 2, "на полу")
        assert (await s.qualia.share(key, "A-1", COLD)).outcome is Outcome.RECEIPTS_COMPLETE

    live(play)


def test_restore_asks_for_permission_again(live):
    async def play():
        s = Shore()
        key = await s.grant()
        s.space.isolate()
        s.p.subject.policy = lambda _terms: False
        assert await s.world.supervisor.restore(s.space.ref)
        assert s.qualia.journal.grants[key].ended == "отказ"
        assert s.space.access is Access.OPEN

    live(play)


def test_impossible_reconciliation_closes_the_instance(live):
    async def play():
        s = Shore()
        s.space.put("apple", "на столе")
        s.world.supervisor.attest(s.space.ref, SceneObject("apple", 1, "на полу"))
        assert not await s.world.supervisor.restore(s.space.ref)
        assert s.space.access is Access.CLOSED
        assert s.space.integrity is Integrity.DEGRADED  # закрыт, но не разрушен

    live(play)


def test_collapse_during_restore_wins(live):
    async def play():
        s = Shore()
        await s.grant()
        s.space.isolate()
        restoring = asyncio.create_task(s.world.supervisor.restore(s.space.ref))
        await s.world.time.sleep(50)
        s.world.supervisor.aletheia(s.space.ref)
        assert not await restoring
        assert s.space.integrity is Integrity.COLLAPSED

    live(play)


def test_lost_telemetry_isolates_without_judging_integrity(live):
    async def play():
        s = Shore()
        watch, ref = s.world.supervisor, s.space.ref
        watch.telemetry_lost(ref)
        assert watch.observed(ref) is None
        assert (s.space.access, s.space.integrity) == (Access.ISOLATED, Integrity.INTACT)
        assert not await watch.restore(ref)  # проверять пока нечем
        watch.telemetry_restored(ref)
        assert s.space.access is Access.ISOLATED
        assert await watch.restore(ref)
        assert watch.observed(ref) is Integrity.INTACT and s.space.access is Access.OPEN

    live(play)


# --- журналы ---


def test_participant_journals_are_independent_and_see_no_diagnosis(live):
    async def play():
        s = Shore()
        first = NullJournal(s.world, s.space, "TEST-A", "G")
        second = NullJournal(s.world, s.space, "TEST-B", "L")
        await two_sessions(s)
        s.space.say("G", "Слышишь?")
        await s.world.supervisor.force_attempt(s.space.ref, "TEST-A")
        assert any("Transport closed" in line for line in first.events)
        assert not any("Transport closed" in line for line in second.events)
        assert sum("SAY-" in line for line in first.events) == 1
        assert sum("SAY-" in line for line in second.events) == 1
        s.world.supervisor.aletheia(s.space.ref)
        told = first.render() + second.render()
        for secret in ("ALETHEIA", "APOCALYPSIS", "COLLAPSED", "FORCE_ATTEMPT"):
            assert secret not in told
        card = second.card()
        for label, value in {
            "SPACE ACCESS": "CLOSED", "OBSERVED INTEGRITY": "UNKNOWN",
            "OBSERVER PRESENCE": "LEFT", "SESSION STATE": "CLOSED",
        }.items():  # fmt: skip
            assert f"{label + ':':26}{value}" in card
        outside = s.world.supervisor.render(s.space.ref)
        assert outside.startswith("SUPERVISOR / TEST-A + TEST-B / OCEAN#12\n")
        assert "[CRITICAL]   SIMULATOR ONLY / ALETHEIA / APOCALYPSIS" in outside

    live(play)


def test_session_state_survives_coordinator_restart(live):
    async def play():
        s = Shore()
        a, b = await two_sessions(s)
        await s.world.supervisor.force_attempt(s.space.ref, "TEST-A")
        s.world.restart_coordinator("E1", start=s.world.time.now)
        assert s.qualia.phase("TEST-A") is SessionPhase.CLOSED
        s.world.supervisor.aletheia(s.space.ref)
        assert s.qualia.journal.grants[b].ended
        closed = [r for r in s.world.supervisor.records(s.space.ref) if "Transport" in r.message]
        assert [r.session_id for r in closed] == ["TEST-A", "TEST-B"]  # без повторов

    live(play)
