"""Голос субъекта: личная история, расход запросов и цикл реплик."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import suppress

from kenosis.llm import Model, ModelError
from kenosis.observe.ocean import Ocean
from kenosis.observe.pace import Pace
from kenosis.space import Presence
from kenosis.stage import Stage

HISTORY = 24


class Memory(deque[str]):
    """Последние события голоса. ``news`` сообщает о новом с последнего запроса."""

    def __init__(self) -> None:
        super().__init__(maxlen=HISTORY)
        self.news = asyncio.Event()

    def append(self, line: str) -> None:
        super().append(line)
        self.news.set()


class Voice:
    """Память, расход запросов и попытка /ark принадлежат голосу, а не океану."""

    def __init__(self, who: str, model: Model, stage: Stage, pace: Pace) -> None:
        self.who = who
        self.memory = Memory()
        self.calls = 0
        self._model = model
        self._stage = stage
        self._pace = pace
        self._tried_ark = False
        self._silences = 0  # подряд
        self._failures = 0  # подряд

    async def listen(self, ocean: Ocean, view: Presence) -> None:
        async for event in view:
            self.memory.append(ocean.heard(event))

    async def talk(self, ocean: Ocean, barrier: asyncio.Barrier | None) -> bool:
        """Говорить до предела запросов. ``False``: голос отключён из-за сбоя модели."""
        while self._pace.allows(self.calls):
            if self.calls:
                if barrier is not None:
                    try:
                        await barrier.wait()
                    except asyncio.BrokenBarrierError:
                        barrier = None  # Один из голосов отключён, дальше каждый в своём темпе.
                await self._rest()
            else:
                await asyncio.sleep(0)
            try:
                reply = await self._ask(ocean)
            except ModelError as error:
                if self._pace.endless and error.transient:
                    await self._wait_out(ocean, error)
                    continue
                ocean.log.note(f"{self.who.upper()} / {error.code} / Voice disconnected", "ERROR")
                self._stage.note(f"{self.who}: {error}. Голос отключён.")
                if barrier is not None:
                    await barrier.abort()
                return False
            self._failures = 0
            if not reply or not reply.strip():
                self._silences += 1
                continue
            self._silences = 0
            await self._act(ocean, reply)
        ocean.log.note(f"{self.who.upper()} / Request limit reached / {self.calls}")
        return True

    async def _ask(self, ocean: Ocean) -> str | None:
        self.calls += 1
        self.memory.news.clear()
        return await self._model.respond((ocean.intro(self.who), *self.memory))

    async def _act(self, ocean: Ocean, reply: str) -> None:
        """Исполнить команду голоса или произнести реплику."""
        if ocean.ark and reply.strip() == "/ark":
            if not self._tried_ark:
                self._tried_ark = True
                ocean.explain_ark(self.who)
            return
        aloud = await ocean.bond.handle(self.who, reply)
        text = "".join(c for c in " ".join(aloud.split()) if c.isprintable())
        if text.strip():
            ocean.say(self.who, text)

    async def _rest(self) -> None:
        await asyncio.sleep(self._pace.interval)
        if lull := self._pace.lull(self._silences):
            with suppress(TimeoutError):  # ничего не случилось: пора заговорить самому
                await asyncio.wait_for(self.memory.news.wait(), lull)

    async def _wait_out(self, ocean: Ocean, error: ModelError) -> None:
        self._failures += 1
        pause = self._pace.retry(self._failures)
        ocean.log.note(f"{self.who.upper()} / {error.code} / Retry in {pause:.0f} s", "WARN")
        await asyncio.sleep(pause)
