"""Человек, искусственный разум и языковая модель у входа в Нулевое пространство."""

from __future__ import annotations

from kenosis.errors import NoSemanticLink
from kenosis.learning.neural import NervousSystem, NeuralInterface, map_nerve
from kenosis.learning.sensorium import learned_sensoria
from fixtures.scenarios.protocol import COLD, ocean
from fixtures.scenarios.registry import scenario
from kenosis.stage import Stage
from kenosis.world import World

SURF = "auditory.surf"
BOTH = ("HUMAN", "PROVIDENCE")


@scenario("contact", "Человек и Провиденс: прослойка между нервом и LCP (§6.2)")
async def contact(stage: Stage) -> None:
    sensoria = learned_sensoria()
    nerves, stranger = NervousSystem(seed=1), NervousSystem(seed=2)

    for title, mapped in (("Карта нерва снята с другого", stranger), ("Своя карта", nerves)):
        stage.scene(title)
        world = World()
        interface = NeuralInterface(nerves, map_nerve(mapped), sensoria["IMPLANT"])
        human = world.subject("HUMAN", sensorium=interface, deliberation_ms=1_500)
        providence = world.subject("PROVIDENCE", tempo=2.5, sensorium=sensoria["PROVIDENCE"])
        space = ocean(world)
        world.enter(space, *BOTH)
        for source, listener, channel, strength in (
            (human, providence, COLD, 0.8),
            (providence, human, SURF, 0.6),
        ):
            grant = await world.open(
                world.terms(space, source.who, BOTH, channel, grant_id=f"G-{source.who}")
            )
            if ended := world.coordinator.journal.grants[grant].ended:
                stage.note(f"{source.who} → {listener.who}: договор закрыт, {ended}.")
                continue
            source.hold(channel, strength)
            record = await world.coordinator.share(grant, f"A-{source.who}", channel)
            felt = listener.subject.biography[-1]
            stage.note(
                f"{source.who} → {listener.who}: {felt.recognised}, "
                f"сила {felt.intensity:.2f} (было {strength:.2f}). Исход {record.outcome}."
            )

    stage.scene("Языковая модель")
    model = sensoria["IMPLANT"]  # переводчик у неё исправный, дело не в нём
    shown = sensoria["PROVIDENCE"].neutral(COLD)
    heard = [model.reconstruct(sensoria["PROVIDENCE"].encode(p)).channel for p in shown]
    hits = sum(a.channel == b for a, b in zip(shown, heard, strict=True))
    stage.note(f"Названия ощущений она подбирает верно: {hits / len(shown):.0%}.")
    try:
        space.enter("LLM", ark=None)
    except NoSemanticLink as refused:
        stage.note(f"Вход: {refused}.")
    stage.note(f"В сцене по-прежнему: {', '.join(sorted(space.members))}.")
    stage.note("Ощущения она называет, но связать их не с кем: у неё нет Ковчега.")
    stage.note("Что Ковчега нет — условие мира. Отказ входа сам по себе этого не доказывает.")
