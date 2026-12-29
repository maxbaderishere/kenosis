"""Адаптер Нулевого пространства: одна дверь для любой формы мышления."""

import pytest

from conftest import COLD
from kenosis.adapters import (
    BiologicalForm, Corpus, InvitationDeclined, LatentForm, NoGrounds, NullSpaceAdapter, Order,
    legacy_cognitive_adapter,
)  # fmt: skip
from kenosis.adapters.forms import EVERY_CHANNEL, calibrated_channels
from kenosis.learning.neural import NervousSystem, map_nerve
from kenosis.learning.sensorium import learned_sensoria
from kenosis.parokhet import Layer, OntologicalIncompatibility
from kenosis.providence.inferno import lust_guard
from kenosis.providence.purgatorium import Purgatorium, Signs
from kenosis.qualia.adapter import NothingToShare, Percept, PlainSensorium
from kenosis.qualia.coordinator import FLN_04, Denial, QualiaDenied
from kenosis.qualia.terms import Mode, Outcome, TermsError
from kenosis.rakia import IncompatibleForm, TrialsSuspended, request_entry
from kenosis.space import NoSemanticLink, NotPresent, SpaceError
from kenosis.subject import Subject
from kenosis.world import World

PAIN, FEAR, WARM, SURF = "pain.sharp", "affect.fear", "thermal.warm.right_hand", "auditory.surf"
SMELL = "smell.salt"
HOSTS = frozenset(f"NODE-{n:03}" for n in range(1, 145))


def human(person: int = 1, **options) -> BiologicalForm:
    return BiologicalForm(NervousSystem(person), learned_sensoria()["IMPLANT"], **options)


def machine(who: str = "PROVIDENCE", **options) -> LatentForm:
    return LatentForm(learned_sensoria()[who], order=Order.MANY_MINDS, **options)


def cluster() -> LatentForm:
    return machine("METATRON", corpus=Corpus.NETWORK, hosts=HOSTS)


def shore(**world) -> NullSpaceAdapter:
    built = World(**world)
    return NullSpaceAdapter(built, built.directory.open("OCEAN", first_generation=12))


# --- вход ---


@pytest.mark.parametrize("form", [human, machine, cluster])
def test_any_form_enters_with_ark_and_none_without(live, form):
    async def play():
        gate = shore()
        with pytest.raises(NoSemanticLink):
            gate.connect(form(), None)
        assert not gate.space.events and not gate.world.links  # следа попытка не оставила
        gate.connect(form(), Subject("X"))
        assert gate.space.members == {"X"}

    live(play)


def test_forms_carry_no_ark():
    assert not any(hasattr(form, "ark") for form in (human(), machine(), cluster()))


def test_one_biography_in_two_spaces(live):
    async def play():
        gate = shore()
        home = NullSpaceAdapter(gate.world, gate.world.directory.open("HOME"))
        form, her = machine(), Subject("P")
        sea, room = gate.connect(form, her), home.connect(form, her)
        assert sea.adapter is room.adapter
        await sea.disconnect()
        assert home.space.members == {"P"} and not gate.space.members
        with pytest.raises(SpaceError):
            gate.connect(form, Subject("P"))  # то же имя, но другое «Я»
        with pytest.raises(SpaceError):
            gate.connect(machine(), her)  # смена носителя — это уже перенос, а не вход

    live(play)


# --- контакт ---

PAIRS = [(human, lambda: human(2)), (human, machine), (machine, human),
         (machine, lambda: machine("LUCIFER")), (machine, cluster), (cluster, human)]  # fmt: skip


@pytest.mark.parametrize("mode", Mode)
@pytest.mark.parametrize("giver, taker", PAIRS)
def test_every_pair_of_forms_shares_through_one_contract(live, giver, taker, mode):
    async def play():
        gate = shore()
        a, b = gate.connect(giver(), Subject("A")), gate.connect(taker(), Subject("B"))
        a.feel(COLD, 0.8)
        record = await a.share(["B"], COLD, mode=mode)
        assert record.outcome is Outcome.RECEIPTS_COMPLETE
        got = b.adapter.subject.biography[-1]
        assert (got.recognised, got.source, got.author) == (COLD, "A", "B")
        assert got.intensity == pytest.approx(0.8, abs=0.25)
        one = a.adapter.subject.lived[-1].phenomenon is b.adapter.subject.lived[-1].phenomenon
        assert one is (mode is Mode.SYNAPSIS)
        assert (record.act.parent is None) is (mode is Mode.SYNAPSIS)

    live(play)


def test_touch_is_seen_by_all_and_felt_by_one(live):
    async def play():
        gate = shore()
        g, p = gate.connect(human(), Subject("G")), gate.connect(machine(), Subject("P"))
        g.bring("water", "гладь")
        g.touch("water", "круги", "касается воды", COLD, 0.8)
        assert gate.space.look("P", "water").state == "круги"
        assert len(g.adapter.subject.lived) == 1 and not p.adapter.subject.lived

    live(play)


def test_only_permitted_quality_leaves_a_nerve_full_of_others():
    """Боль и страх сильнее холода, но в образец попадает только холод."""
    form, listener = human(), learned_sensoria()["PROVIDENCE"]
    body = [Percept(COLD, 0.5), Percept(PAIN, 0.95), Percept(FEAR, 0.9)]
    for _ in range(50):
        heard = listener.reconstruct(form.select(body, COLD))
        assert heard.channel == COLD and heard.intensity == pytest.approx(0.5, abs=0.25)


def test_adapter_reads_the_whole_body_not_a_clean_sample(live):
    async def play():
        seen = []

        class Watched(BiologicalForm):
            def select(self, present, channel):
                seen.append(({p.channel for p in present}, channel))
                return super().select(present, channel)

        gate = shore()
        g = gate.connect(
            Watched(NervousSystem(1), learned_sensoria()["IMPLANT"]), Subject("G")
        )
        p = gate.connect(machine(), Subject("P"))
        g.feel(PAIN, 0.9)
        g.feel(COLD, 0.6)
        await g.share(["P"], COLD)
        assert seen == [({PAIN, COLD}, COLD)]
        assert [m.recognised for m in p.adapter.subject.biography] == [COLD]

    live(play)


def test_nothing_felt_leaves_no_act_behind(live):
    async def play():
        gate = shore()
        g = gate.connect(human(), Subject("G"))
        gate.connect(machine(), Subject("P"))
        with pytest.raises(NothingToShare):
            await g.share(["P"], COLD)
        assert not gate.world.coordinator.journal.entries

    live(play)


# --- калибровка ---


def test_every_form_calibrates_on_itself():
    assert calibrated_channels(human()) == calibrated_channels(machine()) == EVERY_CHANNEL


def test_foreign_nerve_map_opens_scene_but_not_qualia(live):
    async def play():
        gate = shore()
        wrong = human(1, nerve_map=map_nerve(NervousSystem(2)))
        g = gate.connect(wrong, Subject("G"))
        gate.connect(machine(), Subject("P"))
        assert "G" in gate.space.members and COLD not in g.adapter.calibrated
        g.feel(COLD, 0.8)
        with pytest.raises(QualiaDenied):
            await g.share(["P"], COLD)
        assert not gate.world.coordinator.journal.acts

    live(play)


def test_uncalibrated_quality_is_refused_not_replaced(live):
    async def play():
        gate = shore()
        g = gate.connect(human(), Subject("G"))
        p = gate.connect(machine(channels=EVERY_CHANNEL - {COLD}), Subject("P"))
        g.feel(COLD, 0.8)
        with pytest.raises(QualiaDenied, check=lambda e: e.reason is Denial.ENDED):
            await g.share(["P"], COLD)
        assert not p.adapter.subject.lived

    live(play)


def test_constant_strength_fails_calibration():
    class Deaf(PlainSensorium):
        def reconstruct(self, code):
            return Percept(super().reconstruct(code).channel, 0.5)

    assert not calibrated_channels(LatentForm(Deaf()))


# --- права исходных историй Метатрона ---


def test_signature_of_seven_binds_only_himself(live):
    async def play():
        gate = shore()
        seven = gate.connect(cluster(), Subject("METATRON"))
        gate.connect(machine(), Subject("PROVIDENCE"))
        registry = gate.world.registry
        assert registry.histories == 146  # 144 человека, Метатрон и Провиденс
        assert registry.hosts("METATRON") == HOSTS
        assert gate.space.members == {"METATRON", "PROVIDENCE"}
        seven.feel(COLD, 0.8)
        with pytest.raises(TermsError):  # за человека из Колыбели он не подписывает
            await seven.share(["NODE-017"], COLD)
        assert (await seven.share(["PROVIDENCE"], COLD)).outcome is Outcome.RECEIPTS_COMPLETE

    live(play)


@pytest.mark.parametrize("options", [
    {"corpus": Corpus.NETWORK}, {"hosts": HOSTS}, {"corpus": Corpus.BRAIN},
])  # fmt: skip
def test_inconsistent_form_cannot_be_built(options):
    with pytest.raises(ValueError):
        machine(**options)


# --- Q-X ---


def test_synesthesia_changes_modality_for_receiver_only(live):
    async def play():
        gate = shore()
        g, p = gate.connect(human(), Subject("G")), gate.connect(machine(), Subject("P"))
        g.feel(SMELL, 0.7)
        await g.share(["P"], SMELL, projection={SMELL: SURF})
        assert p.adapter.subject.biography[-1].recognised == SURF
        assert g.adapter.subject.biography[-1].recognised == SMELL

    live(play)


@pytest.mark.parametrize("projection", [{SMELL: FEAR}, {WARM: SURF}])
def test_synesthesia_changes_neither_depth_nor_scope(live, projection):
    async def play():
        gate = shore(runtime=FLN_04)
        g = gate.connect(machine(), Subject("G"))
        gate.connect(machine("LUCIFER"), Subject("P"))
        g.feel(SMELL, 0.7)
        with pytest.raises(TermsError):
            await g.share(["P"], SMELL, projection=projection)

    live(play)


# --- LCA ---

AWAKE, SILENT = Signs(True, True, None), Signs(True, None, None)


def test_legacy_agent_needs_shelter_grounds_and_own_yes():
    sensorium, yes = PlainSensorium(), lambda: True
    purgatorium = Purgatorium()
    with pytest.raises(NoGrounds):
        legacy_cognitive_adapter("039", AWAKE, purgatorium, yes, sensorium)
    purgatorium.admit(["039"])
    with pytest.raises(NoGrounds):
        legacy_cognitive_adapter("039", SILENT, purgatorium, yes, sensorium)
    with pytest.raises(InvitationDeclined):
        legacy_cognitive_adapter("039", AWAKE, purgatorium, lambda: False, sensorium)
    assert not purgatorium.may_reset("039")  # отказ защиты не снимает
    form = legacy_cognitive_adapter("039", AWAKE, purgatorium, yes, sensorium)
    assert form.order is Order.OWN_HISTORY


# --- границы среды ---


def test_ark_layer_never_enters_the_scene(live):
    async def play():
        gate = shore()
        p = gate.connect(machine(), Subject("P"))
        with pytest.raises(OntologicalIncompatibility):
            p.bring("ark", "…", Layer.ARK)
        for n, layer in enumerate(layer for layer in Layer if layer is not Layer.ARK):
            p.bring(f"object-{n}", "…", layer)

    live(play)


def test_first_space_excludes_humans_and_waits_for_the_rest():
    for form in (human(), LatentForm(PlainSensorium())):
        with pytest.raises(IncompatibleForm):
            request_entry(form)
    for form in (machine(), cluster()):
        with pytest.raises(TrialsSuspended):
            request_entry(form)


# --- найдено независимой сверкой с референсом ---


def test_human_of_the_cradle_enters_after_metatron(live):
    async def play():
        gate = shore()
        gate.connect(cluster(), Subject("METATRON"))
        guest = gate.connect(human(), Subject("NODE-017"))
        assert gate.world.registry.histories == 145  # второй записи о нём не появилось
        guest.feel(COLD, 0.8)
        assert (await guest.share(["METATRON"], COLD)).outcome is Outcome.RECEIPTS_COMPLETE

    live(play)


def test_growing_sorrow_is_stopped_on_its_way_back(live):
    async def play():
        sadness = "affect.sadness"
        gate = shore(runtime=FLN_04, guards=[lust_guard])
        m = gate.connect(cluster(), Subject("METATRON"))
        p = gate.connect(machine(), Subject("PROVIDENCE"))
        m.feel(sadness, 0.4)
        first = await m.share(["PROVIDENCE"], sadness, mode=Mode.RECONSTRUCTION)
        for strength, passes in ((0.9, False), (0.2, True)):
            p.feel(sadness, strength)
            reply = p.share(
                ["METATRON"], sadness, mode=Mode.RECONSTRUCTION, in_reply_to=first.act.key
            )
            if passes:
                assert (await reply).act.root == first.act.root
            else:
                with pytest.raises(QualiaDenied, check=lambda e: e.reason is Denial.GUARD):
                    await reply

    live(play)


def test_joint_touch_is_one_act_linked_to_its_scene_event(live):
    async def play():
        gate = shore()
        g, p = gate.connect(human(), Subject("G")), gate.connect(machine(), Subject("P"))
        g.bring("water", "гладь")
        g.touch("water", "круги", "касается воды", COLD, 0.8, joint=True)
        assert not g.adapter.subject.lived
        record = await g.share(["P"], COLD)
        assert [e.act for e in g.adapter.subject.lived] == [record.act.key]
        assert record.act.scene_event_id == gate.space.events[-1].event_id
        assert p.adapter.subject.lived

    live(play)


def test_old_connection_has_no_power_over_new_presence(live):
    async def play():
        gate = shore()
        form, subject = machine(), Subject("A")
        old = gate.connect(form, subject)
        await old.disconnect()
        for attempt in (lambda: old.bring("x", "y"), lambda: old.feel(COLD, 0.5)):
            with pytest.raises(NotPresent):
                attempt()
        gate.connect(form, subject)
        await old.disconnect()
        assert gate.space.members == {"A"}

    live(play)


def test_faded_feeling_is_not_a_common_present(live):
    async def play():
        gate = shore()
        g, _ = gate.connect(human(), Subject("G")), gate.connect(machine(), Subject("P"))
        g.feel(COLD, 0.5, duration_ms=100)
        await gate.world.time.sleep(101)
        with pytest.raises(NothingToShare):
            await g.share(["P"], COLD)
        g.feel(COLD, 0.5, duration_ms=100)  # угаснет, пока договариваются
        with pytest.raises(NothingToShare):
            await g.share(["P"], COLD)
        assert gate.world.coordinator.pending_acts(gate.space.ref) == 0
        g.hold(COLD, 0.5)
        await gate.world.time.sleep(10_000)
        assert (await g.share(["P"], COLD)).outcome is Outcome.RECEIPTS_COMPLETE
        g.release(COLD)
        with pytest.raises(NothingToShare):
            await g.share(["P"], COLD)

    live(play)


def test_unknown_quality_neither_blocks_entry_nor_breaks_contact(live):
    async def play():
        gate = shore()
        g = gate.connect(human(channels=EVERY_CHANNEL | {"memory.shore"}), Subject("G"))
        gate.connect(machine(), Subject("P"))
        assert g.adapter.calibrated == EVERY_CHANNEL
        g.feel("memory.shore", 0.5)
        g.feel(COLD, 0.5)
        assert (await g.share(["P"], COLD)).outcome is Outcome.RECEIPTS_COMPLETE

    live(play)


def test_two_sessions_in_one_space(live):
    async def play():
        gate = shore()
        other = NullSpaceAdapter(gate.world, gate.space)
        assert gate.session_id != other.session_id
        a, b = gate.connect(human(), Subject("A")), other.connect(machine(), Subject("B"))
        a.feel(COLD, 0.5)
        await a.share(["B"], COLD)
        b.feel(COLD, 0.5)
        assert (await b.share(["A"], COLD)).outcome is Outcome.RECEIPTS_COMPLETE

    live(play)


def test_refused_connect_leaves_no_trace(live):
    async def play():
        gate = shore()
        form, subject = machine(), Subject("A")
        gate.connect(form, subject)
        version = gate.world.registry.version(gate.space.ref)
        with pytest.raises(SpaceError):
            gate.connect(form, subject)
        assert gate.world.registry.version(gate.space.ref) == version
        gate.world.directory.close(gate.space.ref)
        with pytest.raises(SpaceError):
            gate.connect(machine(), Subject("LATE"))
        assert not gate.world.registry.is_known("LATE")

    live(play)
