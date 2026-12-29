"""Окна поверх экрана: предмет сцены и готовые окружения. Они только возвращают выбор."""

from __future__ import annotations

from collections.abc import Iterable
from typing import ClassVar

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.events import Key
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, OptionList, Static, TextArea
from textual.widgets.option_list import Option

from kenosis.errors import NullSpaceError
from kenosis.matter import MAX_LOOK, MAX_NAME, described, thing_id
from kenosis.observe.places import PLACES


class Look(TextArea):
    """Описание в несколько строк. Enter завершает ввод: перенос строки в описании не нужен."""

    class Submitted(Message):
        """Описание закончено, нажат Enter."""

        pass

    async def _on_key(self, event: Key) -> None:
        if event.key == "enter":
            event.stop()
            event.prevent_default()
            self.post_message(self.Submitted())  # остальные клавиши Textual сам передаст TextArea


class ThingDialog(ModalScreen[tuple[str, str] | None]):
    """Название и описание предмета. Окно закрывается, только когда предмет возможен.

    ``taken``: имена предметов, которые уже есть. ``subjects``: имена участников.
    С ``name`` окно правит существующий предмет, и название в нём не меняется.
    """

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "dismiss", "Закрыть")]

    def __init__(self, name: str = "", look: str = "", *, taken: Iterable[str] = (),
                 subjects: Iterable[str] = ()) -> None:
        super().__init__()
        self._name_given = name
        self._look = look
        self._taken = tuple(taken)
        self._subjects = tuple(subjects)

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog") as dialog:
            dialog.border_title = "Изменить предмет" if self._name_given else "Новый предмет"
            yield Label("Название")
            yield Input(self._name_given, id="thing-name", placeholder="Например, фонарь", compact=True,
                        max_length=MAX_NAME, disabled=bool(self._name_given), select_on_focus=False)
            yield Label("Описание")
            yield Look(self._look, id="thing-look", compact=True,
                       placeholder="Как он выглядит. Например, стоит на камне и горит ровным светом")
            yield Static(id="thing-error", markup=False)
            with Horizontal(classes="actions"):
                yield Button("Сохранить" if self._name_given else "Добавить", id="thing-apply", compact=True)
                yield Button("Отмена", id="thing-cancel", compact=True)

    def on_mount(self) -> None:
        look = self.query_one(Look)
        look.move_cursor(look.document.end)
        (look if self._name_given else self.query_one("#thing-name", Input)).focus()

    @on(Input.Submitted, "#thing-name")
    def _named(self, event: Input.Submitted) -> None:
        event.stop()
        self.query_one(Look).focus()

    @on(Button.Pressed, "#thing-cancel")
    def _cancel(self) -> None:
        self.dismiss(None)

    @on(Look.Submitted)
    @on(Button.Pressed, "#thing-apply")
    def _apply(self) -> None:
        name = " ".join(self.query_one("#thing-name", Input).value.split())
        try:
            if not name:
                raise ValueError("Укажите название предмета")
            object_id, look = described(name, self.query_one(Look).text, self._subjects)
            if not self._name_given and object_id in self._occupied():
                raise ValueError(f"Предмет «{name}» уже есть")
        except (ValueError, NullSpaceError) as error:
            reason = str(error)
            self.query_one("#thing-error", Static).update(f"{reason[:1].upper()}{reason[1:]}")
            return
        self.dismiss((name, look))

    def _occupied(self) -> set[str]:
        occupied = set()
        for name in self._taken:
            try:
                occupied.add(thing_id(name))
            except NullSpaceError:  # недописанная строка сценария имени ещё не занимает
                continue
        return occupied


class PlaceMenu(ModalScreen[str | None]):
    """Готовые окружения. Возвращает описание, которое ещё можно поправить."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "dismiss", "Закрыть")]

    def compose(self) -> ComposeResult:
        options: list[Option | None] = []
        for place in PLACES:
            told = Text.assemble((place.title, "bold"), "\n", (place.premise, "#b4bec8"))
            options += [Option(told, place.title), None]
        with Vertical(classes="dialog") as dialog:
            dialog.border_title = "Готовые окружения"
            yield OptionList(*options[:-1], id="places")
            yield Label("Enter — подставить описание, Esc — закрыть", classes="hint")

    @on(OptionList.OptionSelected, "#places")
    def _pick(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.dismiss(next(place.premise for place in PLACES if place.title == event.option.id))
