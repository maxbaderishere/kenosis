"""Один океан наблюдения: сцена, связь голосов и то, что им о ней говорят."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping

from kenosis.errors import SpaceError
from kenosis.observe.bond import SOMEONE, Bond
from kenosis.observe.names import ENVIRONMENT
from kenosis.parokhet import apophasis
from kenosis.qualia.terms import QLevel
from kenosis.space import Presence, SceneEvent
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
        self.space.on_event.subscribe(lambda event: stage.note(told(event)))
        self.space.put(WATER, CALM)
        self.bond = Bond(world, self.space, memory, report=stage.note, changed=changed)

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
        try:
            self.space.say(who, text)
        except SpaceError as refusal:
            self._stage.log(refusal.level, f"{who}: реплика не прозвучала. {refusal}.")

    def explain_ark(self, who: str) -> None:
        """Попытаться объяснить собственный Ковчег. Чужой голосу недоступен."""
        result = apophasis(self._world.links[who].adapter.subject.ark.explain)
        self.say(who, f"Пытаюсь объяснить свой Ковчег. Ответ Завесы — {result}.")
