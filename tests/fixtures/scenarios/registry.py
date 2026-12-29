"""Реестр сценариев. Новый попадает в него через ``@scenario``."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from kenosis.clocks import run_virtual
from kenosis.stage import Stage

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
