"""Приложение: сценарии ведущего, живой сеанс, правка сцены и показания в одном окне."""

import asyncio
import io
from dataclasses import replace

import pytest
from rich.console import Console
from textual.widgets import Button, Digits, Input, OptionList, RichLog, Select, Static, TextArea

from kenosis.app import IDLE, KenosisApp
from kenosis.cli import main
from kenosis.language import Language
from kenosis.llm import ModelError
from kenosis.observe.casting import Voices
from kenosis.observe.places import PLACES
from kenosis.observe.plan import Cue, Part, Plan, PlanStore, Thing
from kenosis.ui.console import CommandMenu
from kenosis.ui.dialogs import PlaceMenu, ThingDialog
from kenosis.ui.editor import PlanEditor

HARBOR = Plan("Гавань", premise="Туман над водой.", things=(Thing("маяк", "тёмный"),))
FOREST = Plan("Лес", parts=(Part("Гамма", "Ищет тропу."),), cues=(Cue(600, "Снег"),), ceiling=3, limit=5)


def feed(app):
    return "\n".join(line.text for line in app.query_one("#feed", RichLog).lines)


def talk(app):
    return "\n".join(line.text for line in app.query_one("#talk", RichLog).lines)


def status(app):
    return str(app.query_one("#status", Static).render())


def message(app):
    return str(app.query_one("#plan-message", Static).render())


def gauge(app, key):
    console = Console(width=60, record=True, file=io.StringIO())
    console.print(app.query_one(f"#gauge-{key}", Static).content)
    return console.export_text()


def percent(app):
    return app.query_one("#percent", Digits).value


def things(app):
    options = app.query_one("#things", OptionList).options
    return [option.id for option in options if option.id]


def warnings(app):
    return " ".join(note.message for note in app._notifications)


async def until(pilot, ready):
    """Дождаться состояния окна, не угадывая паузу."""
    async with asyncio.timeout(60):
        while not ready():
            await asyncio.sleep(0.05)
        await pilot.pause()


async def enter(pilot, text):
    pilot.app.query_one("#line", Input).value = text
    pilot.app.query_one("#line", Input).focus()
    await pilot.press("enter")


async def press(pilot, selector):
    """Нажать кнопку, даже если она ниже видимой части."""
    pilot.app.screen.query_one(selector, Button).press()
    await pilot.pause()


async def add_thing(pilot, button, name, look):
    """Открыть окно предмета, заполнить его и подтвердить."""
    await press(pilot, button)
    await until(pilot, lambda: isinstance(pilot.app.screen, ThingDialog))
    pilot.app.screen.query_one("#thing-name", Input).value = name
    pilot.app.screen.query_one("#thing-look", TextArea).text = look
    await press(pilot, "#thing-apply")


@pytest.fixture
def use(tmp_path):
    """Открыть окно с двумя сохранёнными сценариями. Первым открыта «Гавань»."""
    store = PlanStore(tmp_path)
    for plan in (HARBOR, FOREST):
        store.save(plan)

    def run(play, size=(150, 50)):
        async def check():
            app = KenosisApp(tmp_path)
            async with app.run_test(size=size, notifications=True) as pilot:
                await pilot.pause()
                await play(app, pilot)

        asyncio.run(check())

    return run


async def launch(app, pilot):
    await pilot.press("f5")
    await until(pilot, lambda: app._source is not None)


# --- сценарии ---


def test_only_saved_plans_are_listed(use):
    async def play(app, pilot):
        plans = app.query_one("#plans", OptionList)
        assert [option.id for option in plans.options] == ["Гавань", "Лес"]
        assert app.query_one(PlanEditor).draft() == HARBOR
        assert status(app) == IDLE and app.query_one("#line", Input).disabled
        await pilot.press("down", "enter")
        await until(pilot, lambda: app.query_one("#plan-title", Input).value == "Лес")
        assert app.query_one(PlanEditor).draft() == FOREST

    use(play)


def test_unsaved_changes_are_not_lost_silently(use):
    async def play(app, pilot):
        app.query_one("#plan-title", Input).value = "Черновик"
        await press(pilot, "#plan-new")
        assert app.query_one("#plan-confirm").display
        await press(pilot, "#plan-cancel")
        assert app.query_one("#plan-title", Input).value == "Черновик"
        await press(pilot, "#plan-new")
        await press(pilot, "#plan-discard")
        await until(pilot, lambda: not app.query_one("#plan-title", Input).value)
        await until(pilot, lambda: not app.query_one("#plan-confirm").display)

    use(play)


def test_plan_is_built_and_saved(use, tmp_path):
    async def play(app, pilot):
        await press(pilot, "#plan-new")
        app.query_one("#plan-title", Input).value = "Маяк"
        await add_thing(pilot, "#plan-things .add", "фонарь", "горит")
        await until(pilot, lambda: len(app.query("#plan-things Row")) == 1)
        name, look = app.query("#plan-things Input").results(Input)
        assert (name.value, look.value) == ("фонарь", "горит")
        name.value, look.value = "Ковчег", "сундук"  # строку можно править и на месте
        await pilot.press("f5")
        await pilot.pause()
        assert "не представима" in message(app) and app._lines is None  # не запущено
        name.value, look.value = "фонарь", "горит"
        for _ in range(2):  # свой файл перезаписывается без вопросов
            await pilot.press("ctrl+s")
            await pilot.pause()
            assert (tmp_path / "Маяк.json").exists() and "Сохранено" in message(app)
        assert app.query_one("#plans", OptionList).highlighted_option.id == "Маяк"

    use(play)


def test_broken_file_does_not_stop_the_window(tmp_path):
    (tmp_path / "А.json").write_text("{", encoding="utf-8")

    async def check():
        app = KenosisApp(tmp_path)
        async with app.run_test(size=(150, 50)) as pilot:
            await pilot.pause()
            assert "не JSON" in message(app)
            assert app.query_one("#plans", OptionList).options[0].id == "А"
            assert len(app.query("#plan-parts Row")) == 2  # можно собрать новый

    asyncio.run(check())


# --- сеанс ---


def test_journal_and_dialogue_are_kept_apart(use):
    async def play(app, pilot):
        await launch(app, pilot)
        await until(pilot, lambda: "Бета: Я здесь" in talk(app) and "/ БЕТА" in feed(app))
        assert "Среда: Туман над водой." in talk(app)
        assert "Я здесь" not in feed(app) and "PROTOCOL LEVEL:" in feed(app)
        assert "/раскрытие" not in feed(app)  # команды открывает F6, журнал они не занимают
        assert "[INFO]" not in talk(app) and "SAY-" not in talk(app)

    use(play)


def test_speech_does_not_disturb_the_line_being_typed(use):
    async def play(app, pilot):
        await launch(app, pilot)
        line = app.query_one("#line", Input)
        await until(pilot, lambda: line.has_focus)
        await pilot.press(*"/рас")
        await until(pilot, lambda: "Бета: Я здесь" in talk(app))
        await until(pilot, lambda: line._suggestion == "/раскрытие")
        assert line.value == "/рас"
        await pilot.press("f2")  # открыты сценарии, сеанс продолжается
        assert not line.disabled and "идёт" in status(app)

    use(play)


def test_finished_session_keeps_the_last_reading_and_locks_the_controls(use):
    async def play(app, pilot):
        await launch(app, pilot)
        await pilot.press("f4")
        await until(pilot, lambda: "Гавань: завершено" in status(app))
        assert "0 из 2" in gauge(app, "members") and percent(app) == "-"
        for selector in ("#line", "#open-commands", "#scene", "#admit"):
            assert app.query_one(selector).disabled

    use(play)


def test_new_launch_ends_the_previous_session_first(use):
    async def play(app, pilot):
        await launch(app, pilot)
        told = []
        tell = app.tell
        app.tell = lambda text: (told.append(text), tell(text))
        for title in ("Пропущен", "Лес"):  # второй запуск раньше, чем закончился первый сеанс
            app._start(PlanEditor.Launch(replace(FOREST, title=title), Voices.LOCAL))
        await until(pilot, lambda: "Лес: идёт" in status(app) and app._source is not None)
        assert any("LEAVE-" in text for text in told)  # вышли сами, а не оборваны
        assert "LEAVE-" not in feed(app) and "Гамма" in gauge(app, "members")
        assert not any("Пропущен" in text for text in told)

    use(play)


def test_missing_key_is_reported_and_the_window_stays(use, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("GROQ_API_KEY", "KENOSIS_A_KEY", "KENOSIS_A_URL"):
        monkeypatch.delenv(name, raising=False)

    async def play(app, pilot):
        app.query_one("#voices", Select).value = Voices.LIVE
        await pilot.pause()
        await pilot.press("f5")
        await until(pilot, lambda: "нужен GROQ_API_KEY" in feed(app))
        assert "GROQ_API_KEY" in warnings(app) and "завершено" in status(app)
        await pilot.press("f2")
        app.query_one("#voices", Select).value = Voices.LOCAL
        await pilot.pause()
        await launch(app, pilot)

    use(play)


def test_ollama_offers_installed_models_and_has_no_limit(use, monkeypatch):
    found = {"other:1b": 10**9, "qwen3.5:4b": 3_300_000_000}
    monkeypatch.setattr("kenosis.ui.editor.installed", lambda: found)
    runs = []

    async def record(stage, plan, voices, *, ask, model, language):
        runs.append((voices, model, language))

    monkeypatch.setattr("kenosis.app.simulate", record)

    async def play(app, pilot):
        voices, model = app.query_one("#voices", Select), app.query_one("#model", Select)
        limit = app.query_one("#plan-limit", Input)
        assert not model.display and limit.display
        voices.value = Voices.OLLAMA
        await until(pilot, lambda: not model.is_blank())
        assert model.display and model.value == "qwen3.5:4b" and not limit.display
        assert app.query_one("#plan-no-limit").display
        language = app.query_one("#language", Select)
        assert language.display and language.value == Language.RUSSIAN
        model.value, language.value = "other:1b", Language.ENGLISH
        await pilot.pause()
        app.query_one(PlanEditor).launch()
        await until(pilot, lambda: len(runs) == 1)
        voices.value = Voices.LOCAL
        await until(pilot, lambda: not model.display and limit.display and not language.display)
        app.query_one(PlanEditor).launch()
        await until(pilot, lambda: len(runs) == 2)
        assert runs == [(Voices.OLLAMA, "other:1b", Language.ENGLISH), (Voices.LOCAL, "", Language.ENGLISH)]

    use(play)


def test_ollama_problems_are_explained_before_the_launch(use, monkeypatch):
    def refuse():
        raise ModelError("Нет связи с Ollama")

    async def play(app, pilot):
        voices = app.query_one("#voices", Select)
        monkeypatch.setattr("kenosis.ui.editor.installed", refuse)
        voices.value = Voices.OLLAMA
        await until(pilot, lambda: "Нет связи с Ollama" in message(app))
        voices.value = Voices.LOCAL
        await until(pilot, lambda: not message(app))
        monkeypatch.setattr("kenosis.ui.editor.installed", dict)
        voices.value = Voices.OLLAMA
        await until(pilot, lambda: "ollama pull" in message(app))

    use(play)


def test_window_closes_in_the_middle_of_a_session(use):
    async def play(app, pilot):
        await launch(app, pilot)
        await pilot.press("ctrl+q")
        await asyncio.sleep(0.6)  # таймер показаний успеет сработать

    use(play)


# --- правка идущей сцены ---


def test_objects_are_edited_while_voices_talk(use):
    async def play(app, pilot):
        await launch(app, pilot)
        assert things(app) == ["маяк"]
        await add_thing(pilot, "#add-thing", "Старый Фонарь", "горит:\nровно")
        await until(pilot, lambda: things(app) == ["маяк", "старый фонарь"])
        assert "Среда: Появляется предмет «старый фонарь»: горит: ровно" in talk(app)

        listed = app.query_one("#things", OptionList)
        listed.focus()
        listed.highlighted = 0
        await pilot.press("enter")
        await until(pilot, lambda: isinstance(app.screen, ThingDialog))
        name, look = app.screen.query_one("#thing-name", Input), app.screen.query_one("#thing-look", TextArea)
        assert name.value == "маяк" and name.disabled and look.text == "тёмный" and look.has_focus
        await pilot.press(*", спит", "enter")
        await until(pilot, lambda: "Теперь «маяк»: тёмный, спит" in talk(app))
        app.query_one("#replace-place").focus()
        await pilot.press("delete")  # в стороне от списка клавиша ничего не удаляет
        await press(pilot, "#remove-thing")
        await until(pilot, lambda: things(app) == ["старый фонарь"])
        listed.focus()
        await pilot.press("delete")
        await until(pilot, lambda: not things(app))
        assert app.query_one("#remove-thing").disabled and app.query_one("#edit-thing").disabled

    use(play)


@pytest.mark.parametrize(("name", "look", "reason"), [
    ("", "горит", "Укажите название"), ("стол", " ", "как предмет выглядит"), ("Маяк", "второй", "уже есть"),
    ("Альфа", "двойник", "субъект"), ("Ковчег", "сундук", "не представима"), ("стол", "а" * 201, "длиннее 200"),
])  # fmt: skip
def test_impossible_object_is_explained_in_its_dialog(use, name, look, reason):
    async def play(app, pilot):
        for add in ("#plan-things .add", "#add-thing"):  # сценарий и идущая сцена
            if add == "#add-thing":
                await launch(app, pilot)
            await add_thing(pilot, add, name, look)
            dialog = app.screen
            assert isinstance(dialog, ThingDialog)
            assert reason in str(dialog.query_one("#thing-error", Static).render())
            assert dialog.query_one("#thing-look", TextArea).text == look  # введённое не пропало
            await pilot.press("escape")
            await until(pilot, lambda: len(app.screen_stack) == 1)
        assert things(app) == ["маяк"] and app.query_one(PlanEditor).draft() == HARBOR

    use(play)


def test_ready_environment_is_chosen_for_the_plan_and_for_the_scene(use):
    async def play(app, pilot):
        await press(pilot, "#plan-place")
        await until(pilot, lambda: isinstance(app.screen, PlaceMenu))
        await pilot.press("down", "enter")
        await until(pilot, lambda: app.query_one("#plan-premise", TextArea).text == PLACES[1].premise)
        await launch(app, pilot)
        assert f"Среда: {PLACES[1].premise[:20]}" in talk(app)
        await press(pilot, "#choose-place")
        await until(pilot, lambda: isinstance(app.screen, PlaceMenu))
        await pilot.press("down", "down", "enter")
        area = app.query_one("#environment", TextArea)
        await until(pilot, lambda: area.text == PLACES[2].premise)
        assert "Окружение изменилось" not in talk(app)  # пока только в поле
        await pilot.press("enter")
        await until(pilot, lambda: "Среда: Окружение изменилось" in talk(app))

    use(play)


def test_ready_environments_are_valid_and_distinct():
    assert len({place.title for place in PLACES}) == len({place.premise for place in PLACES}) == len(PLACES)
    assert all(Plan(premise=place.premise).setting.premise == place.premise for place in PLACES)


def test_director_speaks_as_a_separate_voice(use):
    async def play(app, pilot):
        await launch(app, pilot)
        await enter(pilot, "Кто здесь?")
        await until(pilot, lambda: "Голос извне: Кто здесь?" in talk(app))
        await until(pilot, lambda: "Слышу тебя, но не вижу" in talk(app))
        await enter(pilot, "/событие Пошёл снег.")
        await until(pilot, lambda: "Среда: Пошёл снег." in talk(app))

    use(play)


def test_environment_is_replaced_and_restored(use):
    async def play(app, pilot):
        await launch(app, pilot)
        area = app.query_one("#environment", TextArea)
        assert area.text == HARBOR.premise
        area.text = "Лес под снегом.\nТихо."
        await press(pilot, "#replace-place")
        await until(pilot, lambda: "Теперь здесь: Лес под снегом. Тихо." in talk(app))
        await until(pilot, lambda: area.text == "Лес под снегом. Тихо.")
        await press(pilot, "#restore-place")
        await until(pilot, lambda: f"Теперь здесь: {HARBOR.premise}" in talk(app))
        assert area.text == HARBOR.premise and things(app) == ["маяк"]

    use(play)


def test_readings_do_not_erase_unfinished_edits(use):
    async def play(app, pilot):
        await launch(app, pilot)
        area = app.query_one("#environment", TextArea)
        area.focus()
        area.move_cursor(area.document.end)
        await pilot.press(*" Ночь")
        cursor = area.cursor_location
        await enter(pilot, "/создать стол: белый")
        await enter(pilot, "/окружение Лес")
        await until(pilot, lambda: "Теперь здесь: Лес" in talk(app) and "стол" in things(app))
        await asyncio.sleep(1.2)  # за это время показания обновятся несколько раз
        assert area.text == f"{HARBOR.premise} Ночь" and area.cursor_location == cursor

    use(play)


def test_refused_edit_is_shown_over_the_window(use):
    async def play(app, pilot):
        await launch(app, pilot)
        await enter(pilot, "/создать маяк: второй")
        await until(pilot, lambda: "уже есть" in warnings(app))
        assert things(app) == ["маяк"]

    use(play)


def test_newcomer_is_admitted_from_the_panel(use):
    async def play(app, pilot):
        await launch(app, pilot)
        app.query_one("#newcomer", Input).value = "Гамма"
        await press(pilot, "#admit-newcomer")
        await until(pilot, lambda: "3 из 3" in gauge(app, "members"))

    use(play)


# --- показания и команды ---


def test_stability_follows_the_scene(use):
    async def play(app, pilot):
        await launch(app, pilot)
        assert percent(app) == "100" and "50/50" in gauge(app, "stability")
        await enter(pilot, "/раскол")
        await until(pilot, lambda: percent(app) == "55")
        assert "DEGRADED" in gauge(app, "ocean") and "две версии" in gauge(app, "stability")
        await enter(pilot, "/сверить гладь")
        await until(pilot, lambda: percent(app) == "100")
        await enter(pilot, "/раскрытие")
        await until(pilot, lambda: percent(app) == "0")
        await enter(pilot, "/новый")
        await until(pilot, lambda: percent(app) == "100")

    use(play)


def test_command_list_runs_commands_and_the_session_goes_on_under_it(use):
    async def play(app, pilot):
        await launch(app, pilot)
        await pilot.press("f6")
        await until(pilot, lambda: isinstance(app.screen, CommandMenu))
        await until(pilot, lambda: "Бета: Я здесь" in talk(app))  # беседа под списком продолжается
        commands = app.screen.query_one("#commands", OptionList)
        commands.highlighted = commands.get_option_index("/раскол")
        await pilot.press("enter")
        await until(pilot, lambda: percent(app) == "55")
        await pilot.press("f6")
        await until(pilot, lambda: isinstance(app.screen, CommandMenu))
        commands = app.screen.query_one("#commands", OptionList)
        commands.highlighted = commands.get_option_index("/уровень Q-")
        await pilot.press("enter")
        line = app.query_one("#line", Input)
        await until(pilot, lambda: line.has_focus)
        await pilot.press("3", "enter")  # начатую команду дописывает ведущий
        await until(pilot, lambda: "Потолок: Q-3" in feed(app))

    use(play)


def test_every_listed_command_is_known_to_the_director():
    from kenosis.clocks import run_virtual
    from kenosis.observe.director import Director
    from kenosis.observe.session import Observation
    from kenosis.stage import Stage
    from kenosis.ui.console import _GROUPS

    async def known():
        return Director(Observation(Stage(lambda _: None), (None, None))).commands

    commands = run_virtual(known())
    assert all(c.line.split()[0] in commands for _, group in _GROUPS for c in group)


def test_glossary_opens_over_the_window(use):
    async def play(app, pilot):
        await pilot.press("f1")
        await pilot.pause()
        await pilot.press(*"tehom")
        await pilot.pause()
        found = str(app.screen.query_one("#found", Static).render())
        assert "TEHOM" in found and "COGITO" not in found.splitlines()
        await pilot.press("escape")
        await pilot.pause()
        assert len(app.screen_stack) == 1

    use(play)


def test_narrow_window_shows_the_scene_under_the_dialogue(use):
    async def play(app, pilot):
        await launch(app, pilot)
        assert app.query_one("#board").region.y > app.query_one("#entry").region.y
        assert app.query_one("#board").region.width == 80

    use(play, size=(80, 40))


def test_without_a_terminal_the_app_asks_for_a_command(capsys):
    with pytest.raises(SystemExit) as error:
        main([])
    assert error.value.code == 2
    assert "нужен терминал" in capsys.readouterr().err
