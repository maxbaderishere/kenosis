"""Показания симуляции: стабильность, состояние океана и каждого голоса.

Приходят снимком ``Reading``. Мир панель не меняет, а новичка зовёт обычной командой.
"""

from __future__ import annotations

from rich.table import Table
from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Digits, Input, Static

from kenosis.monitor import MemberReading, Reading, VoiceState
from kenosis.stability import Factor, Stability, assess
from kenosis.ui.console import Order

GOOD, WARN, BAD, DIM = "#7fc8a0", "#e0b465", "#e5776f", "#8b98a5"
STEADY, SHAKY = 80, 50  # с какого процента показатель зелёный и жёлтый
BAR = 10
_STATES = {
    "OPEN": GOOD, "INTACT": GOOD, "ISOLATED": WARN, "UNKNOWN": WARN,
    "CLOSED": BAD, "DEGRADED": BAD, "COLLAPSED": BAD,
    VoiceState.THINKING: GOOD, VoiceState.READY: GOOD, VoiceState.PAUSED: "", VoiceState.RETRYING: WARN,
    VoiceState.EXHAUSTED: WARN, VoiceState.FAILED: BAD, VoiceState.STOPPED: DIM, VoiceState.LEFT: WARN,
}  # fmt: skip


def _grid(*ratios: int | None) -> Table:
    table = Table.grid(padding=(0, 1), expand=True)
    for ratio in ratios:
        table.add_column(ratio=ratio, overflow="fold")
    return table


def _state(value: str) -> Text:
    return Text(value, style=_STATES.get(value, ""))


def _color(percent: float) -> str:
    return GOOD if percent >= STEADY else WARN if percent >= SHAKY else BAD


def _clock(seconds: int) -> str:
    minutes, rest = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{rest:02}" if hours else f"{minutes:02}:{rest:02}"


def _member(member: MemberReading) -> Text:
    """Состояние голоса словами: чем занят, сколько молчит и почему отключён."""
    told = _state(member.state)
    if member.fault:
        told.append(f" {member.fault}", DIM)
    if member.silences and member.state in (VoiceState.THINKING, VoiceState.PAUSED):
        told.append(f", молчит ×{member.silences}", DIM)
    return told


class Gauges(Vertical):
    """Приборная панель ведущего: стабильность, океан и каждый участник.

    Панель только читает ``Reading``. Участники её не видят.
    """

    def __init__(self) -> None:
        super().__init__(id="gauges")
        self._shown: Reading | None = None

    def compose(self) -> ComposeResult:
        with Horizontal(classes="panel", id="stability") as stability:
            stability.border_title = "Стабильность, %"
            yield Digits("—", id="percent")
            yield Static("Симуляция не запущена", id="gauge-stability", markup=False)
        with Vertical(classes="panel") as ocean:
            ocean.border_title = "Симуляция"
            yield Static("Нет данных", id="gauge-ocean", markup=False)
        with Vertical(classes="panel") as members:
            members.border_title = "Участники"
            yield Static("Нет данных", id="gauge-members", markup=False)
            with Horizontal(classes="actions", id="admit"):
                yield Input(placeholder="Имя новичка", id="newcomer", compact=True)
                yield Button("Впустить", id="admit-newcomer", compact=True)

    def show(self, reading: Reading | None) -> None:
        """Обновить показания. ``None``: сеанса сейчас нет."""
        if reading == self._shown:
            return
        self._shown = reading
        self._show_stability(assess(reading) if reading else None)
        self.query_one("#gauge-ocean", Static).update(self._ocean(reading) if reading else "Нет данных")
        self.query_one("#gauge-members", Static).update(self._members(reading) if reading else "Нет данных")

    def _show_stability(self, stability: Stability | None) -> None:
        digits, factors = self.query_one("#percent", Digits), self.query_one("#gauge-stability", Static)
        if stability is None:
            digits.update("-")
            digits.styles.color = DIM
            factors.update("Симуляция не запущена" if self._shown is None else "Океан закрыт или пуст")
            return
        digits.update(str(stability.percent))
        digits.styles.color = _color(stability.percent)
        table = _grid(None, None, 1)
        for factor in stability.factors:
            table.add_row(Text(factor.name, DIM), self._bar(factor), Text(factor.reason))
        factors.update(table)

    @staticmethod
    def _bar(factor: Factor) -> Text:
        filled = round(BAR * factor.share)
        return Text.assemble(("━" * filled, _color(100 * factor.share)), ("━" * (BAR - filled), "#37424c"),
                             f" {factor.points:>2}/{factor.weight}")  # fmt: skip

    @staticmethod
    def _ocean(reading: Reading) -> Table:
        table = _grid(None, 1, None, None)
        spent = sum(member.calls for member in reading.members)
        for row in (
            ("Время", Text(_clock(reading.elapsed)), "Реплик", Text(str(reading.speeches))),
            ("Доступ", _state(reading.access), "Запросов", Text(str(spent))),
            ("Сцена", _state(reading.integrity), "Предметов", Text(str(len(reading.things)))),
            ("Снаружи", _state(reading.observed), "Потолок", Text(reading.ceiling)),
        ):
            table.add_row(Text(row[0], DIM), row[1], Text(row[2], DIM), row[3])
        table.add_row(Text("Связь", DIM), Text(f"{reading.level}, {reading.meaning}"))
        if reading.offer:
            table.add_row(Text("Ждёт", DIM), Text(reading.offer, WARN))
        return table

    @staticmethod
    def _members(reading: Reading) -> Table:
        table = _grid(None, 1, None)
        for member in reading.members:
            spent = str(member.calls) if member.limit is None else f"{member.calls}/{member.limit}"
            table.add_row(Text(member.name, "bold" if member.present else DIM), _member(member), Text(spent))
        inside = sum(member.present for member in reading.members)
        table.add_row(Text("В океане", DIM), Text(f"{inside} из {len(reading.members)}"), Text("запросов", DIM))
        return table

    @on(Button.Pressed, "#admit-newcomer")
    @on(Input.Submitted, "#newcomer")
    def _admit(self, event: Button.Pressed | Input.Submitted) -> None:
        event.stop()
        field = self.query_one("#newcomer", Input)
        if name := field.value.strip():
            self.post_message(Order(f"/впустить {name}"))
            field.clear()
