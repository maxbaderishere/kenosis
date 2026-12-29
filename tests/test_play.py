import asyncio
import json
from unittest.mock import patch

import pytest

from kenosis.characters import CHARACTERS
from kenosis.llm import CallError, ChatModel, ModelError
from kenosis.play import Game, MAX_CALLS, Script, play_session
from kenosis.roles import Character, Story, Tool
from kenosis.stage import Stage
from fixtures.stories import Shore


class Watch(Script):
    def __init__(self, *actions):
        super().__init__(actions)
        self.requests = []

    async def choose(self, persona, history, tools):
        self.requests.append((persona, history, {t["function"]["name"] for t in tools}))
        return await super().choose(persona, history, tools)


def test_private_results_shared_speech_and_changing_tools():
    async def play():
        first = Watch(("remember", {"text": "тайна"}),
                      ("search_seal", {"query": "Рассказать Седьмому"}),
                      ("mark_shore", {"choice": "dark"}),
                      ("speak", {"text": "Привет"}),
                      ("recall", {"query": "тай"}))
        second = Watch(("recall", {"query": "тай"}))
        third = Watch()
        lines = []
        game = Game(Shore(), CHARACTERS, dict(zip(Shore.cast, (first, second, third))), Stage(lines.append))
        assert await game.run(2) is None
        assert "mark_shore" in first.requests[0][2]
        assert "mark_shore" not in first.requests[3][2]
        assert "SEAL-004" in first.requests[2][1][-1]
        assert "SEAL-004" not in str((lines, second.requests, third.requests))
        assert "recall_decision" in first.requests[0][2] - second.requests[0][2]
        assert "hypotheses" in second.requests[0][2] - third.requests[0][2]
        assert "check_impact" in third.requests[0][2] - first.requests[0][2]
        assert "Привет" in str(second.requests)
        assert "тайна" not in str((lines, second.requests, third.requests))
        assert "Голос принят" not in str(second.requests)
        assert second.requests[1][1][-1].endswith("Совпадений нет.")
        assert first.requests[-1][1][-1].endswith("тайна")
        assert not game.space.members
    asyncio.run(play())


def test_foreign_tool_and_actor_are_rejected():
    async def play():
        bad = Watch(("speak", {"text": "Подлог", "who": "LUCIFER"}), ("hypotheses", {}))
        lines = []
        game = Game(Shore(), CHARACTERS, dict.fromkeys(Shore.cast, bad), Stage(lines.append))
        await game.run(1)
        assert "Неверный набор" in bad.requests[1][1][-1]
        assert "доступного инструмента" in bad.requests[2][1][-1]
        assert not game.space.members
        assert all(e.description != "Подлог" for e in game.space.events)
    asyncio.run(play())


class Clumsy(Watch):
    """Вместо действия с именем BAD приходит вызов, который не удалось разобрать."""

    async def choose(self, persona, history, tools):
        name, args = await super().choose(persona, history, tools)
        if name == "BAD":
            raise CallError("Модель должна вызвать ровно один инструмент")
        return name, args


def shore_with(first, rounds):
    """Сыграть с одним особенным участником, остальные молчат. Вернуть игру и вывод."""
    lines = []

    async def play():
        brains = dict(zip(Shore.cast, (first, Watch(), Watch())))
        game = Game(Shore(), CHARACTERS, brains, Stage(lines.append))
        try:
            await game.run(rounds)
        finally:
            assert not game.space.members
        return game

    return asyncio.run(play()), lines


@pytest.mark.parametrize("bad", ["BAD", "teleport"])
def test_malformed_call_is_repeated_and_then_becomes_silence(bad):
    first = Clumsy((bad, {}), ("speak", {"text": "Собралась"}), (bad, {}), (bad, {}), ("speak", {"text": "Поздно"}))
    game, lines = shore_with(first, rounds=2)
    said = [e.description for e in game.space.events]
    assert "Собралась" in said and "Поздно" not in said
    assert len(first.requests) == 4  # после второго кривого вызова подряд ход окончен
    assert "WARN" in str(lines)


def test_malformed_calls_apart_do_not_end_the_turn_and_count_as_requests():
    note = ("remember", {"text": "а"})
    first = Clumsy(("BAD", {}), note, ("BAD", {}), note, ("BAD", {}), ("speak", {"text": "Поздно"}))
    shore_with(first, rounds=1)
    assert len(first.requests) == MAX_CALLS


def test_lost_connection_still_stops_the_game():
    class Offline(Watch):
        async def choose(self, persona, history, tools):
            raise ModelError("Нет связи", transient=True)

    with pytest.raises(ModelError, match="Нет связи"):
        shore_with(Offline(), rounds=1)


def test_extension_and_turn_limit():
    class Echo(Character):
        name = "ECHO"
        persona = "Эхо"

        def tools(self):
            return (Tool("repeat", "Повтор", {"word": "Слово"}, lambda word: word * 2),)

    class Cave(Story):
        title = premise = "Пещера"
        cast = ("ECHO",)

        def tools(self, who):
            return ()

        def outcome(self):
            return None

    async def play():
        brain = Watch(*[("repeat", {"word": "эх"})] * 20)
        game = Game(Cave(), {"ECHO": Echo}, {"ECHO": brain}, Stage())
        await game.run(1)
        assert len(brain.requests) == MAX_CALLS
        assert "эхэх" in brain.requests[1][1][-1]
    asyncio.run(play())


def test_live_play_with_mock_api(monkeypatch, capsys):
    monkeypatch.setenv("KENOSIS_A_MODEL", "first")
    monkeypatch.setenv("KENOSIS_B_MODEL", "second")
    for slot in "AB":
        monkeypatch.setenv(f"KENOSIS_{slot}_URL", "https://example.org/v1")
        monkeypatch.setenv(f"KENOSIS_{slot}_KEY", "test")
    seen = []

    def api(self, system, history, tools):
        seen.append(self.model)
        voting = any(t["function"]["name"] == "mark_shore" for t in tools)
        name, args = ("mark_shore", {"choice": "dark"}) if voting else ("silence", {})
        return {"tool_calls": [{"type": "function", "function": {
            "name": name, "arguments": json.dumps(args)}}]}

    with patch.object(ChatModel, "_completion", api):
        asyncio.run(play_session(Shore(), Stage(), 2, True, ["lucifer=B"]))
    assert seen == ["first", "first", "second", "second", "first", "first"]
    assert "Берег остался тёмным" in capsys.readouterr().out


def test_local_play(capsys):
    asyncio.run(play_session(Shore(), Stage(), 2, False, []))
    output = capsys.readouterr().out
    assert "Огни зажглись" in output
    assert all(name in output for name in Shore.cast)
