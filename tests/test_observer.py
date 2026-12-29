import asyncio
from unittest.mock import AsyncMock

import pytest

from kenosis.cli import main
from kenosis.llm import ModelError
from kenosis.observer import Demo, NAMES, Observation
from kenosis.scenarios.stage import Stage


def test_external_event_during_parallel_dialogue():
    async def check():
        release = asyncio.Event()

        class Voice:
            def __init__(self):
                self.started = asyncio.Event()
                self.heard = asyncio.Event()
                self.history = []

            async def respond(self, history):
                self.history.append(history)
                self.started.set()
                await release.wait()
                if "Среда: Снег" in history:
                    self.heard.set()
                    return "Вижу снег"
                return "Привет"

        a, b = Voice(), Voice()
        output = []
        session = Observation(Stage(output.append), (a, b), interval=0, limit=3)
        steps = iter(["Снег", "/журнал", "/выход"])

        async def ask():
            step = next(steps)
            assert session.space.members == frozenset(NAMES)
            if step == "Снег":
                await asyncio.gather(a.started.wait(), b.started.wait())
            else:
                release.set()
                await asyncio.gather(a.heard.wait(), b.heard.wait())
            return step

        await asyncio.wait_for(session.run(ask), 2)
        assert not session.space.members
        assert "Альфа входит" in a.history[0] and "Альфа входит" not in b.history[0]
        assert {e.actor for e in session.space.events if e.description == "Вижу снег"} == set(NAMES)
        assert any("3. Среда: Снег" in line for line in output)

    asyncio.run(check())


def test_rounds_count_silence_and_leave_space():
    async def check():
        voices = (AsyncMock(), AsyncMock())
        for voice in voices:
            voice.respond.return_value = None
        session = Observation(Stage(lambda _: None), voices, interval=0, limit=3)
        assert await asyncio.wait_for(session.run(None), 2)
        assert [v.respond.await_count for v in voices] == [3, 3]
        assert not session.space.members

    asyncio.run(check())


@pytest.mark.parametrize("failure", [False, True])
def test_next_round_waits_for_slow_voice_or_disconnect(failure):
    async def slow(history):
        await asyncio.sleep(0.01)
        if failure:
            raise ModelError("Нет связи")
        return "Слышу"

    async def check():
        a, b = AsyncMock(), AsyncMock()
        a.respond.return_value = "Привет"
        b.respond.side_effect = slow
        session = Observation(Stage(lambda _: None), (a, b), interval=0, limit=2)
        success = await asyncio.wait_for(session.run(None), 2)
        assert success == (not failure)
        assert a.respond.await_count == 2
        if not failure:
            assert "Бета: Слышу" in a.respond.await_args.args[0]
            assert "Альфа: Привет" in b.respond.await_args.args[0]

    asyncio.run(check())


def test_rounds_cli_without_keyboard(capsys):
    assert main(["observe", "--rounds", "1", "--ark"]) == 0
    output = capsys.readouterr().out
    assert output.count("непредставимое") == 2
    assert "/выход" not in output


def test_rounds_cli_reports_failure_and_finishes_other_voice(monkeypatch, capsys):
    async def respond(self, history):
        if self.first:
            raise ModelError("Нет связи")
        return "Я здесь"

    monkeypatch.setattr(Demo, "respond", respond)
    assert main(["observe", "--rounds", "1"]) == 1
    output = capsys.readouterr().out
    assert "Нет связи" in output and "Бета: Я здесь" in output


@pytest.mark.parametrize("count", ["0", "11"])
def test_rounds_cli_rejects_invalid_limits(count):
    with pytest.raises(SystemExit) as error:
        main(["observe", "--rounds", count])
    assert error.value.code == 2


def test_ark_is_unrepresentable_for_both():
    async def check():
        session = Observation(Stage(lambda _: None), (Demo(True, True), Demo(False, True)),
                              ark=True, interval=0, limit=2)

        async def ask():
            while len(session.space.events) < 7:
                await asyncio.sleep(0)
            return None

        await asyncio.wait_for(session.run(ask), 2)
        assert {e.actor for e in session.space.events if "непредставимое" in e.description} == set(NAMES)

    asyncio.run(check())
