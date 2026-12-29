"""Голос субъекта: личная история, расход запросов и цикл реплик."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import suppress

from kenosis.errors import Level
from kenosis.llm import Model, ModelError
from kenosis.monitor import MemberReading, VoiceState
from kenosis.observe.depth import plain
from kenosis.observe.ladder import Knowledge
from kenosis.observe.ocean import Ocean
from kenosis.observe.orders import LEAVE, parse
from kenosis.observe.pace import Pace, Rounds
from kenosis.observe.thought import Experience
from kenosis.personality import Personality
from kenosis.space import Presence
from kenosis.stage import Stage

HISTORY = 24


class Memory(deque[str]):
    """Последние события голоса. ``news`` сообщает о новом с последнего запроса.

    Это окно, которое читает модель, а не биография субъекта: старое из него вытесняется, а прожитое
    остаётся в ``Subject.biography``.
    """

    def __init__(self) -> None:
        super().__init__(maxlen=HISTORY)
        self.news = asyncio.Event()

    def append(self, line: str) -> None:
        """Запомнить событие и разбудить голос, если он ждал нового."""
        super().append(line)
        self.news.set()


class Voice:
    """Голос участника: слушает сцену, думает своей моделью и сам решает, говорить ли.

    ``listen`` и ``talk`` — две задачи одного голоса. Пока модель думает, он продолжает слышать
    остальных. Очереди между голосами нет. Промолчав, голос ждёт нового события и с прежней
    историей модель не спрашивает.

    Память, личность, расход запросов и ступень знания принадлежат голосу, а не океану, и переходят с
    ним в следующий. Решение уйти окончательно до конца сеанса.
    """

    def __init__(self, who: str, model: Model, stage: Stage, pace: Pace, personality: Personality) -> None:
        self.who = who
        self.experience = Experience(personality)
        self.memory = Memory()
        self.knowledge = Knowledge()
        self.calls = 0
        self._model = model
        self._stage = stage
        self._pace = pace
        self._silences = 0  # подряд
        self._failures = 0  # подряд
        self._state = VoiceState.READY
        self._fault = ""

    async def listen(self, ocean: Ocean, view: Presence) -> None:
        """Запоминать события сцены, пока голос в ней находится."""
        async for event in view:
            self.memory.append(ocean.heard(event, mine=view.mine(event)))

    async def talk(self, ocean: Ocean, rounds: Rounds | None) -> bool:
        """Говорить, пока есть запросы и желание. ``False``: голос отключён из-за сбоя модели."""
        try:
            return await self._converse(ocean, rounds)
        except asyncio.CancelledError:
            if not self.left:  # решение уйти важнее того, что беседу остановили снаружи
                self._state = VoiceState.STOPPED
            raise
        except Exception as error:
            self._state, self._fault = VoiceState.FAILED, type(error).__name__
            ocean.log.note(f"{self.who.upper()} / INTERNAL ERROR / Voice disconnected", Level.ERROR)
            raise
        finally:
            if rounds is not None:
                rounds.leave()

    async def _converse(self, ocean: Ocean, rounds: Rounds | None) -> bool:
        while self.can_ask:
            if self.calls:
                self._state = VoiceState.PAUSED
                if not await self._rest(rounds):
                    self._state = VoiceState.STOPPED
                    ocean.log.note(f"{self.who.upper()} / Everyone is silent / {self.calls}")
                    return True
                if not self.can_ask:  # пока голос ждал, его запрос мог взять общий ответ
                    break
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
                self._state, self._fault = VoiceState.FAILED, error.code
                return False
            self._failures, self._fault = 0, ""
            if not reply or not reply.strip():
                self._silences += 1
                continue
            self._silences = 0
            await self._act(ocean, reply)
            if self.left:
                return True
        self._state = VoiceState.EXHAUSTED
        ocean.log.note(f"{self.who.upper()} / Request limit reached / {self.calls}")
        return True

    @property
    def left(self) -> bool:
        """Ушёл ли голос сам. В этот сеанс он уже не возвращается."""
        return self._state is VoiceState.LEFT

    def reading(self, *, present: bool) -> MemberReading:
        """Состояние голоса для приборной панели."""
        return MemberReading(self.who, self._state, present, self.calls, self._pace.limit,
                             self._silences, self._fault)

    @property
    def can_ask(self) -> bool:
        """Остались ли у голоса запросы."""
        return self._pace.allows(self.calls)

    async def lend(self, history: tuple[str, ...]) -> str | None:
        """Отдать один свой запрос общему голосу. Личную историю он не получает."""
        self.calls += 1
        return await self._model.respond(history)

    async def _ask(self, ocean: Ocean) -> str | None:
        self.calls += 1
        self._state = VoiceState.THINKING
        self.memory.news.clear()
        personality = self.experience.personality.lines()
        return await self._model.respond((ocean.intro(self.who), *personality, *self.memory))

    async def _act(self, ocean: Ocean, reply: str) -> None:
        """Исполнить команду голоса или произнести реплику."""
        word, rest = parse(reply)
        if word in LEAVE:
            self._state = VoiceState.LEFT  # решение принято, отменить его остановкой беседы нельзя
            await ocean.depart(self.who, plain(rest))
            return
        if text := plain(await ocean.act(self.who, reply)):
            ocean.say(self.who, text)

    async def _rest(self, rounds: Rounds | None) -> bool:
        """Выдержать паузу, а после молчания дождаться нового. ``False``: ждать уже нечего."""
        if rounds is not None:
            return await self._pass_rounds(rounds)
        await asyncio.sleep(self._pace.interval)
        if self._silences:
            with suppress(TimeoutError):  # endless: ничего не случилось, пора заговорить самому
                await asyncio.wait_for(self.memory.news.wait(), self._pace.lull(self._silences))
        return True

    async def _pass_rounds(self, rounds: Rounds) -> bool:
        """Пропускать раунды, пока сказать нечего. ``False``: раунд пропустили все."""
        asked = True
        while await rounds.wait(asked=asked):
            await asyncio.sleep(self._pace.interval)
            if not self._silences or self.memory.news.is_set():
                return True
            asked = False
        return False

    async def _wait_out(self, ocean: Ocean, error: ModelError) -> None:
        self._failures += 1
        self._state, self._fault = VoiceState.RETRYING, error.code
        pause = self._pace.retry(self._failures)
        ocean.log.note(f"{self.who.upper()} / {error.code} / Retry in {pause:.0f} s", "WARN")
        await asyncio.sleep(pause)
