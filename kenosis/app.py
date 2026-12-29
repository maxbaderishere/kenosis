"""Окно приложения: сценарии ведущего и живая симуляция, которой он управляет.

Части окна лежат в ``ui/``. Своей логики мира здесь нет. Сеанс тот же, что у команды
``observe``: он пишет в ``Stage`` и спрашивает строку через ``Ask``. Поле ввода, команды
и правка сцены отправляют одинаковые строки. Голоса говорят, пока вы печатаете.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from contextlib import suppress
from pathlib import Path
from typing import ClassVar, TypeVar

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.suggester import SuggestFromList
from textual.widgets import Button, ContentSwitcher, Footer, Input, Label, RichLog, Static

from kenosis.monitor import Monitor
from kenosis.observe.launch import simulate
from kenosis.observe.names import ENVIRONMENT, OUTSIDER
from kenosis.observe.plan import PlanStore
from kenosis.stage import Stage
from kenosis.terminal import colorize
from kenosis.ui.console import Command, CommandMenu, Order
from kenosis.ui.editor import PlanEditor
from kenosis.ui.gauges import Gauges
from kenosis.ui.glossary import Glossary
from kenosis.ui.scene import SceneEditor

T = TypeVar("T")
IDLE = "Ничего не запущено"
EDITOR, RUN = "editor", "run"
PLANS = Path("simulations")  # папка сценариев ведущего в текущем каталоге
REFRESH = 0.25  # секунд между показаниями
NO_INPUT = "Запустите сценарий: F5"
INPUT = "Обратитесь к участникам или введите команду со знаком /"
VOICE_COLORS = ("#8fd3e8", "#e8b98f", "#a9d99a", "#d3a6e8", "#e8dc8f", "#9fb4ff")


class AppStage(Stage):
    """Сцена, которая рассказывает в окно. Писать в неё можно из любого потока."""

    guided = True

    def __init__(self, app: KenosisApp) -> None:
        self._app = app
        self._loop = asyncio.get_running_loop()
        super().__init__(lambda text: self._send(app.tell, text))

    def status(self, text: str) -> None:
        """Состояние океана в окне показывают приборы, отдельная строка не нужна."""

    def refuse(self, text: str) -> None:
        """Показать отказ и в ленте, и поверх окна."""
        self.note(text)
        self._send(self._app.warn, text)

    def speech(self, who: str, text: str) -> None:
        """Передать реплику в ленту беседы."""
        self._send(self._app.hear, (who, text))

    def offer(self, commands: Iterable[str]) -> None:
        """Передать окну команды для подсказок ввода."""
        self._send(self._app.suggest, tuple(commands))

    def monitor(self, source: Monitor) -> None:
        """Подключить приборы окна к показаниям сеанса."""
        self._send(self._app.connect_gauges, source)

    def _send(self, show: Callable[[T], None], value: T) -> None:
        self._loop.call_soon_threadsafe(self._deliver, show, value)

    @staticmethod
    def _deliver(show: Callable[[T], None], value: T) -> None:
        with suppress(NoMatches):  # окно уже закрывают, показывать негде
            show(value)


class KenosisApp(App[None]):
    """Окно ведущего: конструктор сценариев и пульт живой симуляции.

    Одновременно идёт один сеанс, следующий ждёт, пока завершится прежний. Команды идущей сцене,
    отданные кнопками, превращаются в те же строки, которые можно набрать руками, поэтому прав у
    окна не больше, чем у командной строки.
    """

    TITLE = "Кенозис"
    ENABLE_COMMAND_PALETTE = False
    CSS_PATH = "ui/app.tcss"
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (110, "-wide")]
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("f2", "editor", "Сценарии", priority=True),
        Binding("f3", "session", "Симуляция", priority=True),
        Binding("f5", "launch", "Запустить", priority=True),
        Binding("ctrl+s", "save", "Сохранить", priority=True),
        Binding("f6", "commands", "Команды", priority=True),
        Binding("f4", "finish", "Завершить", priority=True),
        Binding("ctrl+l", "clear", "Очистить ленты", priority=True),
        Binding("f1", "glossary", "Словарь", priority=True),
        Binding("ctrl+q", "quit", "Выход", priority=True),
    ]

    def __init__(self, plans: Path = PLANS) -> None:
        super().__init__()
        self._store = PlanStore(plans)
        self._source: Monitor | None = None  # показания идущего сеанса
        self._wanted: PlanEditor.Launch | None = None  # что запустили последним
        self._lines: asyncio.Queue[str | None] | None = None  # ввод идущего сеанса
        self._turn = asyncio.Lock()  # следующий сеанс ждёт, пока завершится прежний
        self._speakers: list[str] = []  # в порядке появления, по нему выбирается цвет

    # --- окно ---

    def compose(self) -> ComposeResult:
        with Horizontal(id="top"):
            yield Label("КЕНОЗИС", id="title")
            yield Button("Сценарии", id="open-editor", compact=True)
            yield Button("Симуляция", id="open-run", compact=True)
            yield Static(IDLE, id="status", markup=False)
        with ContentSwitcher(initial=EDITOR, id="main"):
            yield PlanEditor(self._store)
            with Horizontal(id=RUN):
                with Vertical(id="feeds"):
                    with Vertical(id="dialogue", classes="panel") as dialogue:
                        dialogue.border_title = "Беседа"
                        yield RichLog(id="talk", wrap=True, min_width=20, max_lines=5_000)
                    with Vertical(id="journal", classes="panel") as journal:
                        journal.border_title = "Журнал"
                        yield RichLog(id="feed", wrap=True, min_width=20, max_lines=5_000)
                    with Horizontal(id="entry"):
                        yield Input(id="line", disabled=True, placeholder=NO_INPUT)
                        yield Button("Команды", id="open-commands", disabled=True)
                with VerticalScroll(id="board", can_focus=False):
                    yield Gauges()
                    yield SceneEditor()
        yield Footer()

    def on_mount(self) -> None:
        self._show(EDITOR)
        self._set_live(False)
        self.query_one("#plans").focus()
        self.set_interval(REFRESH, self._read_gauges)

    def connect_gauges(self, source: Monitor) -> None:
        """Запомнить, откуда приборам брать показания."""
        self._source = source
        self._read_gauges()
        self.query_one(SceneEditor).disabled = False
        self.query_one("#admit").disabled = False

    def _read_gauges(self) -> None:
        if self._source is None:
            return
        reading = self._source()
        with suppress(NoMatches):  # таймер переживает виджеты закрытого окна
            self.query_one(Gauges).show(reading)
            self.query_one(SceneEditor).show(reading)

    def tell(self, text: str) -> None:
        """Добавить строку в журнал."""
        self.query_one("#feed", RichLog).write(Text.from_ansi(colorize(text)))

    def warn(self, text: str) -> None:
        """Показать предупреждение поверх окна."""
        self.notify(text, severity="warning", markup=False)

    def hear(self, line: tuple[str, str]) -> None:
        """Реплика. Слова голоса журналом не раскрашиваются, выделено только имя."""
        who, text = line
        if who == ENVIRONMENT:
            style = "italic #7f93a8"
        elif who == OUTSIDER:
            style = "bold #d9893b"  # сигнальный цвет окна: это сказали вы
        else:
            if who not in self._speakers:
                self._speakers.append(who)
            style = f"bold {VOICE_COLORS[self._speakers.index(who) % len(VOICE_COLORS)]}"
        self.query_one("#talk", RichLog).write(Text.assemble((f"{who}: ", style), text))

    def suggest(self, commands: tuple[str, ...]) -> None:
        """Подсказывать команды идущего сеанса при вводе."""
        self.query_one("#line", Input).suggester = SuggestFromList(commands, case_sensitive=False)

    def _show(self, part: str) -> None:
        self.query_one("#main", ContentSwitcher).current = part
        self.query_one("#open-editor").set_class(part == EDITOR, "current")
        self.query_one("#open-run").set_class(part == RUN, "current")
        self.refresh_bindings()

    def _set_live(self, live: bool) -> None:
        """Включить ввод ведущего. Сцену включают первые показания, до них править нечего."""
        line = self.query_one("#line", Input)
        line.disabled = self.query_one("#open-commands").disabled = not live
        line.placeholder = INPUT if live else NO_INPUT
        if not live:
            line.clear()
            line.suggester = None
            self.query_one(SceneEditor).disabled = True
            self.query_one("#admit").disabled = True
        self.refresh_bindings()

    # --- ввод ---

    @on(Input.Submitted, "#line")
    def _submit(self, event: Input.Submitted) -> None:
        event.input.clear()
        self._enter(event.value)

    @on(Order)
    def _order(self, event: Order) -> None:
        self._enter(event.line)

    def _enter(self, line: str) -> None:
        if self._lines is not None and line.strip():
            self.tell(f"› {line}")
            self._lines.put_nowait(line)

    @on(Button.Pressed, "#open-commands")
    def action_commands(self) -> None:
        self.push_screen(CommandMenu(), self._run_command)

    def _run_command(self, command: Command | None) -> None:
        if command is None:
            return
        if not command.draft:
            self._enter(command.line)
            return
        line = self.query_one("#line", Input)
        line.value = command.line
        line.cursor_position = len(command.line)
        self.call_after_refresh(line.focus)

    # --- клавиши ---

    @on(Button.Pressed, "#open-editor")
    def action_editor(self) -> None:
        """Открыть сценарии. Идущий сеанс при этом продолжается."""
        self._show(EDITOR)
        self.query_one("#plans").focus()

    @on(Button.Pressed, "#open-run")
    def action_session(self) -> None:
        self._show(RUN)
        line = self.query_one("#line", Input)
        if not line.disabled:
            line.focus()

    def action_launch(self) -> None:
        self.query_one(PlanEditor).launch()

    def action_save(self) -> None:
        self.query_one(PlanEditor).save()

    def action_glossary(self) -> None:
        self.push_screen(Glossary())

    def action_clear(self) -> None:
        for log in self.query(RichLog):
            log.clear()

    def action_finish(self) -> None:
        """Завершить сеанс так же, как это делает конец ввода: все выходят сами."""
        if self._lines is not None:
            self._lines.put_nowait(None)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """В подвале видны только действия, которые сейчас возможны."""
        if len(self.screen_stack) > 1:  # открыт список команд или словарь
            return action not in {b.action for b in self.BINDINGS if isinstance(b, Binding)} or action == "quit"
        editing = self.query_one("#main", ContentSwitcher).current == EDITOR
        match action:
            case "launch" | "save":
                return editing
            case "commands":
                return not editing and self._lines is not None
            case "clear":
                return not editing
            case "finish":
                return self._lines is not None
        return True

    # --- сеансы ---

    @on(PlanEditor.Launch)
    def _start(self, event: PlanEditor.Launch) -> None:
        self._wanted = event
        self.action_finish()
        self.run_worker(self._play(event))
        self.action_session()

    async def _play(self, launch: PlanEditor.Launch) -> None:
        async with self._turn:
            if launch is not self._wanted:
                return  # пока прежний сеанс завершался, запустили другой
            title, stage, lines = launch.plan.title, AppStage(self), asyncio.Queue[str | None]()
            self.action_clear()
            self._speakers.clear()
            self.query_one(Gauges).show(None)
            self.query_one(SceneEditor).show(None)
            self.query_one("#status", Static).update(f"{title}: идёт")
            self._lines = lines
            self._set_live(True)
            self.action_session()
            try:
                await simulate(stage, launch.plan, launch.voices, ask=lines.get, model=launch.model,
                               language=launch.language)
            except ValueError as error:  # например, не задан ключ провайдера
                stage.log("ERROR", str(error))
                self.warn(str(error))
            except Exception as error:
                # Граница приложения: сбой одного сеанса не должен закрывать окно.
                self.log.error(repr(error))
                stage.log("ERROR", f"Сеанс прерван: {type(error).__name__}: {error}")
                self.warn("Сеанс прерван из-за ошибки. Подробности в журнале.")
            finally:
                self._read_gauges()  # последние показания остаются на экране
                self._lines = self._source = None
                with suppress(NoMatches):  # окно могли закрыть посреди сеанса
                    self._set_live(False)
            self.query_one("#status", Static).update(f"{title}: завершено")
