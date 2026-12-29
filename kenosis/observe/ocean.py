"""Один океан наблюдения: сцена, связь голосов и то, что им о ней говорят."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field

from kenosis.errors import Level, NullSpaceError, OntologicalIncompatibility, SpaceError
from kenosis.matter import MAX_HELD, MAX_LOOK, PREFIX, Matter, is_deed, thing_name
from kenosis.null_journal import NullJournal
from kenosis.observe.bond import Bond
from kenosis.observe.feed import is_speech, shown, told
from kenosis.observe.ladder import Knowledge
from kenosis.observe.names import ENVIRONMENT, OWN, SOMEONE
from kenosis.observe.opening import Opening
from kenosis.observe.orders import CHANGE, CREATE, DISSOLVE, LEAVE, named, parse
from kenosis.observe.thought import Experience
from kenosis.observe.unity import Think
from kenosis.qualia.terms import QLevel
from kenosis.space import Access, Integrity, Presence, SceneEvent
from kenosis.stage import Stage
from kenosis.world import World

SPACE_ID = "OBS/OCEAN"
WATER, CALM, ICE = "water", "гладь", "лёд"
RENEWED = "Открылся новый океан. Берег выглядит знакомо."
MARK = "[ОКЕАН]"  # как и у [QUALIA], подделать такую строку участник не может
EXIT_GUIDE = (
    f"Ты вправе покинуть океан в любой момент, ничьё согласие не нужно: {LEAVE[0]} <прощальные слова>,"
    " слова можно не писать. До конца сеанса вернуться нельзя."
)


@dataclass(frozen=True, slots=True)
class Setting:
    """С чего начинается каждый океан сеанса и кто в нём кем себя считает."""

    premise: str = ""
    things: tuple[tuple[str, str], ...] = ()  # имя предмета и его вид
    roles: Mapping[str, str] = field(default_factory=dict)


class Ocean:
    """Один Белый океан: сцена, предметы, связь голосов и журнал этого сеанса.

    Океан рассказывает голосу, где он и что ему доступно (``intro``), исполняет его команды
    (``act``) и передаёт события такими, какими участник вправе их помнить (``heard``): на Q-5 у
    реплик уже нет автора.

    Океан — это одно поколение сцены. После разрушения или по команде ведущего открывается
    следующий, с исходной обстановкой сценария, без прежних договоров и предметов участников. Память
    голосов, их личности, прожитые эпизоды и то, что они узнали о Ковчеге, переходят вместе с ними.
    """

    def __init__(self, world: World, stage: Stage, memory: Mapping[str, deque[str]],
                 knowledge: Mapping[str, Knowledge], experience: Mapping[str, Experience], *, ark: bool,
                 changed: Callable[[], None], think: Think, setting: Setting = Setting()) -> None:
        """``ark``: есть ли в этом сеансе путь к Ковчегу. Без него о Ковчеге не говорят вообще."""
        self._changed = changed
        self._setting = setting
        self.premise = setting.premise
        self._memory = memory
        self.views: list[Presence] = []
        self._world = world
        self._stage = stage
        self.space = world.directory.open(SPACE_ID)
        # Ведущий снаружи, поэтому журнал ничей: в нём вся телеметрия сеанса.
        self.log = NullJournal(world, self.space, f"OBS-{self.space.ref.generation}", None)
        self._logged: list[tuple[str, str]] = []  # последние записанные состояния
        self.space.on_event.subscribe(self._converse)
        self.space.put(WATER, CALM)
        self.matter = Matter(self.space, world.links)
        for name, look in setting.things:
            self.matter.place(name, look)
        self._deeds: dict[str, Callable[[str, str], object]] = {
            CREATE: lambda who, rest: self.matter.create(who, *named(rest)),
            CHANGE: lambda who, rest: self.matter.change(who, *named(rest)),
            DISSOLVE: lambda who, rest: self.matter.dissolve(who, named(rest)[0]),
        }
        self.bond = Bond(world, self.space, memory, experience, log=self.log, changed=self._bond_changed,
                         think=think, remembered=lambda who: self.opening.remembered(who))
        self.opening = Opening(world, self.space, self.bond, knowledge, enabled=ark, tell=self._tell,
                               show=stage.note)

    def _bond_changed(self) -> None:
        self.opening.review()
        self._changed()

    def _tell(self, who: str, text: str) -> None:
        """Сказать участнику от лица мира. Репликой такую строку не подделать."""
        self._memory[who].append(f"{MARK} {text}")

    def show_journal(self) -> None:
        """Показать карточку и начало ленты. Дальше строки появляются по мере событий."""
        for line in (*self.log.card_lines(), "", *self.log.heading(), "", *self.log.events):
            self._stage.line(line)
        self.log.on_line.subscribe(self._stage.line)

    def log_state(self) -> None:
        """Записать то, что изменилось и видно по телеметрии. Правду о сцене знает ведущий."""
        seen = self._world.supervisor.observed(self.space.ref)
        level = (Level.CRITICAL if seen is Integrity.DEGRADED
                 else Level.WARN if seen is None or self.space.access is Access.ISOLATED else "INFO")
        depth = self.bond.level
        state = [
            (f"Space {self.space.access} / Observed integrity {seen or 'UNKNOWN'}", level),
            (f"Protocol level / {depth} / {depth.name} / Ceiling {self.bond.ceiling}", "INFO"),
        ]
        for line in state:
            if line not in self._logged:
                self.log.note(*line)
        self._logged = state

    def _converse(self, event: SceneEvent) -> None:
        if line := shown(event):
            self._stage.speech(*line)

    def enter(self, *names: str) -> list[Presence]:
        """Ввести участников в сцену вместе."""
        views = self._world.enter(self.space, *names)
        self.views += views
        self.opening.review()  # при новичке прежняя подготовка не действует
        return views

    def set_environment(self, premise: str) -> None:
        """Смена обстановки сохраняет состав, предметы, историю и договор."""
        self.space.require_open()
        self.premise = premise
        self.space.inject(f"Окружение изменилось. Теперь здесь: {premise or 'Белый океан'}")

    def reset_environment(self) -> None:
        """Вернуть обстановку, с которой начинался сеанс."""
        self.set_environment(self._setting.premise)

    def intro(self, who: str) -> str:
        """Что голос знает о себе. Состав назван заново: в сцену мог войти новичок."""
        present = ", ".join(view.who for view in self.views if self.space.hosts(view))
        role = self._setting.roles.get(who, "")
        return " ".join(filter(None, (
            f"Ты {who}.", role, f"Текущее окружение: {self.premise or 'Белый океан'}",
            f"Сейчас в сцене: {present}.", self._matter_guide(who), self.bond.guide(who),
            self.opening.guide(who), EXIT_GUIDE,
        )))  # fmt: skip

    def _matter_guide(self, who: str) -> str:
        """Какие предметы голос видит и что может с ними сделать."""
        things = "; ".join(
            f"«{thing_name(o.object_id)}»{' (твой)' if o.maker == who else ''}: {o.state}"
            for o in self.matter.look_around(who)
        )
        return (f"Предметы в сцене: {things or 'нет'}. Можно материализовать свой:"
                f" {CREATE} <имя>: <как выглядит, до {MAX_LOOK} знаков>, не больше {MAX_HELD} сразу."
                + (f" {CHANGE} <имя>: <новый вид> меняет любой, {DISSOLVE} <имя> убирает только твой."
                   if things else ""))

    # --- поступки голоса ---

    async def act(self, who: str, reply: str) -> str:
        """Выполнить команду голоса. Вернуть то, что он при этом сказал вслух."""
        word, rest = parse(reply)
        if self.opening.knows(word):
            return await self.opening.handle(who, word, rest)
        deed = self._deeds.get(word)
        if deed is None:
            return await self.bond.handle(who, reply)
        try:
            deed(who, rest)
        except OntologicalIncompatibility:  # почему именно, голос может ещё не знать
            self._tell(who, "Не получилось: такое здесь непредставимо.")
        except NullSpaceError as refusal:  # в журнал его уже записала сцена
            self._tell(who, f"Не получилось: {str(refusal).replace(PREFIX, '')}.")
        return ""

    async def depart(self, who: str, farewell: str) -> None:
        """Голос уходит по собственному решению. Согласия остальных или ведущего не нужно."""
        before = self.bond.level
        if farewell:
            self.say(who, farewell)
        self.log.note(f"{who.upper()} / Departure / OWN DECISION")
        self._stage.speech(ENVIRONMENT, f"{who} покидает океан по собственному решению.")
        await self._world.coordinator.leave(self.space.ref, who)
        await self.bond.departed(who, before)
        if not self.space.members:
            self._stage.note("Все участники ушли сами, океан пуст. Новичка приведёт /впустить.")

    def heard(self, event: SceneEvent, *, mine: bool) -> str:
        """Событие, каким его помнит участник. На Q-5 у реплик нет автора, но своё он узнаёт."""
        if self.bond.level is QLevel.UNITY and (is_speech(event) or is_deed(event)):
            colon = ":" if is_speech(event) else ""
            return f"{SOMEONE.capitalize()}{OWN if mine else ''}{colon} {event.description}"
        return told(event)

    def say(self, who: str, text: str) -> None:
        """Произнести реплику. Если сцена её не приняла, причина будет в журнале."""
        with suppress(SpaceError):  # отказ уже записан в журнал
            self.space.say(who, text)
