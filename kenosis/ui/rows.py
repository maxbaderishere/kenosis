"""Список записей, который правят прямо в окне: строку можно добавить и убрать."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label


@dataclass(frozen=True, slots=True)
class Column:
    """Поле записи: подсказка, ширина и допускаются ли только цифры."""

    hint: str
    width: int | None = None  # None: всё оставшееся место
    digits: bool = False


Dialog = Callable[[], ModalScreen[tuple[str, str] | None]]


class Row(Horizontal):
    """Одна запись: поля в строку и кнопка, которая её убирает."""

    def __init__(self, columns: Sequence[Column], values: Sequence[str]) -> None:
        super().__init__(classes="row")
        self._columns = columns
        self._values = values

    def compose(self) -> ComposeResult:
        for column, value in zip(self._columns, self._values, strict=True):
            cell = Input(value, placeholder=column.hint, compact=True, select_on_focus=False,
                         restrict=r"[0-9]*" if column.digits else None)  # fmt: skip
            cell.styles.width = column.width or "1fr"
            yield cell
        yield Button("×", classes="drop", compact=True, tooltip="Убрать строку")

    @property
    def values(self) -> tuple[str, ...]:
        """Значения полей без пробелов по краям."""
        return tuple(cell.value.strip() for cell in self.query(Input))


class Rows(Vertical):
    """Список записей с кнопкой добавления: участники, предметы или события сценария."""

    def __init__(self, title: str, columns: Sequence[Column], add: str, *, id: str, hint: str = "",
                 dialog: Dialog | None = None) -> None:
        """``dialog``: окно, в котором заполняют новую запись. Без него появляется пустая строка."""
        super().__init__(id=id, classes="panel rows")
        self.border_title = title
        self._columns = columns
        self._add = add
        self._hint = hint
        self._dialog = dialog

    def compose(self) -> ComposeResult:
        if self._hint:
            yield Label(self._hint, classes="hint")
        yield Vertical(classes="body")
        yield Button(self._add, classes="add", compact=True)

    @property
    def values(self) -> list[tuple[str, ...]]:
        """Записи по порядку. Полностью пустые строки не считаются."""
        return [row.values for row in self.query(Row) if any(row.values)]

    async def load(self, records: Iterable[Sequence[str]]) -> None:
        """Заменить все записи новыми."""
        body = self.query_one(".body", Vertical)
        await body.remove_children()
        await body.mount_all([Row(self._columns, record) for record in records])

    @on(Button.Pressed, ".add")
    async def _append(self, event: Button.Pressed) -> None:
        event.stop()
        if self._dialog:
            self.app.push_screen(self._dialog(), self._fill)
            return
        row = await self._mount_row([""] * len(self._columns))
        row.query(Input).first().focus()

    async def _fill(self, record: Sequence[str] | None) -> None:
        if record:
            await self._mount_row(record)
            self.query_one(".add").focus()

    async def _mount_row(self, record: Sequence[str]) -> Row:
        row = Row(self._columns, record)
        await self.query_one(".body", Vertical).mount(row)
        return row

    @on(Button.Pressed, ".drop")
    async def _drop(self, event: Button.Pressed) -> None:
        event.stop()
        if isinstance(row := event.button.parent, Row):
            await row.remove()
