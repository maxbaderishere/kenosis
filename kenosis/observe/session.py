"""Сеанс наблюдения: мир, состав голосов и смена океанов. Оператор остаётся снаружи."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from functools import partial

from kenosis.learning.sensorium import understanding
from kenosis.llm import Model, ModelError
from kenosis.matter import thing_id, thing_name
from kenosis.monitor import Reading, ThingReading
from kenosis.observe.bond import Bond
from kenosis.observe.depth import MEANING, bench
from kenosis.observe.feed import is_speech
from kenosis.observe.ladder import Knowledge
from kenosis.observe.names import NAMES, distinct, new_name
from kenosis.observe.ocean import RENEWED, Ocean, Setting
from kenosis.observe.pace import Pace, Rounds
from kenosis.observe.thought import Experience
from kenosis.observe.voice import Memory, Voice
from kenosis.personality import Core, Personality
from kenosis.qualia.adapter import Sensorium
from kenosis.qualia.terms import QLevel, Terms
from kenosis.space import Access, Integrity, NullSpace, Presence
from kenosis.stage import Stage
from kenosis.world import World

_ACCESS = {Access.OPEN: "открыт", Access.ISOLATED: "изолирован до проверки", Access.CLOSED: "закрыт"}

OVER = "Ковчег вскрыт, поэтому эта симуляция заканчивается и продолжения у неё не будет"

# Подготовить голос и органы чувств новичка: имя и, если назван, слот модели.
Recruit = Callable[[str, str], Awaitable[tuple[Model, Sensorium]]]


class Observation:
    """Сеанс наблюдения: один мир, постоянный состав голосов и сменяющиеся океаны.

    Голоса живут дольше океана. ``renew`` закрывает нынешний и вводит в следующий всех, кто не ушёл
    сам. ``admit`` впускает новичка, пока остальные говорят. ``part`` выводит всех, даже если сцена
    уже закрыта. Вскрытый Ковчег завершает не океан, а весь сеанс (``over``).

    Оператор остаётся снаружи: он видит ленту и подаёт команды через ``Director``, но участником
    сцены не становится.
    """

    def __init__(self, stage: Stage, models: Sequence[Model], *, names: Sequence[str] = NAMES,
                 sensoria: Mapping[str, Sensorium] | None = None, recruit: Recruit | None = None,
                 personalities: Mapping[str, Personality] | None = None, ark: bool = False, pace: Pace = Pace(),
                 ceiling: QLevel = QLevel.SENSORY, setting: Setting = Setting()) -> None:
        cast = distinct(names)
        if not cast:
            raise ValueError("Нужен хотя бы один участник")
        self.stage = stage
        self.voices: dict[str, Voice] = {}
        self.oceans: list[Ocean] = []
        self._sensoria = dict(sensoria or {})
        self._personalities = dict(personalities or {})
        self._recruit = recruit
        self._ark = ark
        self._pace = pace
        self._setting = setting
        self._memory: dict[str, Memory] = {}
        self._knowledge: dict[str, Knowledge] = {}
        self._experience: dict[str, Experience] = {}
        self._gone = asyncio.Event()  # мир, где вскрыли Ковчег, закончился
        self._talks: list[asyncio.Task[bool]] = []
        self._listeners: list[asyncio.Task[None]] = []
        self._talking = False
        self.world = World(runtime=bench(ceiling))
        self.world.directory.closed.subscribe(self._space_closed)
        for name, model in zip(cast, models, strict=True):
            self._embody(name, model)
        self._open_ocean()

    # --- состояние ---

    @property
    def names(self) -> list[str]:
        """Все участники сеанса, включая ушедших."""
        return list(self.voices)

    @property
    def staying(self) -> list[str]:
        """Все, кроме ушедших по собственному решению."""
        return [name for name, voice in self.voices.items() if not voice.left]

    @property
    def ocean(self) -> Ocean:
        """Нынешний океан."""
        return self.oceans[-1]

    @property
    def space(self) -> NullSpace:
        """Сцена нынешнего океана."""
        return self.ocean.space

    @property
    def bond(self) -> Bond:
        """Связь голосов в нынешнем океане."""
        return self.ocean.bond

    @property
    def over(self) -> bool:
        """Вскрыт ли в этом сеансе Ковчег. До гибели мира ещё могут оставаться секунды."""
        return self.ocean.opening.begun

    @property
    def can_admit(self) -> bool:
        """Можно ли в этом сеансе впускать новичков."""
        return self._recruit is not None

    def reading(self) -> Reading:
        """Снимок для приборной панели ведущего."""
        space, bond = self.space, self.bond
        return Reading(
            str(space.ref), space.access, space.integrity,
            self.world.supervisor.observed(space.ref) or "UNKNOWN",
            str(bond.level), MEANING[bond.level], str(bond.ceiling), bond.offer,
            tuple(voice.reading(present=name in space.members) for name, voice in self.voices.items()),
            tuple(ThingReading(thing_name(o.object_id), o.version, o.state, o.maker)
                  for o in self.ocean.matter.things),
            premise=self.ocean.premise, initial_premise=self._setting.premise,
            elapsed=self.world.time.now // 1000,
            speeches=sum(is_speech(event) or event.common for event in space.events),
        )  # fmt: skip

    def show_state(self) -> None:
        """Строка состояния для ведущего: и правда о сцене, и то, что видно снаружи.

        В журнал сеанса попадает только второе.
        """
        self.ocean.log_state()
        seen = self.world.supervisor.observed(self.space.ref) or "UNKNOWN"
        self.stage.status(
            f"◈ {self.space.ref} / ACCESS {self.space.access} / INTEGRITY {self.space.integrity}"
            f" / OBSERVED {seen} / LEVEL {self.bond.level} / CEILING {self.bond.ceiling}"
        )

    def show_report(self) -> None:
        """Сводка узла: что осталось, когда участники вышли."""
        self.stage.line("")
        for line in self.ocean.log.panel_lines():
            self.stage.line(line)

    # --- ход сеанса ---

    async def run_rounds(self) -> bool:
        """Прожить беседу без ведущего. ``False``: у какого-то голоса отказала модель."""
        if self._pace.limit is None:
            raise ValueError("Для автономного запуска нужен предел запросов")
        await self.begin(Rounds(len(self.voices)))
        try:
            done, _ = await asyncio.wait(self._talks, return_when=asyncio.FIRST_EXCEPTION)
            # Голоса, остановленные ведущим, сбоем модели не считаются.
            success = all([talk.result() for talk in done if not talk.cancelled()])
            if self.over:  # запросы могли кончиться раньше, чем мир
                await self._gone.wait()
            return success
        finally:
            await self.finish()

    async def begin(self, rounds: Rounds | None = None) -> None:
        """Показать журнал и состояние, проверить LCP и дать голосам слово."""
        self.stage.monitor(self.reading)
        self.ocean.show_journal()
        self.show_state()
        await self._show_understanding()
        self.start_voices(rounds)

    def start_voices(self, rounds: Rounds | None = None) -> None:
        """Запустить всех, кто находится в нынешнем океане."""
        self._talking = True
        for view in self.ocean.views:
            self._start_voice(view, rounds)

    async def part(self) -> None:
        """Остановить всех и вывести из океана, даже если он уже закрыт."""
        self._silence()
        await asyncio.gather(*self._talks, return_exceptions=True)
        for name in self.voices:
            await self.world.coordinator.leave(self.space.ref, name)
        # Выход закрыл потоки, поэтому слушатели дочитают прожитое и закончат сами.
        await asyncio.gather(*self._listeners)
        self._listeners.clear()
        self._talks.clear()

    async def finish(self) -> None:
        """Завершить сеанс и показать, что остаётся в узле."""
        if self.over:  # уход ведущего раскрытия не отменяет
            self.world.supervisor.aletheia(self.space.ref)
        await self.part()
        self.show_report()

    async def renew(self) -> None:
        """Открыть следующий океан и впустить всех, кто не ушёл сам.

        ``ValueError``: Ковчег вскрыт, следующего океана не будет.
        """
        if self.over:
            raise ValueError(OVER)
        self.world.directory.close(self.space.ref)
        await self.part()
        self._open_ocean()
        self.space.inject(RENEWED)
        self.ocean.show_journal()
        if not self.staying:
            self.stage.note("Все участники ушли сами, поэтому океан пуст. Новичка приведёт /впустить.")
        self.show_state()
        self.start_voices()

    async def force_attempt(self) -> None:
        """Завеса выдержала воздействие. Завершается эта беседа, сцена цела."""
        self._silence()
        session = self.bond.session if self.world.coordinator.journal.session(self.bond.session) else None
        await self.world.supervisor.force_attempt(self.space.ref, session)

    async def admit(self, raw: str, slot: str = "") -> None:
        """Впустить новичка в идущую беседу. Остальные говорят, пока он учится.

        ``ValueError`` объясняет, почему войти нельзя. Следов отказ не оставляет.
        """
        if self._recruit is None:
            raise ValueError("В этой беседе состав не меняется")
        name = new_name(raw, self.voices)
        self._check_name(name)
        self._require_conversation()
        self.stage.note(f"{name} осваивает LCP. В первый раз это занимает несколько секунд.")
        model, sensorium = await self._recruit(name, slot)
        self._require_conversation()  # пока новичок учился, сцена могла измениться
        self._check_name(name)
        self._sensoria[name] = sensorium
        self._embody(name, model)
        (view,) = self.ocean.enter(name)
        self._start_voice(view, None)
        await self._show_understanding()

    # --- внутреннее ---

    def _check_name(self, name: str) -> None:
        # Даже убранные предметы сценария вернутся при /новый.
        reserved = {thing_id(title) for title, _ in self._setting.things}
        reserved.update(o.object_id for o in self.ocean.matter.things)
        if thing_id(name) in reserved:
            raise ValueError(f"Имя «{name}» уже занято предметом")

    def _embody(self, name: str, model: Model) -> None:
        """Подключить субъекта. За договор отвечает то, на что согласился сам голос."""
        self.world.subject(name, sensorium=self._sensoria.get(name), policy=partial(self._agreed, name))
        personality = self._personalities.get(name) or Personality(Core(name, self._setting.roles.get(name, "")))
        self.voices[name] = voice = Voice(name, model, self.stage, self._pace, personality)
        self._memory[name] = voice.memory
        self._knowledge[name] = voice.knowledge
        self._experience[name] = voice.experience

    def _agreed(self, name: str, terms: Terms) -> bool:
        return self.bond.promised(name, terms)

    async def _think_as_one(self, carriers: Sequence[str], history: tuple[str, ...]) -> str | None:
        """Своей модели у общего голоса нет. Платит первый из участников, у кого остались запросы."""
        for who in carriers:
            if self.voices[who].can_ask:
                return await self.voices[who].lend(history)
        raise ModelError("у участников не осталось запросов", code="REQUEST LIMIT")

    def _open_ocean(self) -> None:
        ocean = Ocean(self.world, self.stage, self._memory, self._knowledge, self._experience,
                      ark=self._ark, changed=self.show_state, think=self._think_as_one, setting=self._setting)
        self.oceans.append(ocean)
        ocean.enter(*self.staying)
        if self._setting.premise:
            ocean.space.inject(self._setting.premise)

    def _start_voice(self, view: Presence, rounds: Rounds | None) -> None:
        voice = self.voices[view.who]
        self._listeners.append(asyncio.create_task(voice.listen(self.ocean, view)))
        self._talks.append(asyncio.create_task(voice.talk(self.ocean, rounds)))

    def _silence(self) -> None:
        """Остановить голоса снаружи. Ответ модели, который ещё в пути, никуда не попадёт."""
        self._talking = False
        for talk in self._talks:
            talk.cancel()

    def _space_closed(self, space: NullSpace) -> None:
        if space is self.space:
            self._silence()
            if space.integrity is Integrity.COLLAPSED:
                self.ocean.log.note("Scene link lost / Cause UNKNOWN", "ERROR")
            self.show_state()
            if self.over:
                self._gone.set()
                self.stage.note(f"{OVER}. Журналы остаются.")

    def _require_conversation(self) -> None:
        if self.space.access is not Access.OPEN:
            raise ValueError(f"В {self.space.ref} сейчас не войти, доступ {_ACCESS[self.space.access]}")
        if not self._talking:
            raise ValueError("Беседа завершена, новую начнёт /новый")

    async def _show_understanding(self) -> None:
        """Проверить обученный LCP на нынешнем составе: каждый передаёт каждому."""
        listening = {name: s for name, s in self._sensoria.items() if name in self.staying}
        if len(listening) < 2:
            return
        pairs = await asyncio.to_thread(understanding, listening)
        (speaker, listener), worst = min(pairs.items(), key=lambda pair: pair[1])
        self.ocean.log.note(f"LCP verified / Directions {len(pairs)}"
                            f" / Weakest {speaker.upper()} > {listener.upper()} {worst:.0%}")
