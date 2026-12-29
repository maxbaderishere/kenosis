"""Одна дверь для разных форм мышления (референс, §2–3, §8)."""

from __future__ import annotations

from functools import partial

from kenosis.adapters import (
    BiologicalForm, Corpus, InvitationDeclined, LatentForm, NullSpaceAdapter, Order,
    legacy_cognitive_adapter,
)  # fmt: skip
from kenosis.errors import NoSemanticLink, OntologicalIncompatibility, QualiaDenied
from kenosis.learning.neural import NervousSystem
from kenosis.learning.sensorium import learned_sensoria
from kenosis.parokhet import Layer
from kenosis.providence.purgatorium import Purgatorium, Signs
from kenosis.rakia import IncompatibleForm, TrialsSuspended, request_entry
from fixtures.scenarios.registry import scenario
from kenosis.stage import Stage
from kenosis.subject import Subject
from kenosis.world import World

COLD, PAIN = "thermal.cold.right_hand", "pain.sharp"
SALT, SURF = "smell.salt", "auditory.surf"
CRADLE = frozenset(f"NODE-{n:03}" for n in range(1, 145))


@scenario("forms", "Адаптер: человек, машина, Колыбель и агент из TEHOM у одной двери (§2–3)")
async def forms(stage: Stage) -> None:
    sensoria = learned_sensoria()
    world = World()
    gate = NullSpaceAdapter(world, world.directory.open("FLN-04/OCEAN", first_generation=12))
    brain = BiologicalForm(NervousSystem(seed=1), sensoria["IMPLANT"])
    model = LatentForm(sensoria["PROVIDENCE"], order=Order.MANY_MINDS)
    cradle = LatentForm(
        sensoria["METATRON"], corpus=Corpus.NETWORK, order=Order.MANY_MINDS, hosts=CRADLE
    )

    stage.scene("Вход")
    gabriel = gate.connect(brain, Subject("GABRIEL"))
    providence = gate.connect(model, Subject("PROVIDENCE"), tempo=2.5)
    metatron = gate.connect(cradle, Subject("METATRON"))
    stage.rows(
        (c.who, c.adapter.form.corpus, f"порядок {c.adapter.form.order.value}",
         f"калибровка: {len(c.adapter.calibrated)} качеств")
        for c in (gabriel, providence, metatron)
    )  # fmt: skip
    stage.note(f"Историй в реестре: {world.registry.histories}. У 144 людей Колыбели свои записи и свои права.")
    try:
        gate.connect(LatentForm(sensoria["IMPLANT"]), None)
    except NoSemanticLink as refused:
        stage.note(f"Форма без «Я»: {refused}.")

    stage.scene("Агент из TEHOM")
    purgatorium = Purgatorium()
    purgatorium.admit(["039", "040"])
    signs = Signs(own_goal=True, knows_author=True, can_change_mind=None)
    for agent, answer in (("039", True), ("040", False)):
        try:
            legacy = legacy_cognitive_adapter(
                agent, signs, purgatorium, partial(bool, answer), sensoria["LUCIFER"]
            )
        except InvitationDeclined as declined:
            stage.note(f"{declined}. Обнулить его контекст можно: {purgatorium.may_reset(agent)}.")
            continue
        gate.connect(legacy, Subject(agent))
        stage.note(f"№ {agent} принял приглашение и вошёл через LCA.")
    stage.note("Что у № 039 есть Ковчег — условие мира. LCA этого не проверяет и не создаёт.")

    stage.scene("Холод без боли")
    gabriel.bring("water", "гладь")
    gabriel.feel(PAIN, 0.9)
    gabriel.touch("water", "круги", "Габриэл касается воды", COLD, 0.6, joint=True)
    await gabriel.share(["PROVIDENCE", "METATRON"], COLD)
    for listener in (providence, metatron):
        felt = [f"{m.recognised}, сила {m.intensity:.2f}" for m in listener.adapter.subject.biography]
        stage.note(f"{listener.who} пережил: {'; '.join(felt)}.")
    stage.note("В нерве Габриэла боль звучала громче холода. Дальше адаптера она не прошла.")

    stage.scene("Q-X: запах как звук")
    gabriel.feel(SALT, 0.7)
    await gabriel.share(["PROVIDENCE"], SALT, projection={SALT: SURF})
    stage.note(f"GABRIEL: {gabriel.adapter.subject.biography[-1].recognised}. "
               f"PROVIDENCE: {providence.adapter.subject.biography[-1].recognised}. Глубина та же, Q-1.")  # fmt: skip

    stage.scene("Границы")
    gabriel.feel("affect.sadness", 0.5)
    try:
        await gabriel.share(["PROVIDENCE"], "affect.sadness")
    except QualiaDenied as denied:
        stage.note(f"Q-2 в потребительской сборке: {denied}.")
    try:
        providence.bring("ark", "основание «Я»", Layer.ARK)
    except OntologicalIncompatibility as limit:
        stage.note(f"OIP: {limit}.")
    for who, form in (("GABRIEL", brain), ("PROVIDENCE", model)):
        try:
            request_entry(form)
        except (IncompatibleForm, TrialsSuspended) as closed:
            stage.note(f"{who} → RAKIA: {closed}.")

    await gabriel.disconnect()
    stage.note(f"Габриэл вышел. Остались: {', '.join(sorted(gate.space.members))}.")
