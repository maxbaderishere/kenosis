"""Список записей, который правят прямо в окне: строку можно добавить и убрать."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Input, Label


@dataclass(frozen=True, slots=True)
class Column:
    hint: str
    width: int | None = None  # None: всё оставшееся место
    digits: bool = False


class Row(Horizontal):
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
        return tuple(cell.value.strip() for cell in self.query(Input))


class Rows(Vertical):
    def __init__(self, title: str, columns: Sequence[Column], add: str, *, id: str, hint: str = "") -> None:
        super().__init__(id=id, classes="panel rows")
        self.border_title = title
        self._columns = columns
        self._add = add
        self._hint = hint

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
        body = self.query_one(".body", Vertical)
        await body.remove_children()
        await body.mount_all([Row(self._columns, record) for record in records])

    @on(Button.Pressed, ".add")
    async def _append(self, event: Button.Pressed) -> None:
        event.stop()
        row = Row(self._columns, [""] * len(self._columns))
        await self.query_one(".body", Vertical).mount(row)
        row.query(Input).first().focus()

    @on(Button.Pressed, ".drop")
    async def _drop(self, event: Button.Pressed) -> None:
        event.stop()
        if isinstance(row := event.button.parent, Row):
            await row.remove()
