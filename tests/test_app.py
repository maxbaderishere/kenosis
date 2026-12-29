"""Приложение: меню, живой сеанс, сценарии и ошибки в одном окне."""

import asyncio

import pytest
from textual.widgets import Input, OptionList, RichLog, Select, Static

from kenosis.app import IDLE, KenosisApp
from kenosis.cli import main
from kenosis.observe.casting import Voices
from kenosis.scenarios import SCENARIOS


def feed(app):
    return "\n".join(line.text for line in app.query_one("#feed", RichLog).lines)


def talk(app):
    return "\n".join(line.text for line in app.query_one("#talk", RichLog).lines)


def status(app):
    return str(app.query_one("#status", Static).render())


async def until(pilot, ready):
    """Дождаться состояния окна, не угадывая паузу.

    Между проверками окно простаивает. ``pilot.pause`` держал бы его занятым, а сценарий
    в соседнем потоке ждал бы GIL и шёл в десятки раз дольше.
    """
    async with asyncio.timeout(60):
        while not ready():
            await asyncio.sleep(0.05)
        await pilot.pause()


async def choose(pilot, key):
    menu = pilot.app.query_one("#menu", OptionList)
    menu.focus()
    menu.highlighted = menu.get_option_index(key)
    await pilot.press("enter")


async def enter(pilot, text):
    pilot.app.query_one("#line", Input).value = text
    await pilot.press("enter")


def use(play):
    async def check():
        app = KenosisApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await play(app, pilot)

    asyncio.run(check())


def test_menu_offers_every_scenario_and_waits_for_a_choice():
    async def play(app, pilot):
        menu = app.query_one("#menu", OptionList)
        for key in ("sim-ocean", "sim-veil", "sim-shore", "lexicon", *(f"run-{n}" for n in SCENARIOS)):
            assert not menu.get_option(key).disabled
        assert status(app) == IDLE and app.query_one("#line", Input).disabled

    use(play)


def test_council_demo_and_live_stop(monkeypatch):
    from kenosis.llm import ChatModel

    async def play(app, pilot):
        await choose(pilot, "sim-council")
        await until(pilot, lambda: "Иду на свет" in " ".join(feed(app).split()))
        assert "GABRIEL" in talk(app) and "METATRON" in talk(app)
        started = asyncio.Event()

        async def wait_for_api(*args):
            started.set()
            await asyncio.Future()

        monkeypatch.setenv("OPEN_ROUTER_API", "test")
        monkeypatch.setattr(ChatModel, "choose", wait_for_api)
        app.query_one("#voices", Select).value = Voices.MIX
        await pilot.pause()
        await choose(pilot, "sim-council")
        await until(pilot, started.is_set)
        await pilot.press("f4")
        await until(pilot, lambda: "Сеанс остановлен" in feed(app))
        assert "всего до 15" in feed(app)

    use(play)


def test_ocean_is_controlled_from_the_window():
    async def play(app, pilot):
        await choose(pilot, "sim-ocean")
        await until(pilot, lambda: "INTEGRITY INTACT" in status(app))
        await enter(pilot, "/раскол")
        await until(pilot, lambda: "INTEGRITY DEGRADED" in status(app))
        await enter(pilot, "/сверить гладь")
        await until(pilot, lambda: "INTEGRITY INTACT" in status(app))
        await enter(pilot, "Снег")
        await until(pilot, lambda: "Среда: Снег" in talk(app))
        await enter(pilot, "/раскрытие")
        await until(pilot, lambda: "INTEGRITY COLLAPSED" in status(app))
        await enter(pilot, "/новый")
        await until(pilot, lambda: "OBS/OCEAN#2" in status(app))
        await enter(pilot, "/выход")
        await until(pilot, lambda: "Завершено" in status(app))
        assert app.query_one("#line", Input).disabled
        assert app.query_one("#menu", OptionList).has_focus

    use(play)


def test_journal_and_dialogue_are_kept_apart():
    async def play(app, pilot):
        await choose(pilot, "sim-ocean")
        await until(pilot, lambda: "Бета: Я здесь" in talk(app) and "/ БЕТА" in feed(app))
        assert app.query_one("#dialogue").display
        assert "Я здесь" not in feed(app) and "PROTOCOL LEVEL:" in feed(app)
        assert "[INFO]" not in talk(app) and "SAY-" not in talk(app)
        await choose(pilot, "run-cogito")  # у сценария одна лента: порядок рассказа важен
        await until(pilot, lambda: "All of them." in feed(app))
        assert not app.query_one("#dialogue").display and not talk(app)

    use(play)


def test_speech_does_not_disturb_the_line_being_typed():
    async def play(app, pilot):
        await choose(pilot, "sim-ocean")
        line = app.query_one("#line", Input)
        await until(pilot, lambda: line.has_focus)
        await pilot.press(*"/рас")
        await until(pilot, lambda: "Бета: Я здесь" in talk(app))
        assert line.value == "/рас"
        await until(pilot, lambda: line._suggestion == "/раскрытие")
        await pilot.press("escape")  # меню открыто, сеанс продолжается
        assert not line.disabled and "Завершено" not in status(app)

    use(play)


def test_new_choice_ends_the_previous_session_first():
    async def play(app, pilot):
        await choose(pilot, "sim-ocean")
        await until(pilot, lambda: "INTEGRITY INTACT" in status(app))
        told = []
        tell = app.tell
        app.tell = lambda text: (told.append(text), tell(text))
        await choose(pilot, "run-cogito")
        await until(pilot, lambda: "Завершено" in status(app) and "All of them." in feed(app))
        assert any("LEAVE-" in text for text in told)  # вышли сами, а не оборваны
        assert "LEAVE-" not in feed(app)  # лента уже принадлежит сценарию

    use(play)


def test_only_the_last_of_quick_choices_is_played():
    async def play(app, pilot):
        await choose(pilot, "sim-ocean")
        await until(pilot, lambda: "INTEGRITY INTACT" in status(app))
        menu = app.query_one("#menu", OptionList)
        for key in ("run-fleet", "run-cogito"):  # второй выбор раньше, чем закончился сеанс
            app._choose(OptionList.OptionSelected(menu, menu.get_option(key), 0))
        await until(pilot, lambda: "All of them." in feed(app))
        assert "С каналом" not in feed(app)

    use(play)


def test_missing_key_is_reported_and_the_window_stays(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("GROQ_API_KEY", "KENOSIS_A_KEY", "KENOSIS_A_URL"):
        monkeypatch.delenv(name, raising=False)

    async def play(app, pilot):
        app.query_one("#voices", Select).value = Voices.LIVE
        await pilot.pause()
        await choose(pilot, "sim-ocean")
        await until(pilot, lambda: "нужен GROQ_API_KEY" in feed(app))
        await choose(pilot, "lexicon")
        await until(pilot, lambda: not app.query_one("#line", Input).disabled)
        await enter(pilot, "tehom")
        await until(pilot, lambda: "TEHOM" in feed(app))
        await pilot.press("f4")
        await until(pilot, lambda: "Словарь Плеромы. Завершено" in status(app))

    use(play)


def test_gabriel_meets_providence_in_the_window():
    async def play(app, pilot):
        await choose(pilot, "sim-shore")
        await until(pilot, lambda: "Снаружи видно: INTACT" in status(app))
        await enter(pilot, "коснуться")
        await until(pilot, lambda: "Я вижу круги" in feed(app))
        await pilot.press("f4")
        await until(pilot, lambda: "Вы вышли" in feed(app))

    use(play)


def test_without_a_terminal_the_app_asks_for_a_command(capsys):
    with pytest.raises(SystemExit) as error:
        main([])
    assert error.value.code == 2
    assert "нужен терминал" in capsys.readouterr().err
