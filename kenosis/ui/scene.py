"""Правка идущей сцены: окружение и предметы. Уходят те же команды, что набирает ведущий."""

from __future__ import annotations

from typing import ClassVar

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Input, OptionList, TextArea
from textual.widgets.option_list import Option

from kenosis.errors import NullSpaceError
from kenosis.matter import described, thing_name
from kenosis.monitor import Reading, ThingReading
from kenosis.observe.orders import CHANGE, CREATE, DISSOLVE
from kenosis.observe.plan import MAX_TEXT
from kenosis.ui.console import Order

NEW = "+"  # в имени предмета такого знака не бывает


def _one_line(text: str) -> str:
    return " ".join(text.split())


class SceneEditor(Vertical):
    """Показания обновляются постоянно, но недописанную правку они не стирают."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("delete", "remove", "Удалить предмет", show=False)]

    def __init__(self) -> None:
        super().__init__(id="scene")
        self._reading: Reading | None = None
        self._chosen: str | None = None  # предмет, открытый для правки

    def compose(self) -> ComposeResult:
        with Vertical(classes="panel") as place:
            place.border_title = "Окружение"
            yield TextArea(id="environment", placeholder="Белый океан. Опишите новое окружение", compact=True)
            with Horizontal(classes="actions"):
                yield Button("Сменить", id="replace-place", compact=True)
                yield Button("Вернуть исходное", id="restore-place", compact=True)
        with Vertical(classes="panel") as objects:
            objects.border_title = "Предметы"
            yield OptionList(id="things", compact=True)
            yield Input(placeholder="Имя предмета", id="thing-name", compact=True)
            yield Input(placeholder="Как выглядит", id="thing-look", compact=True)
            with Horizontal(classes="actions"):
                yield Button("Добавить", id="apply-thing", compact=True)
                yield Button("Удалить", id="remove-thing", compact=True, classes="final",
                             tooltip="Или клавиша Delete в списке предметов")  # fmt: skip

    def on_mount(self) -> None:
        self._list(())
        self._choose(None)

    # --- показания ---

    def show(self, reading: Reading | None) -> None:
        before, self._reading = self._reading, reading
        place = self.query_one(TextArea)
        if reading is None or before is None or before.space != reading.space:
            place.text = reading.premise if reading else ""
            self._list(reading.things if reading else ())
            self._choose(None)
            return
        if reading.premise != before.premise and _one_line(place.text) in (before.premise, reading.premise):
            place.text = reading.premise
        if reading.things != before.things:
            self._list(reading.things)
            self._follow(before.things, reading.things)

    def _follow(self, before: tuple[ThingReading, ...], now: tuple[ThingReading, ...]) -> None:
        """Предметы изменились. Поля правят только там, где ведущий ничего не дописал."""
        looks = {thing.name: thing.look for thing in now}
        name, look = self.query_one("#thing-name", Input), self.query_one("#thing-look", Input)
        if self._chosen is None:
            appeared = looks.keys() - {thing.name for thing in before}
            if _one_line(name.value).casefold() in appeared:  # заказанный предмет появился
                self._choose(None)
        elif self._chosen not in looks:
            self._choose(None)
        elif look.value == next((t.look for t in before if t.name == self._chosen), None):
            look.value = looks[self._chosen]

    def _list(self, things: tuple[ThingReading, ...]) -> None:
        options = self.query_one("#things", OptionList)
        place = options.highlighted
        options.clear_options()
        options.add_option(Option("+ Новый предмет", NEW))
        for thing in things:
            told = Text.assemble((thing.name, "bold"), f": {thing.look} ", (f"({thing.maker or 'среда'})", "#8b98a5"))
            options.add_option(Option(told, thing.name))
        options.highlighted = min(place or 0, len(things))

    # --- правка ---

    @on(OptionList.OptionSelected, "#things")
    def _open(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self._choose(None if event.option.id == NEW else event.option.id)
        self.query_one("#thing-name" if self._chosen is None else "#thing-look", Input).focus()

    def _choose(self, name: str | None) -> None:
        things = self._reading.things if self._reading else ()
        thing = next((t for t in things if t.name == name), None)
        self._chosen = thing.name if thing else None
        field = self.query_one("#thing-name", Input)
        field.disabled = thing is not None
        field.value = thing.name if thing else ""
        self.query_one("#thing-look", Input).value = thing.look if thing else ""
        self.query_one("#remove-thing", Button).disabled = thing is None
        self.query_one("#apply-thing", Button).label = "Изменить" if thing else "Добавить"

    @on(Button.Pressed, "#apply-thing")
    @on(Input.Submitted)
    def _apply(self, event: Button.Pressed | Input.Submitted) -> None:
        event.stop()
        try:
            object_id, look = described(self.query_one("#thing-name", Input).value,
                                        self.query_one("#thing-look", Input).value)
        except NullSpaceError as error:
            self.notify(str(error), severity="warning")
            return
        self.post_message(Order(f"{CHANGE if self._chosen else CREATE} {thing_name(object_id)}: {look}"))

    @on(Button.Pressed, "#remove-thing")
    def _drop(self, event: Button.Pressed) -> None:
        event.stop()
        self._remove(self._chosen)

    def action_remove(self) -> None:
        """Клавиша Delete в списке убирает выделенный предмет."""
        if self.query_one("#things", OptionList).has_focus:
            option = self.query_one("#things", OptionList).highlighted_option
            self._remove(option.id if option else None)

    def _remove(self, name: str | None) -> None:
        if name and name != NEW:
            self.post_message(Order(f"{DISSOLVE} {name}"))

    @on(Button.Pressed, "#replace-place")
    def _replace(self, event: Button.Pressed) -> None:
        event.stop()
        premise = _one_line(self.query_one(TextArea).text)
        if not 1 <= len(premise) <= MAX_TEXT:
            self.notify(f"Опишите окружение, до {MAX_TEXT} знаков", severity="warning")
        elif self._reading and premise == self._reading.premise:
            self.notify("Окружение уже такое. Сначала измените описание", severity="warning")
        else:
            self.post_message(Order(f"/окружение {premise}"))

    @on(Button.Pressed, "#restore-place")
    def _restore(self, event: Button.Pressed) -> None:
        event.stop()
        if self._reading:
            self.query_one(TextArea).text = self._reading.initial_premise
            self.post_message(Order("/сброс"))
