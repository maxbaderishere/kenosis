"""Ведущий меняет идущую сцену: предметы и окружение."""

import pytest

from kenosis.clocks import run_virtual
from kenosis.observe.director import Director
from kenosis.observe.ocean import Setting
from kenosis.observe.pace import Pace
from kenosis.observe.session import Observation
from kenosis.stage import Stage

SETTING = Setting("Туман над водой.", (("маяк", "тёмный"),))


class Silent:
    async def respond(self, history):
        return None


def scene(check):
    async def play():
        refused = []
        stage = Stage(lambda _: None)
        stage.refuse = refused.append
        session = Observation(stage, (Silent(), Silent()), pace=Pace(1, 60), setting=SETTING)
        await session.begin()
        await check(session, Director(session).handle, refused)
        await session.finish()

    run_virtual(play())


def things(session):
    return {t.name: (t.look, t.version) for t in session.reading().things}


def test_objects_are_added_changed_and_removed_on_the_fly():
    async def check(session, do, refused):
        await do("/создать фонарь: горит: ровно")
        await do("/изменить маяк: горит")  # предмет сценария ведущему тоже доступен
        assert things(session) == {"маяк": ("горит", 2), "фонарь": ("горит: ровно", 1)}
        assert "«маяк»: горит" in session.ocean.intro("Альфа")
        await session.ocean.act("Альфа", "/создать лодка: пустая")
        await do("/убрать лодка")  # и то, что создал участник
        await do("/убрать маяк")
        assert list(things(session)) == ["фонарь"] and "маяк" not in session.ocean.intro("Бета")
        told = [e.description for e in session.space.events if e.actor is None]
        assert "Исчезает предмет «маяк»." in told and "Теперь «маяк»: горит" in told
        await do("/создать маяк: новый")
        assert things(session)["маяк"] == ("новый", 3) and not refused  # версии продолжаются

    scene(check)


@pytest.mark.parametrize(("line", "reason"), [
    ("/создать маяк: второй", "уже есть"), ("/изменить стол: белый", "нет в сцене"),
    ("/убрать стол", "нет в сцене"), ("/создать Альфа: двойник", "субъект"),
    ("/создать стол", "как предмет выглядит"), ("/окружение", "Опишите окружение"),
])  # fmt: skip
def test_impossible_edit_is_explained_and_changes_nothing(line, reason):
    async def check(session, do, refused):
        before = session.reading()
        await do(line)
        after = session.reading()
        assert reason in refused[0]
        assert (after.things, after.premise) == (before.things, before.premise)

    scene(check)


def test_environment_changes_and_returns_without_touching_the_rest():
    async def check(session, do, _):
        await do("/создать фонарь: горит")
        await do("/окружение Лес под снегом.")
        assert "Текущее окружение: Лес под снегом." in session.ocean.intro("Альфа")
        assert session.reading().premise == "Лес под снегом."
        assert session.space.events[-1].audience == {"Альфа", "Бета"}
        await do("/сброс")
        reading = session.reading()
        assert reading.premise == reading.initial_premise == SETTING.premise
        assert len(reading.things) == 2 and session.space.ref.generation == 1

    scene(check)


def test_isolated_scene_is_not_edited():
    async def check(session, do, refused):
        await do("/раскол")
        for line in ("/создать стол: белый", "/изменить маяк: горит", "/убрать маяк", "/окружение Лес"):
            await do(line)
        assert len(refused) == 4 and list(things(session)) == ["маяк"]
        assert session.reading().premise == SETTING.premise

    scene(check)


def test_new_ocean_starts_from_the_initial_setting():
    async def check(session, do, _):
        await do("/окружение Лес")
        await do("/убрать маяк")
        await do("/новый")
        assert session.reading().premise == SETTING.premise and list(things(session)) == ["маяк"]

    scene(check)
