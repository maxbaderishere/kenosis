"""Нулевое пространство: среда встречи (§3).

Пространство знает, кто в нём находится, что произошло и кому это было видно.
О переживаниях оно не знает ничего: для них нужен отдельный договор QUALIA.

Очереди ходов здесь нет. Каждый участник живёт в собственной задаче, а событие
попадает всем, кто вправе его видеть, в одно и то же мгновение.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from kenosis.ark import Ark
from kenosis.clocks import SceneClock, WorldTime
from kenosis.errors import (
    AlreadyPresent, DuplicateObject, NoSemanticLink, NotPresent, NullSpaceError, ObjectHidden,
    SpaceAlreadyOpen, StaleVersion,
)  # fmt: skip
from kenosis.errors import SpaceError as SpaceError  # прежний путь импорта


@dataclass(frozen=True, slots=True)
class SpaceRef:
    """Имя экземпляра среды. Переоткрытие под тем же именем меняет поколение."""

    space_id: str
    generation: int

    def __str__(self) -> str:
        return f"{self.space_id}#{self.generation}"


@dataclass(frozen=True, slots=True)
class SceneObject:
    object_id: str
    version: int
    state: str
    visible_to: frozenset[str] | None = None  # None: видят все присутствующие

    def seen_by(self, who: str) -> bool:
        return self.visible_to is None or who in self.visible_to


@dataclass(frozen=True, slots=True)
class SceneEvent:
    """Событие сцены вместе со списком тех, кому оно было показано."""

    event_id: str
    index: int
    actor: str | None  # У внешнего события нет автора среди субъектов сцены.
    description: str
    audience: frozenset[str]


class Presence:
    """Присутствие одного субъекта в одной сцене: его собственный поток событий."""

    def __init__(self, who: str, ref: SpaceRef) -> None:
        self.who = who
        self.ref = ref
        self._inbox: asyncio.Queue[SceneEvent | None] = asyncio.Queue()

    def deliver(self, event: SceneEvent) -> None:
        self._inbox.put_nowait(event)

    def end(self) -> None:
        self._inbox.put_nowait(None)

    async def __aiter__(self) -> AsyncIterator[SceneEvent]:
        """Воспринимать сцену, пока субъект в ней находится."""
        while (event := await self._inbox.get()) is not None:
            yield event


class NullSpace:
    """Один экземпляр общей сцены.

    Изменения сцены выполняются без ``await``, поэтому каждое неделимо: из двух
    одновременных движений к одному яблоку принимается ровно одно.
    """

    def __init__(self, ref: SpaceRef, time: WorldTime) -> None:
        self.ref = ref
        self.clock = SceneClock(time)
        self.on_event: Callable[[SceneEvent], None] | None = None
        self.on_refusal: Callable[[NullSpaceError], None] | None = None
        self._present: dict[str, Presence] = {}
        self._objects: dict[str, SceneObject] = {}
        self._events: list[SceneEvent] = []

    @property
    def members(self) -> frozenset[str]:
        return frozenset(self._present)

    @property
    def events(self) -> tuple[SceneEvent, ...]:
        return tuple(self._events)

    def enter(self, who: str, ark: Ark | None) -> Presence:
        """Войти со своим Ковчегом. Одного имени мало: назваться может и программа."""
        if ark is None:
            raise self.refused(NoSemanticLink(
                f"{who}: семантическая связь с {self.ref} не возникла", audience=[who]
            ))  # fmt: skip
        if who in self._present:
            raise self.refused(AlreadyPresent(f"{who} уже находится в {self.ref}", audience=[who]))
        presence = Presence(who, self.ref)
        self._present[who] = presence
        self._emit("ENTER", who, "входит")
        return presence

    def hosts(self, presence: Presence) -> bool:
        """Длится ли именно это присутствие, а не новое под тем же именем."""
        return self._present.get(presence.who) is presence

    def leave(self, who: str) -> SceneEvent:
        """Выход ни от чьего ответа не зависит."""
        self._require_member(who)
        self._present.pop(who).end()
        return self._emit("LEAVE", who, "выходит")

    def say(self, who: str, text: str) -> SceneEvent:
        """Общая реплика присутствующего субъекта."""
        self._require_member(who)
        return self._emit("SAY", who, self._message(text))

    def inject(self, text: str) -> SceneEvent:
        """Добавить извне описание события, не меняя объекты и состав сцены."""
        return self._emit("EXTERNAL", None, self._message(text))

    @staticmethod
    def _message(text: str) -> str:
        if not text.strip():
            raise SpaceError("Пустое сообщение")
        return text.strip()

    def put(self, object_id: str, state: str, visible_to: frozenset[str] | None = None) -> None:
        if object_id in self._objects:
            raise self.refused(DuplicateObject(f"объект {object_id} уже есть в сцене", about=object_id))
        self._objects[object_id] = SceneObject(object_id, 1, state, visible_to)

    def look(self, who: str, object_id: str) -> SceneObject:
        self._require_member(who)
        found = self._objects.get(object_id)
        if found is None or not found.seen_by(who):
            raise self.refused(ObjectHidden(
                f"{who} не видит объект {object_id}", audience=[who], about=object_id
            ))  # fmt: skip
        return found

    def change(
        self, who: str, object_id: str, expected_version: int, state: str, description: str
    ) -> SceneEvent:
        """Изменить объект, если его версия не изменилась с тех пор, как субъект его видел."""
        seen = self.look(who, object_id)
        if seen.version != expected_version:
            raise self.refused(StaleVersion(seen, audience=[who]))
        self._objects[object_id] = SceneObject(
            object_id, seen.version + 1, state, seen.visible_to
        )
        return self._emit(object_id, who, description, seen.visible_to)

    def witnessed_by(self, who: str) -> tuple[SceneEvent, ...]:
        return tuple(e for e in self._events if who in e.audience)

    def refused(self, error: NullSpaceError) -> NullSpaceError:
        """Сообщить об отказе наблюдателю журнала и вернуть ошибку для ``raise``."""
        if self.on_refusal is not None:
            self.on_refusal(error)
        return error

    def _emit(
        self, label: str, actor: str | None, description: str, limit: frozenset[str] | None = None
    ) -> SceneEvent:
        index = len(self._events) + 1
        audience = self.members if limit is None else self.members & limit
        event = SceneEvent(f"{label}-{index}", index, actor, description, audience)
        self._events.append(event)
        if self.on_event is not None:
            self.on_event(event)
        for who in audience:
            self._present[who].deliver(event)
        return event

    def _require_member(self, who: str) -> None:
        if who not in self._present:
            raise self.refused(NotPresent(f"{who} не находится в {self.ref}", audience=[who]))


class SpaceDirectory:
    """Открывает пространства и следит за поколениями."""

    def __init__(self, time: WorldTime) -> None:
        self._time = time
        self._open: dict[str, NullSpace] = {}
        self._last_generation: dict[str, int] = {}

    def open(self, space_id: str, first_generation: int = 1) -> NullSpace:
        if space_id in self._open:
            raise SpaceAlreadyOpen(f"{space_id} уже открыто", about=space_id)
        generation = self._last_generation.get(space_id, first_generation - 1) + 1
        self._last_generation[space_id] = generation
        space = NullSpace(SpaceRef(space_id, generation), self._time)
        self._open[space_id] = space
        return space

    def close(self, space_id: str) -> None:
        """Закрыть доступ к среде. Контексты реестра это не освобождает."""
        self._open.pop(space_id, None)

    def find(self, ref: SpaceRef) -> NullSpace | None:
        """Вернуть среду, только если совпадает и имя, и поколение."""
        space = self._open.get(ref.space_id)
        return space if space is not None and space.ref == ref else None
