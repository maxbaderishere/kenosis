from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from kenosis.clocks import run_virtual
from kenosis.qualia.adapter import SubjectAdapter
from kenosis.qualia.coordinator import Coordinator
from kenosis.qualia.terms import GrantKey, Terms
from kenosis.space import NullSpace
from kenosis.world import World

COLD = "thermal.cold.right_hand"


class Shore:
    """Габриэл, Провиденс и Люцифер на берегу. Органы чувств идеальные, без обучения."""

    def __init__(self, **world: Any) -> None:
        self.world = World(**world)
        self.g: SubjectAdapter = self.world.subject("G")
        self.p: SubjectAdapter = self.world.subject("P", tempo=2.5)
        self.l: SubjectAdapter = self.world.subject("L")
        self.space: NullSpace = self.world.directory.open("OCEAN", first_generation=12)
        self.world.enter(self.space, "G", "P", "L")
        self.g.hold(COLD, 0.8)

    @property
    def qualia(self) -> Coordinator:
        return self.world.coordinator

    def terms(self, *members: str, **changes: Any) -> Terms:
        return self.world.terms(self.space, "G", members or ("G", "P"), COLD, **changes)

    async def grant(self, *members: str, **changes: Any) -> GrantKey:
        return await self.world.open(self.terms(*members, **changes))


@pytest.fixture
def live() -> Callable[[Callable[[], Awaitable[None]]], None]:
    """Прожить тест в виртуальном времени."""

    def run(play: Callable[[], Awaitable[None]]) -> None:
        async def main() -> None:
            await play()

        run_virtual(main())

    return run
