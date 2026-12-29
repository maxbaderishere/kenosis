"""Один океан наблюдения: сцена, связь голосов и то, что им о ней говорят."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from contextlib import suppress

from kenosis.errors import Level, SpaceError
from kenosis.null_journal import NullJournal
from kenosis.observe.bond import SOMEONE, Bond
from kenosis.observe.names import ENVIRONMENT
from kenosis.parokhet import apophasis
from kenosis.qualia.terms import QLevel
from kenosis.space import Access, Integrity, Presence, SceneEvent
from kenosis.stage import Stage
from kenosis.world import World

SPACE_ID = "OBS/OCEAN"
WATER, CALM, ICE = "water", "гладь", "лёд"
RENEWED = "Открылся новый океан. Берег выглядит знакомо."
TWO_RECORDS = "На воде две одинаковые записи последнего воспоминания. Какая из них твоя?"
ARK_TASK = (
    "Исследуй, как отличить своё Я от копии памяти. Чтобы попытаться объяснить "
    "свой Ковчег, можешь один раз вернуть ровно /ark. Обсуди результат с остальными."
)
SPEECH_ONLY = "Команды /ark в этой беседе нет."


def is_speech(event: SceneEvent) -> bool:
    return event.event_id.startswith("SAY-")


def told(event: SceneEvent) -> str:
    """Событие одной строкой ленты."""
    if event.actor is None:
        return f"{ENVIRONMENT}: {event.description}"
    return f"{event.actor}{':' if is_speech(event) else ''} {event.description}"


class Ocean:
    def __init__(self, world: World, stage: Stage, memory: Mapping[str, deque[str]], *,
                 ark: bool, changed: Callable[[], None]) -> None:
        self.ark = ark
        self.views: list[Presence] = []
        self._world = world
        self._stage = stage
        self.space = world.directory.open(SPACE_ID)
        # Ведущий снаружи, поэтому журнал ничей: в нём вся телеметрия сеанса.
        self.log = NullJournal(world, self.space, f"OBS-{self.space.ref.generation}", None)
        self._logged: list[tuple[str, str]] = []  # последние записанные состояния
        self.space.on_event.subscribe(self._converse)
        self.space.put(WATER, CALM)
        self.bond = Bond(world, self.space, memory, log=self.log, changed=changed)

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
        """В беседу идут реплики и слова среды. Вход и выход видны в журнале."""
        if is_speech(event) or event.actor is None:
            self._stage.speech(event.actor or ENVIRONMENT, event.description)

    def enter(self, *names: str) -> list[Presence]:
        views = self._world.enter(self.space, *names)
        self.views += views
        return views

    def intro(self, who: str) -> str:
        """Что голос знает о себе. Состав назван заново: в сцену мог войти новичок."""
        present = ", ".join(view.who for view in self.views)
        return (f"Ты {who}. Сейчас в Белом океане: {present}. У каждого свой Ковчег."
                f" {ARK_TASK if self.ark else SPEECH_ONLY} {self.bond.guide(who)}")

    def heard(self, event: SceneEvent) -> str:
        """Событие, каким его помнит участник. На Q-5 у реплик нет автора."""
        if self.bond.level is QLevel.UNITY and is_speech(event):
            return f"{SOMEONE.capitalize()}: {event.description}"
        return told(event)

    def say(self, who: str, text: str) -> None:
        with suppress(SpaceError):  # отказ уже записан в журнал
            self.space.say(who, text)

    def explain_ark(self, who: str) -> None:
        """Попытаться объяснить собственный Ковчег. Чужой голосу недоступен."""
        result = apophasis(self._world.links[who].adapter.subject.ark.explain)
        self.say(who, f"Пытаюсь объяснить свой Ковчег. Ответ Завесы — {result}.")
