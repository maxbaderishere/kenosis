"""Сборка мира: время, пространства, реестр, координатор и подключённые субъекты."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from itertools import count

from kenosis.clocks import CoordinatorClock, SubjectiveClock, WorldTime
from kenosis.qualia.adapter import Link, Sensorium, SubjectAdapter
from kenosis.qualia.coordinator import EDEN, AdmissionGuard, Coordinator, Runtime
from kenosis.qualia.realm import Realm, SynapticRealm
from kenosis.qualia.terms import Act, GrantKey, Mode, QLevel, Terms
from kenosis.registry import RegistryError, Soul, SoulRegistry
from kenosis.space import Access, NullSpace, Presence, SpaceDirectory, SpaceRef
from kenosis.subject import ConsentPolicy, Subject
from kenosis.supervisor import Supervisor


class World:
    """Один мир симуляции: общее время и всё, что в нём живёт.

    Мир собирает части, которые друг о друге почти не знают:

    * ``time`` — внешнее время, общее для всех задач;
    * ``directory`` — открытые Нулевые пространства и их поколения;
    * ``registry`` — учёт историй и контекстов, QS-017;
    * ``realm`` — аксиома о природе общего акта, по умолчанию мир романа;
    * ``links`` — подключённые субъекты и связь с каждым;
    * ``coordinator`` — протокол QUALIA;
    * ``supervisor`` — ведущий, который знает правду о сценах.

    Обычный путь: ``subject`` вводит субъекта в мир, ``enter`` — в сцену, ``terms`` составляет
    договор, ``open`` согласует его и калибрует. Дальше акты ведёт координатор.

    Создавать внутри работающего цикла событий: время мира берётся у него.
    """

    def __init__(
        self,
        *,
        runtime: Runtime = EDEN,
        guards: Iterable[AdmissionGuard] = (),
        realm: type[Realm] = SynapticRealm,
        coordinator_start: int = 0,
    ) -> None:
        self.time = WorldTime()
        self.directory = SpaceDirectory(self.time)
        self.registry = SoulRegistry()
        self.realm = realm(self.time, self._can_begin)
        self._guards = tuple(guards)
        self._runtime = runtime
        self.links: dict[str, Link] = {}
        self._numbers = count(1)
        self.coordinator = Coordinator(
            self.directory,
            self.registry,
            CoordinatorClock(self.time, "E1", coordinator_start),
            runtime=runtime,
            guards=self._guards,
        )
        self.supervisor = Supervisor(self.time, self.directory, self.coordinator)

    def _can_begin(self, act: Act, who: str) -> bool:
        """Открыта ли среда и держит ли в ней Ковчег каждого, без кого акт невозможен.

        SYNAPSIS связывает Ковчеги всех участников. Реконструкция у каждого своя.
        """
        space = self.directory.find(act.space)
        if space is None or space.access is not Access.OPEN:
            return False
        return self.linked(act.space, act.participants if act.mode is Mode.SYNAPSIS else {who})

    def linked(self, ref: SpaceRef, who: Iterable[str]) -> bool:
        """Связан ли с экземпляром собственный Ковчег каждого. Имени в сцене для этого мало."""
        return all(self.links[w].adapter.subject.ark.is_linked(ref) for w in who)

    def subject(
        self,
        soul_id: str,
        *,
        tempo: float | None = 1.0,
        policy: ConsentPolicy = lambda _terms: True,
        sensorium: Sensorium | None = None,
        ark_instance_id: str | None = None,
        deliberation_ms: int = 200,
        latency_ms: int = 20,
        scale: str = "common",
    ) -> SubjectAdapter:
        """Ввести субъекта. ``tempo=None`` означает, что его часы недоступны."""
        adapter = SubjectAdapter(
            Subject(soul_id, policy),
            self.time,
            self.realm,
            clock=SubjectiveClock(tempo),
            sensorium=sensorium,
            deliberation_ms=deliberation_ms,
            scale=scale,
        )
        self.attach(adapter, latency_ms=latency_ms, ark_instance_id=ark_instance_id)
        return adapter

    def attach(
        self, adapter: SubjectAdapter, *, latency_ms: int = 20, ark_instance_id: str | None = None
    ) -> None:
        """Связать адаптер с координатором.

        История может быть учтена раньше, чем подключилась: так бывает с людьми
        Колыбели и с линией после развилки. Второй записи тогда не заводят.
        """
        if adapter.who in self.links:
            raise RegistryError(f"история {adapter.who} уже подключена")
        if not self.registry.is_known(adapter.who):
            self.registry.register(Soul(adapter.who, ark_instance_id))
        self.links[adapter.who] = Link(adapter, self.time, latency_ms)
        self.coordinator.attach(self.links[adapter.who])

    def next_number(self) -> int:
        """Номер для сеанса, договора или акта, единый на весь мир."""
        return next(self._numbers)

    def enter(self, space: NullSpace, *who: str) -> list[Presence]:
        """Войти в сцену вместе. В реестр попадает только тот, кого сцена приняла."""
        views = []
        for soul_id in who:
            views.append(space.enter(soul_id, self.links[soul_id].adapter.subject.ark))
            self.registry.connect(space.ref, soul_id)
        return views

    def terms(
        self,
        space: NullSpace,
        source: str,
        members: Iterable[str],
        channel: str,
        *,
        level: QLevel = QLevel.SENSORY,
        mode: Mode = Mode.SYNAPSIS,
        session_id: str = "DEMO-042",
        grant_id: str = "G-7",
        revision: int = 1,
        lifetime_ms: int = 8_000,
        max_acts: int = 1,
        projection: Mapping[str, str] | None = None,
    ) -> Terms:
        """Договор, действующий с этой минуты, для нынешнего состава сцены."""
        now = self.coordinator.clock.now
        return Terms(
            space=space.ref,
            session_id=session_id,
            grant_id=grant_id,
            revision=revision,
            mode=mode,
            level=level,
            source=source,
            members=frozenset(members),
            scene_members=space.members,
            scope=frozenset({channel}),
            clock_epoch=self.coordinator.clock.epoch,
            valid_from=now,
            valid_until=now + lifetime_ms,
            max_acts=max_acts,
            projection=tuple(sorted((projection or {}).items())),
        )

    async def open(self, terms: Terms) -> GrantKey:
        """Согласовать и откалибровать договор. Отказ виден по ``grants[key].ended``."""
        if await self.coordinator.negotiate(terms):
            await self.coordinator.calibrate(terms.key)
        return terms.key

    async def limit_depth(self, runtime: Runtime) -> None:
        """Сменить сборку протокола на ходу. Перезапуск координатора её сохранит."""
        self._runtime = runtime
        await self.coordinator.limit_depth(runtime)

    def restart_coordinator(self, epoch: str, start: int = 0) -> Coordinator:
        """Перезапуск: журнал пережил сбой, шкала времени и готовности — нет."""
        self.coordinator = Coordinator(
            self.directory,
            self.registry,
            CoordinatorClock(self.time, epoch, start),
            runtime=self._runtime,
            journal=type(self.coordinator.journal)(self.coordinator.journal.entries),
            guards=self._guards,
        )
        for link in self.links.values():
            self.coordinator.attach(link)
        self.supervisor.watch(self.coordinator)
        return self.coordinator
