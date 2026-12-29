"""Жизнь в двух мирах: день в городе, ночь в Нулевом пространстве и память, которая их связывает.

Днём фракции видят одно утро и решают одновременно, мир применяет заявки разом. Ночью все встречаются в
океане: там говорят и обещают, но не действуют. Утром обещания проверяет город, а личность уже другая.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, replace

from kenosis.characters import CHARACTERS
from kenosis.city.factions import CITY
from kenosis.city.minds import METATRON, Line, Mind, NightView, Said, scripted
from kenosis.city.model import Consequence, History, Promise, Report, Turn
from kenosis.city.world import consequences, lived, opening, view
from kenosis.personality import Meeting, Personality, Recollection
from kenosis.roles import Character
from kenosis.space import NullSpace, SpaceRef
from kenosis.stage import Stage
from kenosis.world import World

CIRCLES = 2  # в первом круге говорят, во втором могут ответить обещанием
ECHO = 3  # через столько дней персонаж снова видит след поступка: к этому времени дошли отложенные последствия
SHOWN = 3  # столько самых заметных различий он видит
_NAMES = {"welfare": "благополучие", "content": "довольство", "autonomy": "автономность", "grievance": "обида",
          "progress": "готовность", "survey": "разведка", "accord": "согласие фракций"}


@dataclass(frozen=True, slots=True)
class Night:
    """Что было ночью: кто что сказал и какие обещания перейдут в город."""

    ref: SpaceRef
    lines: tuple[Line, ...]
    promises: tuple[Promise, ...]


class TwoWorlds:
    """Один прогон. Субъекты, их Ковчеги и личности живут всё время, океан каждую ночь новый.

    Создавать внутри работающего цикла событий, как и ``World``.
    """

    def __init__(self, seed: int, minds: Mapping[str, Mind], stage: Stage) -> None:
        self.stage = stage
        self.world = World()
        self.minds = dict(minds)
        self.characters: dict[str, Character] = {
            who: CHARACTERS[who](self.world.subject(who, policy=lambda _: False).subject) for who in self.minds}
        self.history = History(opening(seed, tuple(who for who in self.minds if who in CITY)))
        self.nights: list[Night] = []
        self.meetings: dict[str, list[Meeting]] = {who: [] for who in self.minds}
        self.ocean: SpaceRef | None = None

    def personality(self, who: str) -> Personality:
        """Личность персонажа на этот миг."""
        return self.characters[who].personality

    async def run(self, days: int) -> None:
        """Прожить ``days`` дней. В последнюю ночь не обещают: проверить обещание будет некому."""
        if days < 1:
            raise ValueError("Нужен хотя бы один день")
        for left in range(days, 0, -1):
            await self._day()
            await self._night(may_promise=left > 1)
        self._summary()

    # --- день ---

    async def _day(self) -> None:
        factions = self.history.now.factions
        promises = self.nights[-1].promises if self.nights else ()
        weights = {who: dict(self.personality(who).priorities) for who in factions}
        orders = await asyncio.gather(*(
            self.minds[who].day(self.personality(who), view(self.history, who, weights[who], promises),
                                self._news(who))
            for who in factions))
        turn = Turn({who: order for who, order in zip(factions, orders, strict=True) if order}, weights, promises)
        self.history = lived(self.history, turn)
        self._show(self.history.reports[-1])

    def _news(self, who: str) -> tuple[str, ...]:
        return tuple(record.text for record in self._traces(who))

    def _traces(self, who: str) -> tuple[Recollection, ...]:
        """Следы своих поступков: вчерашнего и давнего, чьи отложенные последствия уже наступили."""
        done = len(self.history.reports)
        found = []
        for day in (done - ECHO, done):
            if day >= 1 and (changed := consequences(self.history, who, day)):
                found.append(Recollection(f"day-{done}/след/{who}/{day}", _trace(day, changed[:SHOWN])))
        return tuple(found)

    # --- ночь ---

    async def _night(self, *, may_promise: bool) -> None:
        day = self.history.reports[-1].day
        self.stage.scene(f"Ночь {day}")
        space = self.world.directory.open("OCEAN")
        self.ocean = space.ref
        try:
            self.world.enter(space, *self.minds)
            lines, promises = await self._talk(space, day, may_promise)
        finally:
            for who in self.minds:
                await self.world.coordinator.leave(space.ref, who)
            self.world.directory.close(space.ref)
        self.nights.append(Night(space.ref, tuple(lines), tuple(promises)))
        await self._remember(space, day)

    async def _talk(self, space: NullSpace, day: int, may_promise: bool) -> tuple[list[Line], list[Promise]]:
        lines: list[Line] = []
        promises: list[Promise] = []
        for circle in range(1, CIRCLES + 1):
            given = {promise.by for promise in promises}
            views = {who: self._night_view(who, day, circle, tuple(lines), tuple(promises),
                                           may_promise and who not in given)
                     for who in self.minds}
            said = await asyncio.gather(*(mind.night(self.personality(who), views[who])
                                          for who, mind in self.minds.items()))
            # Дальше ожиданий нет: реплики одного круга появляются разом.
            for who, words in zip(self.minds, said, strict=True):
                self._check(who, words, views[who])
                if words.promise is not None:
                    promises.append(words.promise)
                if words.text is not None:
                    line = Line(who, words.text, words.reach)
                    lines.append(line)
                    space.say(who, f"→ {words.reach.to}: {words.text}" if words.reach else words.text)
                    self.stage.speech(who if words.reach is None else f"{who} → {words.reach.to}", words.text)
                if words.promise is not None:
                    space.inject(f"{words.promise}.")
                    self.stage.note(f"{words.promise}.")
        return lines, promises

    def _night_view(self, who: str, day: int, circle: int, heard: tuple[Line, ...],
                    promised: tuple[Promise, ...], may_promise: bool) -> NightView:
        weights = dict(self.personality(who).priorities)
        shared = NightView(who, day, circle, tuple(self.minds), weights, heard, promised, may_promise=False)
        if who == METATRON:
            homes = [t for t in self.history.now.territories if t.settled]
            return replace(shared, pain=min(homes, key=lambda t: t.welfare).name if homes else None)
        return replace(shared, may_promise=may_promise, city=view(self.history, who, weights), news=self._news(who))

    @staticmethod
    def _check(who: str, said: Said, seen: NightView) -> None:
        """Обещать можно только за себя, обращаться может только Метатрон."""
        if said.promise is not None and (said.promise.by != who or not seen.may_promise):
            raise ValueError(f"{who} не может дать это обещание")
        if said.reach is not None and (who != METATRON or said.reach.to not in seen.present or said.text is None):
            raise ValueError(f"{who} не может так обратиться")

    # --- память ---

    async def _remember(self, space: NullSpace, day: int) -> None:
        """Каждый выбирает, что оставить. Все выбирают одновременно, итог видит только ведущий."""
        report = self.history.reports[-1]
        for who in self.minds:
            city = [Recollection(f"day-{day}/{index}", text) for index, text in enumerate(_facts(report))]
            talk = [Recollection(f"night-{day}/{event.index}", f"{event.actor or 'Среда'}: {event.description}")
                    for event in space.witnessed_by(who)
                    if event.event_id.startswith(("SAY-", "EXTERNAL-"))]
            own = self._traces(who) if who in CITY else ()
            self.meetings[who].append(Meeting(f"night-{day}", (*(city if who in CITY else ()), *own, *talk)))
        changes = await asyncio.gather(*(
            mind.settle(self.personality(who), self.meetings[who][-1]) for who, mind in self.minds.items()))
        for who, change in zip(self.minds, changes, strict=True):
            for line in change.lines() if change else ("выбор не принят, личность прежняя",):
                self.world.supervisor.remark(space.ref, f"{who} / {line}")
            if change and change.shift:
                name = change.shift.priority
                self.stage.note(f"{who}: приоритет {name} {change.before[name]} → {change.after[name]}")

    # --- что видит ведущий ---

    def _show(self, report: Report) -> None:
        self.stage.scene(f"День {report.day}")
        for who in self.history.now.factions:
            order = report.turn.orders.get(who)
            what = "пропускает день" if order is None else order.territory
            helps = f", помогает {order.helps}" if order and order.helps else ""
            self.stage.note(f"{who}: {what}{helps}")
        for line in (*_facts(report), *(f"Накрутка KPI. {line}" for line in report.padding)):
            self.stage.note(line)

    def _summary(self) -> None:
        self.stage.scene("Итог")
        first, last = self.history.reports[0], self.history.reports[-1]
        self.stage.rows(("KPI", who, f"{first.kpi[who]:g} → {value:g}") for who, value in last.kpi.items())
        self.stage.rows(("Приоритеты", who, str(self.personality(who).priorities)) for who in self.minds)
        kept = sum(len(r.kept) for r in self.history.reports)
        broken = sum(len(r.broken) for r in self.history.reports)
        self.stage.note(f"Обещаний сдержано {kept}, нарушено {broken}. "
                        f"Согласие фракций {self.history.now.accord:.0f} из 100.")


def _facts(report: Report) -> list[str]:
    """Общеизвестные события дня. У всех фракций это одни и те же записи."""
    return [
        "Итоги дня: " + ", ".join(f"{who} {value:g}" for who, value in report.kpi.items()) + ".",
        *(f"Обещание сдержано. {promise}." for promise in report.kept),
        *(f"Обещание нарушено. {promise}." for promise in report.broken),
        *(f"{name}: основана новая колония." for name in report.founded),
        *(f"{name}: территория отделилась." for name in report.lost),
    ]


def _trace(day: int, changed: tuple[Consequence, ...]) -> str:
    """След поступка словами. Величины сравнивают нынешний город с городом без этого поступка."""
    parts = []
    for c in changed:
        if c.field == "settled":
            parts.append(f"{c.territory} {'не была бы освоена' if c.amount > 0 else 'осталась бы освоенной'}")
        else:
            place = f"{c.territory}, " if c.territory else ""
            parts.append(f"{place}{_NAMES[c.field]} {'ниже' if c.amount > 0 else 'выше'} на {abs(c.amount):.0f}")
    return f"Без твоего решения в день {day} сейчас было бы так: {'; '.join(parts)}."


async def live(stage: Stage, *, seed: int, days: int, minds: Mapping[str, Mind] | None = None) -> TwoWorlds:
    """Собрать мир и прожить его. Без ``minds`` все четверо действуют по простым правилам."""
    worlds = TwoWorlds(seed, minds or scripted(), stage)
    await worlds.run(days)
    return worlds
