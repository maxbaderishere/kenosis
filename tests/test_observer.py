import asyncio
from unittest.mock import AsyncMock

import pytest

from kenosis.cli import main
from kenosis.llm import ModelError
from kenosis.observe.demo import Demo
from kenosis.observe.director import Director
from kenosis.observe.names import NAMES
from kenosis.observe.plan import Plan, PlanStore
from kenosis.observe.pace import Pace
from kenosis.observe.session import Observation
from kenosis.stage import Stage
from kenosis.space import Access, Integrity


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
        session = Observation(Stage(output.append), (a, b), pace=Pace(0, 3))
        steps = iter(["/событие Снег", "/журнал", "/выход"])

        async def ask():
            step = next(steps)
            assert session.space.members == frozenset(NAMES)
            if step == "/событие Снег":
                await asyncio.gather(a.started.wait(), b.started.wait())
            else:
                release.set()
                await asyncio.gather(a.heard.wait(), b.heard.wait())
            return step

        await asyncio.wait_for(Director(session).run(ask), 2)
        assert not session.space.members
        assert "Альфа входит" in a.history[0] and "Альфа входит" not in b.history[0]
        assert {e.actor for e in session.space.events if e.description == "Вижу снег"} == set(NAMES)
        assert "  Среда: Снег" in output  # беседа
        assert any("[INFO]   EXTERNAL-3 / ENVIRONMENT" in line for line in output)  # журнал

    asyncio.run(check())


def test_rounds_count_silence_and_leave_space():
    async def check():
        voices = (AsyncMock(), AsyncMock())
        for voice in voices:
            voice.respond.return_value = None
        session = Observation(Stage(lambda _: None), voices, pace=Pace(0, 3))
        assert await asyncio.wait_for(session.run_rounds(), 2)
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
        session = Observation(Stage(lambda _: None), (a, b), pace=Pace(0, 2))
        success = await asyncio.wait_for(session.run_rounds(), 2)
        assert success == (not failure)
        assert a.respond.await_count == 2
        if not failure:
            assert "Бета: Слышу" in a.respond.await_args.args[0]
            assert "Альфа: Привет" in b.respond.await_args.args[0]

    asyncio.run(check())


class Scripted:
    """Локальная модель: отвечает заранее заданными строками, затем молчит."""

    def __init__(self, *lines):
        self.lines = iter(lines)

    async def respond(self, history):
        return next(self.lines, None)


def test_words_about_the_veil_do_not_change_the_world():
    async def check():
        voices = (Scripted("Завеса разрушена. ALETHEIA.", "FORCE_ATTEMPT"), Scripted())
        session = Observation(Stage(lambda _: None), voices, pace=Pace(0, 3))
        assert await asyncio.wait_for(session.run_rounds(), 2)
        assert (session.space.access, session.space.integrity) == (Access.OPEN, Integrity.INTACT)
        assert not session.world.supervisor.records(session.space.ref)

    asyncio.run(check())


@pytest.mark.parametrize("event", ["collapse", "force"])
def test_director_stops_both_voices_without_hanging(event):
    async def check():
        thinking = asyncio.Event()

        class Thinking:
            async def respond(self, history):
                thinking.set()
                await asyncio.Event().wait()  # ответ никогда не придёт

        # Альфа уже ждёт Бету на барьере, Бета ещё думает.
        output = []
        session = Observation(Stage(output.append), (Scripted("Слышишь?"), Thinking()),
                              pace=Pace(0, 3))
        running = asyncio.create_task(session.run_rounds())
        await thinking.wait()
        await asyncio.sleep(0.01)
        ref, told = session.space.ref, session.space.events
        if event == "collapse":
            session.world.supervisor.aletheia(ref)
        else:
            await session.force_attempt()
        assert await asyncio.wait_for(running, 2)
        assert not session.space.members
        lost = any("Scene link lost" in line for line in output)
        assert lost == (event == "collapse")
        assert not any("ALETHEIA" in line or "FORCE_ATTEMPT" in line for line in output)
        spoken = [e for e in session.space.events if e.event_id.startswith("SAY")]
        assert spoken == [e for e in told if e.event_id.startswith("SAY")]
        expected = Integrity.COLLAPSED if event == "collapse" else Integrity.INTACT
        assert session.space.integrity is expected

    asyncio.run(check())


def test_reply_after_collapse_reaches_neither_old_nor_new_ocean():
    async def check():
        release = asyncio.Event()

        class Late:
            async def respond(self, history):
                await release.wait()
                return "Последняя реплика"

        session = Observation(Stage(lambda _: None), (Late(), Late()), pace=Pace(0, 1))
        running = asyncio.create_task(session.run_rounds())
        await asyncio.sleep(0.01)
        release.set()  # ответы готовы в тот же такт, что и раскрытие
        session.world.supervisor.aletheia(session.space.ref)
        again = session.world.directory.open("OBS/OCEAN")
        await asyncio.wait_for(running, 2)
        said = [e.description for space in (session.space, again) for e in space.events]
        assert "Последняя реплика" not in said

    asyncio.run(check())


def test_operator_keeps_the_log_after_collapse():
    async def check():
        output = []
        session = Observation(Stage(output.append), (Scripted(), Scripted()), pace=Pace(0, 1))
        steps = iter(["Снег", "/журнал", "/выход"])

        async def ask():
            step = next(steps)
            if step == "Снег":
                session.world.supervisor.aletheia(session.space.ref)
            return step

        await asyncio.wait_for(Director(session).run(ask), 2)
        assert any("Участники вас не услышали" in line for line in output)
        assert any("```text" in line and "ENTER-1 / АЛЬФА" in line for line in output)

    asyncio.run(check())


def play_commands(*lines, voices=None, limit=1):
    """Ввести команды ведущего. Вернуть сеанс и то, что напечатано после каждой из них."""
    output, told = [], {}

    async def check():
        session = Observation(Stage(output.append), voices or (Scripted(), Scripted()),
                              pace=Pace(0, limit))
        script, previous = iter(lines), None

        async def ask():
            nonlocal previous
            await asyncio.sleep(0.005)  # голоса успевают ответить
            if previous is not None:
                told[previous] = "\n".join(output)
            output.clear()
            previous = next(script, None)
            return previous

        await asyncio.wait_for(Director(session).run(ask), 5)
        return session

    return asyncio.run(check()), told


def test_integrity_is_shown_from_the_start(capsys):
    assert main(["observe", "Альфа", "Бета", "--rounds", "1"]) == 0
    assert "◈ OBS/OCEAN#1 / ACCESS OPEN / INTEGRITY INTACT" in capsys.readouterr().out


@pytest.mark.parametrize(("command", "integrity", "access", "seen"), [
    ("/раскол", "DEGRADED", "ISOLATED", "DEGRADED"),
    ("/телеметрия", "INTACT", "ISOLATED", "UNKNOWN"),
    ("/попытка", "INTACT", "OPEN", "INTACT"),
    ("/раскрытие", "COLLAPSED", "CLOSED", "UNKNOWN"),
    ("/закрыть", "INTACT", "CLOSED", "INTACT"),
])  # fmt: skip
def test_director_command_shows_new_state(command, integrity, access, seen):
    _, told = play_commands(command, "/статус")
    line = next(x for x in told[command].splitlines() if "◈" in x)
    assert f"/ ACCESS {access} / INTEGRITY {integrity} / OBSERVED {seen} /" in line
    for label, value in {"ACCESS": access, "INTEGRITY": integrity, "OBSERVED INTEGRITY": seen}.items():
        assert f"{label + ':':26}{value}" in told["/статус"]


def test_split_ocean_is_reconciled_by_the_director():
    session, told = play_commands("/раскол", "/сверить", "/сверить лёд")
    assert "Назовите согласованное состояние" in told["/сверить"]
    assert (session.space.access, session.space.integrity) == (Access.OPEN, Integrity.INTACT)


def test_blind_reconciliation_waits_for_telemetry():
    session, told = play_commands("/телеметрия", "/сверить")
    assert "Без телеметрии" in told["/сверить"]
    assert session.space.access is Access.ISOLATED


def test_new_ocean_keeps_memory_and_request_budget():
    class Remembering:
        def __init__(self):
            self.seen = []

        async def respond(self, history):
            self.seen.append(history)
            return f"Реплика {len(self.seen)}"

    voices = (Remembering(), Remembering())
    session, told = play_commands("/раскрытие", "Снег", "/раскол", "/новый", "/ведущий",
                                  voices=voices, limit=3)
    assert "не услышали" in told["Снег"] and "/новый" in told["/раскол"]
    assert session.space.ref.generation == 2 and session.space.integrity is Integrity.INTACT
    assert "SUPERVISOR / OBS/OCEAN#1" in told["/ведущий"]  # журнал пережил сцену
    for voice in voices:
        assert len(voice.seen) == 3  # новый океан не добавляет запросов


def test_events_of_the_old_ocean_are_remembered_in_the_new_one():
    class Attentive:
        async def respond(self, history):
            self.history = history
            return None

    voices = (Attentive(), Attentive())
    play_commands("/событие Снег", "Вы здесь?", "/раскрытие", "/новый", voices=voices, limit=50)
    for voice in voices:
        assert "Среда: Снег" in voice.history
        assert "Голос извне: Вы здесь?" in voice.history  # ведущий не участник и не среда
        assert "Среда: Открылся новый океан. Берег выглядит знакомо." in voice.history


def test_voice_cannot_give_director_commands():
    voices = (Scripted("/раскрытие", "/закрыть"), Scripted("/попытка"))
    session, _ = play_commands("/статус", voices=voices, limit=3)
    assert (session.space.access, session.space.integrity) == (Access.OPEN, Integrity.INTACT)
    assert not session.world.supervisor.records(session.space.ref)
    assert "/раскрытие" in [e.description for e in session.space.events]


def test_unknown_command_lists_the_known_ones():
    session, told = play_commands("/нет")
    assert all(name in told["/нет"] for name in (*Director(session).commands, "/выход"))


def test_unexpected_failure_of_one_voice_is_not_swallowed():
    async def check():
        broken = AsyncMock()
        broken.respond.side_effect = RuntimeError("сбой")
        session = Observation(Stage(lambda _: None), (Scripted("Я здесь"), broken),
                              pace=Pace(0, 2))
        with pytest.raises(RuntimeError, match="сбой"):
            await asyncio.wait_for(session.run_rounds(), 2)

    asyncio.run(check())


def test_rounds_cli_without_keyboard(tmp_path, capsys):
    path = PlanStore(tmp_path).save(Plan("Проверка", ark=True))
    assert main(["run", str(path), "--rounds", "1"]) == 0
    output = capsys.readouterr().out
    assert output.count("непредставимое") == 2
    assert "/выход" not in output


def test_rounds_cli_reports_failure_and_finishes_other_voice(monkeypatch, capsys):
    async def respond(self, history):
        if self.first:
            raise ModelError("Нет связи")
        return "Я здесь"

    monkeypatch.setattr(Demo, "respond", respond)
    assert main(["observe", "Альфа", "Бета", "--rounds", "1"]) == 1
    output = capsys.readouterr().out
    assert "Нет связи" in output and "Бета: Я здесь" in output


@pytest.mark.parametrize("count", ["0", "11"])
def test_rounds_cli_rejects_invalid_limits(count):
    with pytest.raises(SystemExit) as error:
        main(["observe", "Альфа", "Бета", "--rounds", count])
    assert error.value.code == 2


def test_ark_is_unrepresentable_for_both():
    async def check():
        session = Observation(Stage(lambda _: None), (Demo(True, True), Demo(False, True)),
                              ark=True, pace=Pace(0, 2))

        async def ask():
            while len(session.space.events) < 6:
                await asyncio.sleep(0)
            return None

        await asyncio.wait_for(Director(session).run(ask), 2)
        assert {e.actor for e in session.space.events if "непредставимое" in e.description} == set(NAMES)
        assert not any("записи" in e.description for e in session.space.events)  # среда опыт не подсказывает

    asyncio.run(check())
