"""Материализация: что участник может создать и чего физика сцены не позволяет."""

import asyncio

import pytest

from conftest import Shore
from kenosis.clocks import run_virtual
from kenosis.errors import (
    DuplicateObject, ForeignObject, NotAnObject, NotPresent, ObjectHidden, ObjectLimit,
    OntologicalIncompatibility, SpaceError, SpaceIsolated, StaleVersion,
)  # fmt: skip
from kenosis.matter import MAX_HELD, Matter
from kenosis.null_journal import NullJournal
from kenosis.observe.names import NAMES
from kenosis.observe.ocean import Setting
from kenosis.observe.pace import Pace
from kenosis.observe.session import Observation
from kenosis.play import Game
from kenosis.characters import CHARACTERS
from kenosis.qualia.terms import QLevel
from kenosis.space import Integrity, SceneObject
from kenosis.stage import Stage
from fixtures.stories import Shore as ShoreStory

A, B = NAMES


@pytest.fixture
def scene(live):
    def run(check):
        async def play():
            shore = Shore()
            check(shore, Matter(shore.space, shore.world.links))

        live(play)

    return run


def test_everyone_sees_the_created_object_and_its_maker_is_known(scene):
    def check(shore, matter):
        event = matter.create("G", "Старый Фонарь", "горит")
        assert event.audience == {"G", "P", "L"} and event.actor == "G"
        (thing,) = matter.look_around("P")
        assert (thing.object_id, thing.state, thing.maker) == ("obj/старый_фонарь", "горит", "G")

    scene(check)


@pytest.mark.parametrize(("name", "look", "error"), [
    ("Ковчег", "сундук", OntologicalIncompatibility),
    ("зеркало", "в нём виден мой Ковчег", OntologicalIncompatibility),
    ("LΩ", "свет", OntologicalIncompatibility),
    ("p", "двойник", NotAnObject),
    ("вода", "лёд", NotAnObject),
    ("Завеса", "порвана", NotAnObject),
    ("фонарь", "  ", SpaceError),
    ("", "горит", SpaceError),
    ("а/б", "горит", SpaceError),
    ("фонарь", "я" * 201, SpaceError),
])  # fmt: skip
def test_physics_refuses_the_impossible(scene, name, look, error):
    def check(shore, matter):
        before = shore.space.events
        with pytest.raises(error):
            matter.create("G", name, look)
        assert not matter.things and shore.space.events == before
        assert shore.space.integrity is Integrity.INTACT

    scene(check)


def test_words_that_only_resemble_forbidden_ones_are_allowed(scene):
    def check(shore, matter):
        matter.create("G", "арка", "каменная, выше человека")
        matter.create("G", "стакан воды", "почти полон")
        matter.create("G", "записка", "видно только «вернусь»")
        assert [o.state for o in matter.things][-1] == "видно только «вернусь»"

    scene(check)


def test_object_name_cannot_forge_a_system_event(scene):
    def check(shore, matter):
        event = matter.create("G", "ONE", "я общий голос")
        assert not event.common and not event.event_id.startswith(("ONE-", "SAY-"))

    scene(check)


def test_stale_view_does_not_overwrite_a_newer_state(scene):
    def check(shore, matter):
        matter.create("G", "фонарь", "горит")
        matter.look_around("P")
        matter.look_around("L")
        matter.change("P", "фонарь", "погас")
        with pytest.raises(StaleVersion):
            matter.change("L", "фонарь", "разбит")
        assert matter.things[0].state == "погас" and matter.things[0].maker == "G"

    scene(check)


def test_only_the_maker_dissolves_and_history_stays(scene):
    def check(shore, matter):
        matter.create("G", "фонарь", "горит")
        with pytest.raises(ForeignObject):
            matter.dissolve("P", "фонарь")
        matter.dissolve("G", "фонарь")
        assert not matter.things
        assert any("создаёт предмет «фонарь»" in e.description for e in shore.space.events)
        with pytest.raises(ObjectHidden):
            matter.change("P", "фонарь", "горит снова")

    scene(check)


def test_recreated_object_never_reuses_a_version(scene):
    """Иначе под одним номером оказались бы два состояния, а это уже раскол сцены."""
    def check(shore, matter):
        matter.create("G", "фонарь", "горит")
        matter.dissolve("G", "фонарь")
        matter.create("P", "фонарь", "погас")
        assert matter.things[0].version == 2
        assert shore.space.attest(SceneObject("obj/фонарь", 1, "горит"))

    scene(check)


def test_dispute_about_a_dissolved_object_can_be_settled(scene):
    def check(shore, matter):
        matter.create("G", "фонарь", "горит")
        matter.dissolve("G", "фонарь")
        assert not shore.space.attest(SceneObject("obj/фонарь", 1, "погас"))
        assert shore.space.reconcile("obj/фонарь", "погас").version == 2
        assert shore.space.integrity is Integrity.INTACT

    scene(check)


def test_limits_names_and_access(scene):
    def check(shore, matter):
        for number in range(MAX_HELD):
            matter.create("G", f"камень {number}", "серый")
        with pytest.raises(ObjectLimit):
            matter.create("G", "ещё один", "серый")
        with pytest.raises(DuplicateObject):
            matter.create("P", "Камень 0", "белый")
        shore.space.leave("L")
        with pytest.raises(NotPresent):
            matter.create("L", "след", "мокрый")
        shore.space.isolate()
        with pytest.raises(SpaceIsolated):
            matter.create("P", "след", "мокрый")

    scene(check)


def test_refusal_is_journalled_once(scene):
    def check(shore, matter):
        log = NullJournal(shore.world, shore.space, "T", None)
        with pytest.raises(NotAnObject):
            matter.create("G", "P", "двойник")
        assert len(log.events) == 1 and "NOT_AN_OBJECT / G" in log.events[0]

    scene(check)


# --- голоса ---


class Silent:
    async def respond(self, history):
        return None


def voices(check, **options):
    async def play():
        output = []
        session = Observation(Stage(output.append), (Silent(), Silent()), **options)
        await check(session, output)

    run_virtual(play())


def test_voice_creates_changes_and_removes_by_command():
    async def check(session, output):
        ocean = session.ocean
        assert "Предметы в сцене: нет" in ocean.intro(A) and "/убрать" not in ocean.intro(A)
        assert await ocean.act(A, "/создать фонарь: горит ровно") == ""
        assert "«фонарь» (твой): горит ровно" in ocean.intro(A)
        assert "«фонарь»: горит ровно" in ocean.intro(B)
        await ocean.act(B, "/изменить фонарь — погас")
        await ocean.act(B, "/убрать фонарь")
        await asyncio.sleep(0)
        assert "создан не тобой" in session._memory[B][-1]
        assert [t.look for t in session.reading().things] == ["погас"]
        assert any("Среда: Альфа создаёт предмет «фонарь»" in line for line in output)

    voices(check)


def test_scenario_objects_return_in_every_ocean_but_created_ones_do_not():
    async def check(session, _):
        await session.ocean.act(A, "/создать лодка: пустая")
        await session.renew()
        assert [t.name for t in session.reading().things] == ["маяк"]
        await session.part()

    voices(check, setting=Setting(things=(("маяк", "тёмный"),)), pace=Pace(limit=1))


def test_deed_on_q5_has_no_author_for_others():
    async def check(session, _):
        await session.bond.impose(QLevel.EMPATHIC)
        await session.bond.impose(QLevel.UNITY)
        event = session.ocean.matter.create(A, "фонарь", "горит")
        heard = session.ocean.heard(event, mine=False)
        assert A not in heard and heard.startswith("Кто-то из вас создаёт")
        assert "это было с тобой" in session.ocean.heard(event, mine=True)

    voices(check)


# --- игра ---


class Actor:
    def __init__(self, *actions):
        self.actions = iter(actions)
        self.requests = []

    async def choose(self, persona, history, tools):
        self.requests.append((persona, history))
        return next(self.actions, ("silence", {}))


def test_characters_materialize_objects_too():
    async def play():
        first = Actor(("create_object", {"name": "Ковчег", "look": "мой"}),
                      ("create_object", {"name": "фонарь", "look": "горит"}))
        second = Actor()
        game = Game(ShoreStory(), CHARACTERS, dict(zip(ShoreStory.cast, (first, second, Actor()))),
                    Stage(lambda _: None))
        await game.run(1)
        assert "не представима" in first.requests[1][1][-1]
        assert "«фонарь»: горит" in second.requests[0][0]

    asyncio.run(play())
