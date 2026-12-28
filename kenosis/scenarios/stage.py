"""Вывод сценариев и их реестр."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Literal

from kenosis.clocks import run_virtual
from kenosis.errors import Level
from kenosis.qualia.audit import explain
from kenosis.qualia.journal import ActRecord


class Stage:
    """Куда рассказывать о происходящем. Тесты подставляют список вместо печати."""

    def __init__(self, write: Callable[[str], None] = print) -> None:
        self._write = write

    def scene(self, title: str) -> None:
        self._write(f"\n── {title} ──")

    def note(self, text: str) -> None:
        self._write(f"  {text}")

    def log(self, level: Literal["INFO", "WARN", "ERROR", "CRITICAL"] | Level, text: str) -> None:
        self.note(f"[{level}]   {text}")

    def say(self, who: str, text: str) -> None:
        self._write(f"  {who}: «{text}»")

    def rows(self, rows: Iterable[tuple[object, ...]]) -> None:
        listed = [[str(cell) for cell in row] for row in rows]
        widths = [max(map(len, column)) for column in zip(*listed, strict=True)]
        for row in listed:
            cells = "   ".join(c.ljust(w) for c, w in zip(row, widths, strict=True))
            self._write(f"  {cells.rstrip()}")

    def audit(self, record: ActRecord) -> None:
        self.note(f"Исход {record.outcome}. Что можно установить по журналу:")
        self.rows(("  •", f"[{f.standing}]", f.text) for f in explain(record))


Play = Callable[[Stage], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    title: str
    play: Play

    def run(self, stage: Stage) -> None:
        async def main() -> None:
            await self.play(stage)

        run_virtual(main())


SCENARIOS: dict[str, Scenario] = {}


def scenario(name: str, title: str) -> Callable[[Play], Play]:
    def register(play: Play) -> Play:
        SCENARIOS[name] = Scenario(name, title, play)
        return play

    return register
