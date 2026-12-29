"""Словарь Плеромы поверх окна. Сеанс под ним продолжается."""

from __future__ import annotations

from typing import ClassVar

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from kenosis.lexicon import look_up


class Glossary(ModalScreen[None]):
    """Словарь Плеромы с поиском по части имени."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape,f1", "dismiss", "Закрыть", priority=True)]

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog") as dialog:
            dialog.border_title = "Словарь Плеромы"
            yield Input(placeholder="Часть имени, например tehom. Esc — закрыть", id="term", compact=True)
            with VerticalScroll():
                yield Static(id="found", markup=False)

    def on_mount(self) -> None:
        self._show("")

    @on(Input.Changed, "#term")
    def _search(self, event: Input.Changed) -> None:
        event.stop()
        self._show(event.value.strip())

    def _show(self, words: str) -> None:
        text = Text()
        for term in look_up(words):
            text.append(f"{term.name}\n", "bold #d9893b")
            if term.expansion:
                text.append(f"{term.expansion}\n", "#8b98a5")
            text.append(f"{term.meaning}\n\n")
        self.query_one("#found", Static).update(text or f"В словаре нет имени «{words}».")
