"""Команды ведущего списком. Каждый пункт отправляет обычную строку ввода."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Label, OptionList
from textual.widgets.option_list import Option

from kenosis.observe.ocean import CALM


class Order(Message):
    """Строка ведущего, собранная окном. Прав у неё столько же, сколько у набранной вручную."""

    def __init__(self, line: str) -> None:
        super().__init__()
        self.line = line


@dataclass(frozen=True, slots=True)
class Command:
    """Пункт меню и строка, которую он отправит."""

    label: str
    line: str
    about: str
    final: bool = False  # необратимо, отмечено цветом
    draft: bool = False  # строку ещё нужно дописать


_GROUPS = (
    ("Посмотреть", (
        Command("Статус", "/статус", "карточка сеанса и расход запросов"),
        Command("Журнал целиком", "/журнал", "карточка, лента событий и сводка узла"),
        Command("Журнал ведущего", "/ведущий", "внешний журнал по всем океанам сеанса"),
        Command("Беседа целиком", "/беседа", "всё, что говорили в этом океане"),
    )),
    ("Испытать", (
        Command("Событие среды…", "/событие ", "допишите, что произошло. Придёт от среды", draft=True),
        Command("Раскол", "/раскол", "две версии воды под одним номером"),
        Command("Телеметрия", "/телеметрия", "потерять телеметрию или вернуть её"),
        Command("Сверить", f"/сверить {CALM}", "согласовать воду и снять изоляцию"),
        Command("Потолок связи…", "/уровень Q-", "допишите цифру от 0 до 4", draft=True),
        Command("Поднять связь…", "/принудить Q-", "без согласия, допишите цифру до 5", draft=True),
        Command("Попытка", "/попытка", "Завеса выдержит, беседа закончится"),
    )),
    ("Океан", (
        Command("Новый океан", "/новый", "исходные условия, войдут все, кто не ушёл сам"),
        Command("Закрыть", "/закрыть", "штатно и навсегда", final=True),
        Command("Раскрытие", "/раскрытие", "LΩ попадёт в среду, океан разрушится", final=True),
    )),
)  # fmt: skip


class CommandMenu(ModalScreen[Command | None]):
    """Меню команд ведущего. Возвращает выбранный пункт, исполняет его не само."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape,f6", "dismiss", "Закрыть")]

    def compose(self) -> ComposeResult:
        self._commands: dict[str, Command] = {}
        options: list[Option | None] = []
        for title, commands in _GROUPS:
            if options:
                options.append(None)
            options.append(Option(Text(title, "#8b98a5"), disabled=True))
            for command in commands:
                self._commands[command.line] = command
                name = Text(f"{command.label:<17}", "#e5776f" if command.final else "bold")
                options.append(Option(name.append(command.about, "not bold #b4bec8"), command.line))
        with Vertical(classes="dialog") as dialog:
            dialog.border_title = "Команды ведущего"
            yield OptionList(*options, id="commands")
            yield Label("Enter — выполнить, Esc — закрыть", classes="hint")

    @on(OptionList.OptionSelected)
    def _pick(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.dismiss(self._commands[event.option.id or ""])
