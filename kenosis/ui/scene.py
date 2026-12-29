"""Правка идущей сцены: окружение и предметы. Уходят те же команды, что набирает ведущий."""

from __future__ import annotations

from functools import partial
from typing import ClassVar

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, OptionList, TextArea
from textual.widgets.option_list import Option

from kenosis.monitor import Reading, ThingReading
from kenosis.observe.orders import CHANGE, CREATE, DISSOLVE
from kenosis.observe.plan import MAX_TEXT
from kenosis.ui.console import Order
from kenosis.ui.dialogs import PlaceMenu, ThingDialog


def _one_line(text: str) -> str:
    return " ".join(text.split())


class SceneEditor(Vertical):
    """Показания обновляются постоянно, но недописанное окружение они не стирают."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("delete", "remove", "Удалить предмет", show=False)]

    def __init__(self) -> None:
        super().__init__(id="scene")
        self._reading: Reading | None = None

    def compose(self) -> ComposeResult:
        with Vertical(classes="panel") as place:
            place.border_title = "Окружение"
            yield TextArea(id="environment", placeholder="Белый океан. Опишите новое окружение", compact=True)
            with Horizontal(classes="actions"):
                yield Button("Сменить", id="replace-place", compact=True)
                yield Button("Готовые…", id="choose-place", compact=True)
                yield Button("Вернуть исходное", id="restore-place", compact=True)
        with Vertical(classes="panel") as objects:
            objects.border_title = "Предметы"
            yield OptionList(id="things", compact=True)
            with Horizontal(classes="actions"):
                yield Button("+ Добавить предмет", id="add-thing", compact=True)
                yield Button("Изменить", id="edit-thing", compact=True,
                             tooltip="Или Enter в списке предметов")  # fmt: skip
                yield Button("Удалить", id="remove-thing", compact=True, classes="final",
                             tooltip="Или клавиша Delete в списке предметов")  # fmt: skip

    def on_mount(self) -> None:
        self._list(())

    # --- показания ---

    def show(self, reading: Reading | None) -> None:
        """Показать состояние сцены. Недописанное окружение остаётся в поле."""
        before, self._reading = self._reading, reading
        place = self.query_one(TextArea)
        if reading is None or before is None or before.space != reading.space:
            place.text = reading.premise if reading else ""
            self._list(reading.things if reading else ())
            return
        if reading.premise != before.premise and _one_line(place.text) in (before.premise, reading.premise):
            place.text = reading.premise
        if reading.things != before.things:
            self._list(reading.things)

    def _list(self, things: tuple[ThingReading, ...]) -> None:
        """Обновить список. Выделение остаётся на том же предмете, даже если он сдвинулся."""
        options = self.query_one("#things", OptionList)
        chosen, place = self._chosen, options.highlighted or 0
        options.clear_options()
        for thing in things:
            told = Text.assemble((thing.name, "bold"), f": {thing.look} ", (f"({thing.maker or 'среда'})", "#8b98a5"))
            options.add_option(Option(told, thing.name))
        if things:
            names = [thing.name for thing in things]
            options.highlighted = names.index(chosen) if chosen in names else min(place, len(names) - 1)
        else:
            options.add_option(Option("Пока нет", disabled=True))
        for button in ("#edit-thing", "#remove-thing"):
            self.query_one(button, Button).disabled = not things

    # --- предметы ---

    @property
    def _chosen(self) -> str | None:
        """Имя выделенного предмета."""
        option = self.query_one("#things", OptionList).highlighted_option
        return option.id if option else None

    @on(Button.Pressed, "#add-thing")
    def _add(self, event: Button.Pressed) -> None:
        event.stop()
        if self._reading:
            dialog = ThingDialog(taken=[thing.name for thing in self._reading.things],
                                 subjects=[member.name for member in self._reading.members])
            self.app.push_screen(dialog, partial(self._order, CREATE))

    @on(OptionList.OptionSelected, "#things")
    @on(Button.Pressed, "#edit-thing")
    def _edit(self, event: OptionList.OptionSelected | Button.Pressed) -> None:
        event.stop()
        things = self._reading.things if self._reading else ()
        if thing := next((t for t in things if t.name == self._chosen), None):
            self.app.push_screen(ThingDialog(thing.name, thing.look), partial(self._order, CHANGE))

    def _order(self, command: str, thing: tuple[str, str] | None) -> None:
        if thing:
            name, look = thing
            self.post_message(Order(f"{command} {name}: {look}"))

    @on(Button.Pressed, "#remove-thing")
    def _drop(self, event: Button.Pressed) -> None:
        event.stop()
        self._remove()

    def action_remove(self) -> None:
        """Клавиша Delete действует только в самом списке."""
        if self.query_one("#things", OptionList).has_focus:
            self._remove()

    def _remove(self) -> None:
        if self._chosen:
            self.post_message(Order(f"{DISSOLVE} {self._chosen}"))

    # --- окружение ---

    @on(Button.Pressed, "#choose-place")
    def _choose_place(self, event: Button.Pressed) -> None:
        event.stop()
        self.app.push_screen(PlaceMenu(), self._fill_place)

    def _fill_place(self, premise: str | None) -> None:
        """Подставить описание. До кнопки «Сменить» участники о нём не узнают."""
        if premise:
            self.query_one(TextArea).text = premise
            self.query_one("#replace-place").focus()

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
