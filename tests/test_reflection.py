"""После встречи модель выбирает, что запомнить, а проверяет и применяет выбор код."""

import asyncio

import pytest

from fixtures.stories import Shore
from kenosis.characters import CHARACTERS
from kenosis.llm import CallError, ModelError
from kenosis.personality import MEMORY_LIMIT, Core, Meeting, Personality, Recollection
from kenosis.play import Game, Script
from kenosis.reflection import ATTEMPTS, reflect
from kenosis.stage import Stage

NIGHT = Meeting("ночь", tuple(Recollection(f"ночь/{i}", f"событие {i}") for i in range(2)))
KEEP = dict(remember="2", forget="-", priority="-", direction="-", because="-")


class Mind(Script):
    def __init__(self, *actions):
        super().__init__(actions)
        self.requests = []

    async def choose(self, persona, history, tools):
        self.requests.append((persona, history, tools[0]["function"]))
        return await super().choose(persona, history, tools)


def person(**weights: int) -> Personality:
    return Personality(Core("P", "Характер"), weights, (Recollection("давно", "старое"),))


def test_model_names_numbers_and_the_world_keeps_the_original():
    who = person(medical=10, promise=6)
    mind = Mind(("settle", dict(remember="3", forget="-", priority="promise", direction="up", because="3")))
    change = asyncio.run(reflect(mind, who, NIGHT))
    assert [m.text for m in who.memories] == ["старое", "событие 1"]
    assert who.priorities["promise"] == 7 and change.shift.because == "ночь/1"
    persona, history, tool = mind.requests[0]
    assert "Характер" in persona and str(MEMORY_LIMIT) in persona
    assert "событие" not in persona  # слова участников остаются данными, а не инструкцией
    assert [line for line in history if "1." in line or "3." in line] == [
        "Ты помнишь. 1. старое", "Было на встрече. 3. событие 1"]
    assert set(tool["parameters"]["required"]) == set(KEEP)


def test_mistake_is_explained_and_may_be_corrected():
    who = person(medical=10)
    wrong = ("settle", dict(KEEP, remember="9"))
    half = ("settle", dict(KEEP, priority="medical"))
    mind = Mind(wrong, half, ("settle", KEEP))
    assert asyncio.run(reflect(mind, who, NIGHT)) is not None
    assert [len(history) for _, history, _ in mind.requests] == [4, 5, 6]
    assert "Ошибка" in mind.requests[1][1][-1]
    assert [m.key for m in who.memories] == ["давно", "ночь/0"]


class Clumsy(Mind):
    """Сначала отвечает без верного вызова, потом выбирает по списку."""

    def __init__(self, failures, *actions):
        super().__init__(*actions)
        self.failures = failures

    async def choose(self, persona, history, tools):
        if len(self.requests) < self.failures:
            self.requests.append((persona, history, tools[0]["function"]))
            raise CallError("маленькая")
        return await super().choose(persona, history, tools)


def test_malformed_call_spends_an_attempt_and_may_be_corrected():
    who = person(medical=10)
    mind = Clumsy(ATTEMPTS - 1, ("settle", KEEP))
    assert asyncio.run(reflect(mind, who, NIGHT)) is not None
    assert "Ошибка" in mind.requests[1][1][-1] and len(mind.requests) == ATTEMPTS
    assert [m.key for m in who.memories] == ["давно", "ночь/0"]


def test_only_malformed_calls_leave_the_personality_as_it_was():
    who = person(medical=10)
    mind = Clumsy(ATTEMPTS)
    assert asyncio.run(reflect(mind, who, NIGHT)) is None
    assert len(mind.requests) == ATTEMPTS and [m.key for m in who.memories] == ["давно"]


def test_hopeless_model_leaves_the_personality_as_it_was():
    who = person(medical=10)
    mind = Mind()  # только молчит, а такого действия здесь нет
    assert asyncio.run(reflect(mind, who, NIGHT)) is None
    assert len(mind.requests) == ATTEMPTS
    assert [m.key for m in who.memories] == ["давно"] and who.priorities == {"medical": 10}


def test_without_priorities_there_is_nothing_to_shift():
    who = person()
    mind = Mind(("settle", dict(remember="2", forget="-")))
    assert asyncio.run(reflect(mind, who, NIGHT)) is not None
    assert set(mind.requests[0][2]["parameters"]["required"]) == {"remember", "forget"}


def test_lived_meeting_costs_no_request():
    who = person()
    mind = Mind(("settle", dict(remember="-", forget="-")))
    asyncio.run(reflect(mind, who, NIGHT))
    with pytest.raises(ValueError):
        asyncio.run(reflect(mind, who, NIGHT))
    assert len(mind.requests) == 1


def test_players_reflect_together_after_the_game():
    class Together(Script):
        """Отвечает, только когда спросили всех: очередь здесь зависла бы."""

        waiting = 0
        everyone = None

        async def choose(self, persona, history, tools):
            if tools[0]["function"]["name"] != "settle":
                return await super().choose(persona, history, tools)
            Together.waiting += 1
            if Together.waiting == len(Shore.cast):
                Together.everyone.set()
            await Together.everyone.wait()
            fields = tools[0]["function"]["parameters"]["required"]
            number = next(h for h in history if "Пока огонь виден" in h).split(".")[1].strip()
            return "settle", {f: number if f == "remember" else "-" for f in fields}

    async def play():
        Together.everyone = asyncio.Event()
        story = Shore()
        game = Game(story, CHARACTERS, {who: Together(story.demo(who)) for who in story.cast}, Stage())
        with pytest.raises(RuntimeError):
            await game.reflect("ночь")
        assert await game.run(1) is not None
        async with asyncio.timeout(5):
            await game.reflect("ночь")
        minds = [player.character.personality for player in game.players.values()]
        assert len({mind.memories for mind in minds}) == 1  # одно событие, одна и та же запись
        assert "Пока огонь виден" in minds[0].memories[0].text
        journal = game.world.supervisor.render(game.space.ref)
        assert "PROVIDENCE / запомнил" in journal and "А если тот, кто зовёт" in journal
        assert minds[0].lines()[-1].startswith("Ты помнишь: PROVIDENCE")

    asyncio.run(play())


def test_failed_choice_is_visible_to_the_supervisor_only():
    async def play():
        story = Shore()
        game = Game(story, CHARACTERS, {who: Script(()) for who in story.cast}, Stage())
        await game.run(1)
        await game.reflect("ночь")
        assert game.world.supervisor.render(game.space.ref).count("выбор не принят") == 3
        assert all(player.character.personality.memories == () for player in game.players.values())

    asyncio.run(play())


def test_failed_api_does_not_take_the_choice_from_others():
    class Broken(Script):
        async def choose(self, persona, history, tools):
            if tools[0]["function"]["name"] == "settle":
                raise ModelError("нет связи")
            return "silence", {}

    async def play():
        minds = {who: Mind(("silence", {}), ("settle", dict(KEEP, remember="1"))) for who in Shore.cast}
        minds["PROVIDENCE"] = Broken(())
        game = Game(Shore(), CHARACTERS, minds, Stage())
        await game.run(1)
        with pytest.raises(ModelError):
            await game.reflect("ночь")
        kept = {who: len(p.character.personality.memories) for who, p in game.players.items()}
        assert kept == {"PROVIDENCE": 0, "LUCIFER": 1, "METATRON": 1}

    asyncio.run(play())


def test_personality_reaches_the_brain_in_play():
    async def play():
        minds = {who: Mind() for who in Shore.cast}
        game = Game(Shore(), CHARACTERS, minds, Stage())
        await game.run(1)
        assert "medical 10, promise 6" in minds["PROVIDENCE"].requests[0][1][0]
        assert "medical" not in str(minds["LUCIFER"].requests)

    asyncio.run(play())


@pytest.mark.parametrize("answer", [
    dict(remember="-2, -3", forget="нет", priority="medical", direction="up", because="-3"),
    dict(remember="2,3", forget="", priority="medical", direction="up", because="3"),
    dict(remember="1,2,3,3", forget="нет", priority="medical", direction="up", because="1"),  # первое он и так помнит
    dict(remember="3,2", forget="2", priority="medical", direction="up", because="3"),  # второе и так не сохранится
])
def test_harmless_habits_of_small_models_are_not_mistakes(answer):
    who = person(medical=10)
    assert asyncio.run(reflect(Mind(("settle", answer)), who, NIGHT)) is not None
    assert len(who.memories) == (2 if answer["forget"] == "2" else 3) and who.priorities["medical"] == 11


def test_reason_without_a_priority_shifts_nothing():
    who = person(medical=10)
    change = asyncio.run(reflect(Mind(("settle", dict(KEEP, because="2"))), who, NIGHT))
    assert change is not None and change.shift is None


def test_limits_are_named_before_the_choice_and_not_after_a_mistake():
    mind = Mind(("settle", KEEP))
    asyncio.run(reflect(mind, person(medical=10), NIGHT))
    fields = mind.requests[0][2]["parameters"]["properties"]
    assert f"не больше {MEMORY_LIMIT}" in fields["remember"]["description"]
    assert "свободно мест 6" in fields["forget"]["description"]
    assert "останется" in fields["because"]["description"]
