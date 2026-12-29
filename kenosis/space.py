"""Нулевое пространство: среда встречи (§3).

Пространство знает, кто в нём находится, что произошло и кому это было видно.
О переживаниях оно не знает ничего: для них нужен отдельный договор QUALIA.

Доступ и целостность — разные вещи. Штатно закрытая сцена может остаться целой, а
изолированная ещё не обязательно повреждена. Оба состояния хранит сам экземпляр,
поэтому старая ссылка на него не открывает закрытую сцену.

Очереди ходов здесь нет. Каждый участник живёт в собственной задаче, а событие
попадает всем, кто вправе его видеть, в одно и то же мгновение.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field, replace
from enum import StrEnum

from kenosis.ark import Ark, SemanticLink
from kenosis.clocks import SceneClock, WorldTime
from kenosis.errors import (
    AlreadyPresent, DuplicateObject, ForeignObject, NoSemanticLink, NotPresent, NullSpaceError,
    ObjectHidden, SpaceAlreadyOpen, SpaceClosed, SpaceIsolated, StaleVersion,
)  # fmt: skip
from kenosis.errors import SpaceError as SpaceError  # прежний путь импорта
from kenosis.signals import Signal


class Access(StrEnum):
    """Можно ли действовать в экземпляре.

    О том, цела ли сцена, доступ не говорит: для этого есть ``Integrity``. Выйти и прочитать историю
    можно при любом значении, даже из закрытой сцены.
    """

    OPEN = "OPEN"
    ISOLATED = "ISOLATED"  # до проверки: читать и выходить можно, менять нельзя
    CLOSED = "CLOSED"  # навсегда


class Integrity(StrEnum):
    """Что на самом деле стало со сценой. Процента прочности нет.

    Это правда о сцене, она известна только снаружи, ведущему. Участники и журнал видят лишь
    наблюдаемую целостность (``Supervisor.observed``), а она бывает и неизвестной.
    """

    INTACT = "INTACT"
    DEGRADED = "DEGRADED"  # подтверждены несовместимые версии одного объекта
    COLLAPSED = "COLLAPSED"  # поколение потеряно навсегда


@dataclass(frozen=True, slots=True)
class SpaceRef:
    """Имя экземпляра среды. Переоткрытие под тем же именем меняет поколение.

    Два одинаковых Белых океана могут иметь разную историю. Договоры, связи Ковчегов и записи
    реестра привязаны к паре целиком, поэтому новое поколение не наследует прежних разрешений.
    """

    space_id: str
    generation: int

    def __str__(self) -> str:
        return f"{self.space_id}#{self.generation}"


@dataclass(frozen=True, slots=True)
class SceneObject:
    """Одна версия предмета сцены. Изменение создаёт следующую, а прежняя остаётся в истории.

    По ``version`` сцена узнаёт, что предмет изменился, пока участник думал. Два разных состояния
    под одним номером означают, что единой сцены больше нет (``NullSpace.attest``).
    """

    object_id: str
    version: int
    state: str
    visible_to: frozenset[str] | None = None  # None: видят все присутствующие
    # Кто материализовал. None: предмет принадлежит среде. В сверке версий не участвует.
    maker: str | None = field(default=None, compare=False)

    def seen_by(self, who: str) -> bool:
        """Вправе ли участник видеть этот предмет."""
        return self.visible_to is None or who in self.visible_to


@dataclass(frozen=True, slots=True)
class SceneEvent:
    """Событие сцены вместе со списком тех, кому оно было показано.

    ``audience`` фиксируется в момент события: вошедший позже его не увидит. ``index`` задаёт единый
    порядок ленты. Начало ``event_id`` называет род события: ``ENTER``, ``LEAVE``, ``SAY``, ``ONE``,
    ``EXTERNAL``, ``OUTSIDE`` или имя предмета.
    """

    event_id: str
    index: int
    actor: str | None  # None: событие среды, общая реплика или голос извне, см. ``common`` и ``outside``
    description: str
    audience: frozenset[str]

    @property
    def common(self) -> bool:
        """Общая реплика: сказана от имени нескольких, и одного автора у неё нет."""
        return self.event_id.startswith("ONE-")

    @property
    def outside(self) -> bool:
        """Слова того, кто говорит извне. Он не участник и не среда."""
        return self.event_id.startswith("OUTSIDE-")


class Presence:
    """Присутствие одного субъекта в одной сцене: его собственный поток событий.

    Держится на связи, которую открыл Ковчег, и заканчивается вместе с ней. Сам Ковчег сцене не
    достаётся: у присутствия есть только ``SemanticLink``.

    События приходят в личную очередь, и субъект читает её в собственном темпе. Медленный никого не
    задерживает и ничего не пропускает: уже доставленное дочитывают и после выхода.
    """

    def __init__(self, who: str, ref: SpaceRef, link: SemanticLink) -> None:
        self.who = who
        self.ref = ref
        self._link = link
        self._inbox: asyncio.Queue[SceneEvent | None] = asyncio.Queue()

    def deliver(self, event: SceneEvent) -> None:
        """Передать событие в личный поток. Ждать, пока субъект его прочтёт, сцена не будет."""
        self._inbox.put_nowait(event)

    def own(self, event: SceneEvent) -> None:
        """Связать событие с тем, кто его совершил."""
        self._link.own((self.ref, event.event_id))

    def mine(self, event: SceneEvent) -> bool:
        """Узнаёт ли Ковчег этого субъекта событие своим. Имя автора для этого не нужно."""
        return self._link.was_me((self.ref, event.event_id))

    def end(self) -> None:
        """Оборвать связь и завершить поток. Ковчег остаётся у субъекта."""
        self._link.sever()
        self._inbox.put_nowait(None)

    async def __aiter__(self) -> AsyncIterator[SceneEvent]:
        """Воспринимать сцену, пока субъект в ней находится."""
        while (event := await self._inbox.get()) is not None:
            yield event


class NullSpace:
    """Один экземпляр Нулевого пространства: общая сцена, где встречаются субъекты.

    Войти можно только с Ковчегом (``enter``). Тело, образ и даже речь необязательны: участник,
    который молчит, присутствует так же, как остальные.

    Сцена отвечает за три вещи: кто в ней находится, какие в ней предметы и кому показано каждое
    событие. Чужих чувств она не передаёт. Провиденс видит круги на воде и может догадаться, что
    Габриэлу холодно, но почувствовать этот холод она может только по договору QUALIA.

    Изменения сцены выполняются без ``await``, поэтому каждое неделимо: из двух одновременных
    движений к одному яблоку принимается ровно одно, а второй участник получает ``StaleVersion``.
    Добавить сюда ``await`` значит сломать это правило.

    Экземпляр живёт один раз. После ``shut`` его не открыть, следующая сцена с тем же именем получит
    новое поколение. Открывает и закрывает экземпляры ``SpaceDirectory``.

    Имя досталось от старой рабочей области MANNA: в 2029 году две модели сорок минут согласовывали
    маршруты, а в счёте стояло ноль токенов. Сегодня тот обмен отнесли бы к TEHOM.
    """

    def __init__(self, ref: SpaceRef, time: WorldTime) -> None:
        self.ref = ref
        self.clock = SceneClock(time)
        self.on_event: Signal[SceneEvent] = Signal()
        self.on_refusal: Signal[NullSpaceError] = Signal()
        self._time = time
        self._access = Access.OPEN
        self._integrity = Integrity.INTACT
        self._collapse_at: int | None = None
        self._present: dict[str, Presence] = {}
        self._objects: dict[str, SceneObject] = {}
        self._confirmed: dict[tuple[str, int], SceneObject] = {}  # каждая версия, что была в сцене
        self._conflicts: set[str] = set()
        self._events: list[SceneEvent] = []

    # --- доступ и целостность ---

    @property
    def access(self) -> Access:
        """Можно ли действовать. С назначенного мига раскрытия сцена уже закрыта."""
        return Access.CLOSED if self._doomed else self._access

    @property
    def integrity(self) -> Integrity:
        """Фактическая целостность. Участникам её не сообщают."""
        return Integrity.COLLAPSED if self._doomed else self._integrity

    @property
    def conflicts(self) -> frozenset[str]:
        """Объекты, о которых подтверждены несовместимые сведения."""
        return frozenset(self._conflicts)

    @property
    def _doomed(self) -> bool:
        """Наступил ли назначенный миг раскрытия, даже если его обработчик ещё не вызван."""
        return self._collapse_at is not None and self._time.now >= self._collapse_at

    def require_open(self, *audience: str) -> None:
        """Проверить перед любым изменением состава, объектов или ленты."""
        self._require_not_closed(*audience)
        if self.access is Access.ISOLATED:
            raise self.refused(SpaceIsolated(
                f"{self.ref} изолировано до проверки", audience=audience, about=str(self.ref)
            ))  # fmt: skip

    def _require_not_closed(self, *audience: str) -> None:
        if self.access is Access.CLOSED:
            raise self.refused(SpaceClosed(
                f"{self.ref} уже закрыто", audience=audience, about=str(self.ref)
            ))  # fmt: skip

    def isolate(self) -> None:
        """Запретить изменения до проверки. О целости сцены это ничего не говорит."""
        self._require_not_closed()
        self._access = Access.ISOLATED

    def reopen(self) -> None:
        """Снять изоляцию. Сцену с неразрешённым расхождением открыть нельзя."""
        self._require_not_closed()
        if self._integrity is not Integrity.INTACT:
            raise SpaceError(f"{self.ref}: состояние сцены не сверено", about=str(self.ref))
        self._access = Access.OPEN

    def attest(self, claimed: SceneObject) -> bool:
        """Принять подтверждённую извне версию объекта и сверить её со своей.

        Две разные версии под одним номером означают, что единой сцены больше нет.
        Это не ``StaleVersion``: там расходятся номера, а история одна.
        """
        self._require_not_closed()
        known = self._confirmed.get((claimed.object_id, claimed.version))
        if known is None:
            raise self.refused(ObjectHidden(
                f"версии {claimed.version} объекта {claimed.object_id} в сцене не было",
                about=claimed.object_id,
            ))  # fmt: skip
        if known == claimed:
            return True
        self._conflicts.add(claimed.object_id)
        self._integrity = Integrity.DEGRADED
        self._access = Access.ISOLATED
        return False

    def reconcile(self, object_id: str, state: str) -> SceneObject:
        """Записать согласованное состояние новой версией. Обе спорные больше не действуют."""
        self._require_not_closed()
        if object_id not in self._conflicts:
            raise SpaceError(f"об объекте {object_id} нет расхождений", about=object_id)
        # Предмет могли развоплотить: тогда согласие о его состоянии возвращает его в сцену.
        version = self._next_version(object_id)
        disputed = self._confirmed[object_id, version - 1]
        agreed = self._store(replace(disputed, version=version, state=state))
        self._conflicts.discard(object_id)
        if not self._conflicts:
            self._integrity = Integrity.INTACT
        return agreed

    def ordain_collapse(self, at: int) -> None:
        """Назначить миг раскрытия. С него сцена разрушена для любой проверки.

        Поэтому раскрытие опережает допуск того же такта, в каком бы порядке цикл
        событий ни вызвал их обработчики.
        """
        self._require_not_closed()
        self._collapse_at = at if self._collapse_at is None else min(at, self._collapse_at)

    def shut(self, *, collapsed: bool = False) -> bool:
        """Закрыть экземпляр навсегда. ``False``: он уже закрыт. Вызывает каталог.

        Состояние меняется раньше всего остального. Состав сохраняется: участники
        выходят сами, а их последнее присутствие видно внешней диагностике.
        """
        if self._access is Access.CLOSED:
            return False
        if collapsed or self._doomed:
            self._integrity = Integrity.COLLAPSED
        self._access = Access.CLOSED
        self._collapse_at = None
        self.clock.stop()
        for presence in self._present.values():
            presence.end()
        return True

    # --- сцена ---

    @property
    def members(self) -> frozenset[str]:
        """Кто числится в сцене. После закрытия имена остаются, пока участники не выйдут сами."""
        return frozenset(self._present)

    @property
    def events(self) -> tuple[SceneEvent, ...]:
        """Вся лента по порядку. Это взгляд снаружи, участнику отвечает ``witnessed_by``."""
        return tuple(self._events)

    def enter(self, who: str, ark: Ark | None) -> Presence:
        """Войти со своим Ковчегом. Одного имени мало: назваться может и программа.

        Одно «Я» не входит в сцену дважды, даже под другим именем.
        """
        self.require_open(who)
        if ark is None:
            raise self.refused(NoSemanticLink(
                f"{who}: семантическая связь с {self.ref} не возникла", audience=[who]
            ))  # fmt: skip
        if who in self._present:
            raise self.refused(AlreadyPresent(f"{who} уже находится в {self.ref}", audience=[who]))
        try:
            link = ark.link(self.ref)
        except AlreadyPresent as twice:
            twice.audience = frozenset({who})
            self.refused(twice)
            raise
        presence = Presence(who, self.ref, link)
        self._present[who] = presence
        self._emit("ENTER", who, "входит")
        return presence

    def hosts(self, presence: Presence) -> bool:
        """Длится ли именно это присутствие, а не новое под тем же именем."""
        return self._present.get(presence.who) is presence

    def leave(self, who: str) -> SceneEvent | None:
        """Выход ни от чьего ответа не зависит. Из изолированной или закрытой сцены уходят молча."""
        self._require_member(who)
        self._present.pop(who).end()
        return self._emit("LEAVE", who, "выходит") if self.access is Access.OPEN else None

    def say(self, who: str, text: str) -> SceneEvent:
        """Общая реплика присутствующего субъекта."""
        self.require_open(who)
        self._require_member(who)
        return self._emit("SAY", who, self._message(text))

    def say_as_one(self, members: frozenset[str], text: str) -> SceneEvent:
        """Общая реплика нескольких присутствующих. Ни один из них её автором не назван."""
        self.require_open(*members)
        for who in sorted(members):
            self._require_member(who)
        return self._emit("ONE", None, self._message(text))

    def inject(self, text: str) -> SceneEvent:
        """Добавить извне описание события, не меняя объекты и состав сцены."""
        self.require_open()
        return self._emit("EXTERNAL", None, self._message(text))

    def address(self, text: str) -> SceneEvent:
        """Обратиться к присутствующим извне. Говорящий в сцену не входит."""
        self.require_open()
        return self._emit("OUTSIDE", None, self._message(text))

    @staticmethod
    def _message(text: str) -> str:
        if not text.strip():
            raise SpaceError("Пустое сообщение")
        return text.strip()

    def put(self, object_id: str, state: str, visible_to: frozenset[str] | None = None) -> None:
        """Поставить предмет от имени среды. Событием это не становится."""
        self.require_open()
        if object_id in self._objects:
            raise self.refused(DuplicateObject(f"объект {object_id} уже есть в сцене", about=object_id))
        self._store(SceneObject(object_id, self._next_version(object_id), state, visible_to))

    def revise(self, object_id: str, state: str | None, description: str) -> SceneEvent:
        """Изменение извне. None убирает предмет, сохраняя историю его версий."""
        self.require_open()
        current = self._objects.get(object_id)
        if current is None:
            raise self.refused(ObjectHidden(f"объекта {object_id} нет в сцене", about=object_id))
        if state is None:
            del self._objects[object_id]
        else:
            self._store(replace(current, version=current.version + 1, state=state))
        return self._emit("EXTERNAL", None, description, current.visible_to)

    @property
    def objects(self) -> tuple[SceneObject, ...]:
        """Все предметы сцены. Это взгляд снаружи, участнику отвечает ``visible``."""
        return tuple(self._objects.values())

    def visible(self, who: str) -> tuple[SceneObject, ...]:
        """Предметы, которые вправе видеть присутствующий."""
        self._require_member(who)
        return tuple(o for o in self._objects.values() if o.seen_by(who))

    def materialize(self, who: str, object_id: str, state: str, description: str) -> SceneEvent:
        """Создать предмет от своего имени. Видят его все, как и само создание.

        Имя развоплощённого предмета свободно, а его версии продолжаются: двух разных
        состояний под одним номером в экземпляре не бывает.
        """
        self.require_open(who)
        self._require_member(who)
        if object_id in self._objects:
            raise self.refused(DuplicateObject(
                f"объект {object_id} уже есть в сцене", audience=[who], about=object_id
            ))  # fmt: skip
        self._store(SceneObject(object_id, self._next_version(object_id), state, maker=who))
        return self._emit(object_id, who, description)

    def dissolve(
        self, who: str, object_id: str, expected_version: int, description: str
    ) -> SceneEvent:
        """Развоплотить собственный предмет. События о нём остаются в истории."""
        self.require_open(who)
        seen = self._current(who, object_id, expected_version)
        if seen.maker != who:
            raise self.refused(ForeignObject(
                f"{object_id} создан не тобой", audience=[who], about=object_id
            ))  # fmt: skip
        del self._objects[object_id]
        return self._emit(object_id, who, description, seen.visible_to)

    def look(self, who: str, object_id: str) -> SceneObject:
        """Посмотреть на предмет. Нет его или он скрыт, отказ не уточняет."""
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
        self.require_open(who)
        seen = self._current(who, object_id, expected_version)
        self._store(replace(seen, version=seen.version + 1, state=state))
        return self._emit(object_id, who, description, seen.visible_to)

    def witnessed_by(self, who: str) -> tuple[SceneEvent, ...]:
        """Что из ленты было показано этому участнику."""
        return tuple(e for e in self._events if who in e.audience)

    def refused(self, error: NullSpaceError) -> NullSpaceError:
        """Сообщить об отказе наблюдателю журнала и вернуть ошибку для ``raise``."""
        self.on_refusal.emit(error)
        return error

    def _current(self, who: str, object_id: str, expected_version: int) -> SceneObject:
        """Предмет, если с тех пор, как субъект его видел, никто его не менял."""
        seen = self.look(who, object_id)
        if seen.version != expected_version:
            raise self.refused(StaleVersion(seen, audience=[who]))
        return seen

    def _next_version(self, object_id: str) -> int:
        return 1 + max((v for name, v in self._confirmed if name == object_id), default=0)

    def _store(self, current: SceneObject) -> SceneObject:
        self._objects[current.object_id] = current
        self._confirmed[current.object_id, current.version] = current
        return current

    def _emit(
        self, label: str, actor: str | None, description: str, limit: frozenset[str] | None = None
    ) -> SceneEvent:
        index = len(self._events) + 1
        audience = self.members if limit is None else self.members & limit
        event = SceneEvent(f"{label}-{index}", index, actor, description, audience)
        self._events.append(event)
        if actor in self._present:
            self._present[actor].own(event)
        self.on_event.emit(event)
        for who in audience:
            self._present[who].deliver(event)
        return event

    def _require_member(self, who: str) -> None:
        if who not in self._present:
            raise self.refused(NotPresent(f"{who} не находится в {self.ref}", audience=[who]))


class SpaceDirectory:
    """Открывает пространства и следит за поколениями.

    Под одним именем одновременно открыт один экземпляр. Закрытый каталог помнит дальше
    (``recall``), чтобы из него можно было выйти, а ведущий мог его осмотреть. На ``closed``
    подписаны координатор и ведущий: о потере сцены они узнают в то же мгновение.
    """

    def __init__(self, time: WorldTime) -> None:
        self.closed: Signal[NullSpace] = Signal()
        self._time = time
        self._open: dict[str, NullSpace] = {}
        self._known: dict[SpaceRef, NullSpace] = {}
        self._last_generation: dict[str, int] = {}

    def open(self, space_id: str, first_generation: int = 1) -> NullSpace:
        """Открыть следующее поколение сцены с этим именем."""
        if space_id in self._open:
            raise SpaceAlreadyOpen(f"{space_id} уже открыто", about=space_id)
        generation = self._last_generation.get(space_id, first_generation - 1) + 1
        self._last_generation[space_id] = generation
        space = NullSpace(SpaceRef(space_id, generation), self._time)
        self._open[space_id] = self._known[space.ref] = space
        return space

    def close(self, ref: SpaceRef) -> bool:
        """Закрыть именно это поколение. Контексты реестра это не освобождает.

        ``False`` означает, что оно уже закрыто или неизвестно. Запоздалый вызов
        для старого поколения нового не касается.
        """
        return self._retire(ref, collapsed=False)

    def collapse(self, ref: SpaceRef) -> bool:
        """APOCALYPSIS: поколение разрушено и потеряно навсегда. Повтор ничего не меняет."""
        return self._retire(ref, collapsed=True)

    def _retire(self, ref: SpaceRef, *, collapsed: bool) -> bool:
        space = self.find(ref)
        if space is None or not space.shut(collapsed=collapsed):
            return False
        del self._open[ref.space_id]
        self.closed.emit(space)
        return True

    def find(self, ref: SpaceRef) -> NullSpace | None:
        """Вернуть среду, только если совпадает и имя, и поколение."""
        space = self._open.get(ref.space_id)
        return space if space is not None and space.ref == ref else None

    def recall(self, ref: SpaceRef) -> NullSpace | None:
        """Вернуть любой экземпляр, в том числе закрытый: для выхода и диагностики."""
        return self._known.get(ref)
