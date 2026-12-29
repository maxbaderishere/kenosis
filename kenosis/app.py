"""Окно приложения: меню, журнал, беседа, строка состояния и ввод.

Пункты меню описаны в ``menu.py``, своей логики мира здесь нет. Сеансы те же, что у
отдельных команд: они пишут в ``Stage`` и спрашивают строку через ``Ask``. Поле ввода
отделено от лент, поэтому голоса говорят, пока вы печатаете, и строку не рвут.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from typing import ClassVar, TypeVar

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.suggester import SuggestFromList
from textual.widgets import Footer, Input, Label, OptionList, RichLog, Select, Static
from textual.widgets.option_list import Option

from kenosis.menu import Entry, entries
from kenosis.observe.casting import Voices
from kenosis.observe.names import ENVIRONMENT
from kenosis.stage import Stage
from kenosis.terminal import colorize

T = TypeVar("T")
IDLE = "Ничего не запущено. Выберите симуляцию или сценарий в меню."
NO_INPUT = "Ввод включится, когда начнётся симуляция"
VOICE_COLORS = ("#8fd3e8", "#e8b98f", "#a9d99a", "#d3a6e8", "#e8dc8f", "#9fb4ff")


class AppStage(Stage):
    """Сцена, которая рассказывает в окно. Писать в неё можно из любого потока."""

    def __init__(self, app: KenosisApp) -> None:
        self._app = app
        self._loop = asyncio.get_running_loop()
        super().__init__(lambda text: self._send(app.tell, text))

    def status(self, text: str) -> None:
        self._send(self._app.show_status, text)

    def speech(self, who: str, text: str) -> None:
        self._send(self._app.hear, (who, text))

    def offer(self, commands: Iterable[str]) -> None:
        self._send(self._app.suggest, tuple(commands))

    def _send(self, show: Callable[[T], None], value: T) -> None:
        self._loop.call_soon_threadsafe(show, value)


class KenosisApp(App[None]):
    TITLE = "Кенозис"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    Screen { background: #0b1118; color: #cfd8e3; }
    #side { width: 44; background: #101923; padding: 1 1 0 1; }
    #title { text-style: bold; color: #8fd3e8; padding: 0 1; }
    .caption { color: #7f93a8; padding: 1 1 0 1; }
    Select { margin: 0 0 1 0; }
    SelectCurrent { background: #16222f; border: tall #16222f; }
    #menu { background: #101923; border: none; height: 1fr; padding: 0;
            text-wrap: nowrap; text-overflow: ellipsis; scrollbar-size-vertical: 1; }
    #menu > .option-list--option { padding: 0 1; }
    #menu > .option-list--option-disabled { color: #8fd3e8; text-style: bold; }
    #menu > .option-list--option-highlighted { background: #1b2c3d; }
    #menu:focus > .option-list--option-highlighted { background: #25607a; color: #ffffff; }
    #main { padding: 1 2 0 2; }
    #status { height: auto; min-height: 1; padding: 0 1; background: #16222f; }
    #main .caption { padding: 1 0 0 0; }
    #feed, #talk { height: 1fr; background: #0b1118; scrollbar-size-vertical: 1; }
    #feed-title { display: none; }
    #dialogue { height: 1fr; display: none; }
    #line { margin: 1 0 0 0; }
    #line { background: #16222f; border: tall #16222f; }
    #line:focus { border: tall #25607a; }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "menu", "Меню", priority=True),
        Binding("f4", "finish", "Завершить сеанс", priority=True),
        Binding("ctrl+l", "clear", "Очистить ленты", priority=True),
        Binding("ctrl+q", "quit", "Выход", priority=True),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._voices = Voices.LOCAL
        self._autoplay: asyncio.Future[object] | None = None
        self._wanted: Entry | None = None  # что выбрано последним
        self._lines: asyncio.Queue[str | None] | None = None  # ввод текущего сеанса
        self._turn = asyncio.Lock()  # следующий сеанс ждёт, пока завершится прежний
        self._entries = entries(lambda: self._voices)
        self._speakers: list[str] = []  # в порядке появления, по нему выбирается цвет

    # --- окно ---

    def compose(self) -> ComposeResult:
        def group(title: str, prefix: str) -> list[Option]:
            listed = [Option(e.title, k) for k, e in self._entries.items() if k.startswith(prefix)]
            return [Option(title, disabled=True), *listed]

        with Horizontal():
            with Vertical(id="side"):
                yield Label("КЕНОЗИС", id="title")
                yield Label("Голоса участников", classes="caption")
                yield Select([(v.value, v) for v in Voices], value=self._voices,
                             allow_blank=False, compact=True, id="voices")  # fmt: skip
                yield OptionList(
                    *group("Симуляция", "sim-"), None,
                    *group("Сценарии", "run-"), None,
                    *group("Справка", "lexicon"),
                    id="menu", markup=False,
                )  # fmt: skip
            with Vertical(id="main"):
                yield Static(IDLE, id="status")
                yield Label("Технический журнал", classes="caption", id="feed-title")
                yield RichLog(id="feed", wrap=True, min_width=20, max_lines=5_000)
                with Vertical(id="dialogue"):
                    yield Label("Беседа", classes="caption")
                    yield RichLog(id="talk", wrap=True, min_width=20, max_lines=5_000)
                yield Input(id="line", disabled=True, placeholder=NO_INPUT)
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#menu", OptionList).focus()

    def tell(self, text: str) -> None:
        self.query_one("#feed", RichLog).write(Text.from_ansi(colorize(text)))

    def hear(self, line: tuple[str, str]) -> None:
        """Реплика. Слова голоса журналом не раскрашиваются, выделено только имя."""
        who, text = line
        if who == ENVIRONMENT:
            style = "italic #7f93a8"
        else:
            if who not in self._speakers:
                self._speakers.append(who)
            style = f"bold {VOICE_COLORS[self._speakers.index(who) % len(VOICE_COLORS)]}"
        self.query_one("#talk", RichLog).write(Text.assemble((f"{who}: ", style), text))

    def show_status(self, text: str) -> None:
        self.query_one("#status", Static).update(Text.from_ansi(colorize(text)))

    def suggest(self, commands: tuple[str, ...]) -> None:
        self.query_one("#line", Input).suggester = SuggestFromList(commands, case_sensitive=False)

    # --- выбор и ввод ---

    @on(Select.Changed, "#voices")
    def _choose_voices(self, event: Select.Changed) -> None:
        self._voices = Voices(str(event.value))

    @on(OptionList.OptionSelected, "#menu")
    def _choose(self, event: OptionList.OptionSelected) -> None:
        if event.option.id is None:
            return
        self._wanted = entry = self._entries[event.option.id]
        self.action_finish()
        self.run_worker(self._play(entry))

    @on(Input.Submitted, "#line")
    def _submit(self, event: Input.Submitted) -> None:
        event.input.clear()
        if self._lines is not None:
            self.tell(f"› {event.value}")
            self._lines.put_nowait(event.value)

    def action_menu(self) -> None:
        self.query_one("#menu", OptionList).focus()

    def action_clear(self) -> None:
        for log in self.query(RichLog):
            log.clear()

    def action_finish(self) -> None:
        """Завершить сеанс так же, как это делает конец ввода: все выходят сами."""
        if self._lines is not None:
            self._lines.put_nowait(None)
        if self._autoplay is not None:
            self._autoplay.cancel()

    # --- сеансы ---

    async def _play(self, entry: Entry) -> None:
        async with self._turn:
            if entry is not self._wanted:
                return  # пока прежний сеанс завершался, выбрали другой пункт
            self._wanted = None
            lines: asyncio.Queue[str | None] = asyncio.Queue()
            line, stage = self.query_one("#line", Input), AppStage(self)
            self.action_clear()
            self._speakers.clear()
            for part in ("#feed-title", "#dialogue"):  # одну ленту подписывать незачем
                self.query_one(part).display = entry.dialogue
            self.show_status(entry.title)
            if entry.interactive:
                self._lines = lines
                line.disabled = False
                line.placeholder = "Команда или текст. Стрелка вправо дополняет подсказку"
                line.focus()
            try:
                if entry.dialogue and not entry.interactive:
                    self._autoplay = asyncio.ensure_future(entry.play(stage, lines.get))
                    await self._autoplay
                else:
                    await entry.play(stage, lines.get)
            except asyncio.CancelledError:
                if self._autoplay is None or not self._autoplay.cancelled():
                    raise
                stage.note("Сеанс остановлен.")
            except ValueError as error:  # например, не задан ключ провайдера
                stage.log("ERROR", str(error))
            except Exception as error:
                # Граница приложения: сбой одного сеанса не должен закрывать окно.
                self.log.error(repr(error))
                stage.log("ERROR", f"Сеанс прерван: {type(error).__name__}: {error}")
            finally:
                self._autoplay = None
                self._lines = None
                line.clear()
                line.suggester = None
                line.disabled = True
                line.placeholder = NO_INPUT
                if entry.interactive:
                    self.action_menu()
            stage.status(f"{entry.title}. Завершено.")
