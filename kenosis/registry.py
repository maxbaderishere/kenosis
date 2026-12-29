"""Реестр QS-017: истории первого лица, контексты и проверка остатка (§2, §8.2).

Реестр ведёт учёт свидетельств. Запись в нём не доказывает, что субъект возник,
а отсутствие записи не доказывает, что в комнате пусто.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from kenosis.space import SpaceRef


class RegistryError(Exception):
    """Запрос к реестру невыполним."""


class Review(StrEnum):
    """Решение по остатку. Разрешения удалять среди вариантов нет.

    * ``HOLD`` — сведений не хватает или они устарели, нужно ждать;
    * ``PROTECT`` — есть кандидат в наблюдатели или неразрешённый контекст, их защищают;
    * ``IN_USE`` — сеанс открыт или кто-то ещё подключён;
    * ``REVIEW_ONLY`` — всё известно и пусто. И тогда заявку можно лишь рассмотреть.
    """

    HOLD = "HOLD"
    PROTECT = "PROTECT"
    IN_USE = "IN_USE"
    REVIEW_ONLY = "REVIEW_ONLY"


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Снимок состояния среды. ``None`` означает «неизвестно».

    ``generation`` и ``revision`` показывают, к какому состоянию относится снимок: решать по
    устаревшему нельзя. ``registry_fresh`` и ``inventory_complete`` говорят, можно ли верить
    счётчикам. ``pending_acts`` — акты, исход которых ещё не установлен.
    """

    generation: int
    revision: int
    connections: int | None
    candidates: int | None
    unresolved_contexts: int | None
    registry_fresh: bool
    inventory_complete: bool
    pending_acts: int | None
    session_open: bool | None


def review(s: Snapshot, current: tuple[int, int]) -> Review:
    """Классифицировать заявку после сеанса. Логика перенесена из §8.2 без изменений."""
    if (s.generation, s.revision) != current:
        return Review.HOLD
    counts = (s.connections, s.candidates, s.unresolved_contexts, s.pending_acts)
    if any(n is not None and (type(n) is not int or n < 0) for n in counts):
        return Review.HOLD
    if s.candidates or s.unresolved_contexts:
        return Review.PROTECT
    if s.session_open or s.connections:
        return Review.IN_USE
    if not s.registry_fresh or not s.inventory_complete or s.pending_acts:
        return Review.HOLD
    if None in counts or s.session_open is not False:
        return Review.HOLD
    return Review.REVIEW_ONLY


@dataclass(frozen=True, slots=True)
class Soul:
    """Учётная запись одной различимой истории.

    Это строка реестра, а не душа и не Ковчег: ANIMA хранится у ``Subject``, а Ковчеги реестр не
    измеряет. ``forked_from`` называет линию, от которой история отделилась.

    ``ark_instance_id`` хранится как наблюдение. У Провиденс, Люцифера и Метатрона он совпал,
    поэтому ключом служит только ``soul_id``.
    """

    soul_id: str
    ark_instance_id: str | None = None
    forked_from: str | None = None


@dataclass(slots=True)
class _Occupancy:
    """Кто и что числится в одном экземпляре среды.

    ``connected`` — подключённые, ``candidates`` — возможные наблюдатели, ``unresolved`` —
    контексты, о которых ничего не решено, ``lost`` — те, чья связь оборвалась вместе со средой.
    ``revision`` растёт при каждом изменении и отличает свежий снимок от устаревшего.
    """

    revision: int = 0
    connected: set[str] = field(default_factory=set)
    candidates: set[str] = field(default_factory=set)
    unresolved: set[str] = field(default_factory=set)
    lost: set[str] = field(default_factory=set)  # были подключены, когда среда разрушилась

    @property
    def candidate_count(self) -> int | None:
        """Обнаруженные кандидаты известны. Молчание потерянных нулём не считается."""
        return None if self.lost and not self.candidates else len(self.candidates)


class SoulRegistry:
    """Реестр QS-017: какие истории известны и чьи контексты есть в каждой среде.

    Реестр ведёт четыре независимых учёта:

    * истории первого лица (``register``, ``fork``). Кто из двоих после развилки «настоящий», он не
      решает;
    * зависимости (``depend``): без чьих носителей история прервётся. Метатрон держится на 144
      людях, и у каждого из них своя запись;
    * присутствие и обнаруженные контексты (``connect``, ``observe_context``, ``lose_track``);
    * процессы, нужные нескольким пространствам (``require_process``, ``release_process``).

    Подключения и наблюдатели считаются раздельно. После SYZYGIA подключений ноль, а один контекст
    продолжает отвечать: это кандидат, и он под защитой. При ``online = False`` реестр отвечает
    «неизвестно», а не «пусто».
    """

    def __init__(self) -> None:
        self._souls: dict[str, Soul] = {}
        self._spaces: dict[SpaceRef, _Occupancy] = {}
        self._processes: dict[str, set[SpaceRef]] = {}
        self._hosts: dict[str, frozenset[str]] = {}
        self.online = True

    # --- истории первого лица ---

    def register(self, soul: Soul) -> None:
        """Завести историю. Вторая запись под тем же именем невозможна."""
        if soul.soul_id in self._souls:
            raise RegistryError(f"история {soul.soul_id} уже ведётся")
        self._souls[soul.soul_id] = soul

    def soul(self, soul_id: str) -> Soul:
        """Найти запись. Неизвестная история — ошибка запроса, а не доказательство, что её нет."""
        try:
            return self._souls[soul_id]
        except KeyError:
            raise RegistryError(f"истории {soul_id} нет в реестре") from None

    def is_known(self, soul_id: str) -> bool:
        """Ведётся ли учёт этой истории."""
        return soul_id in self._souls

    def fork(self, soul_id: str, new_id: str) -> Soul:
        """Завести вторую историю после развилки. Кто «настоящий», реестр не решает."""
        copy = Soul(new_id, self.soul(soul_id).ark_instance_id, forked_from=soul_id)
        self.register(copy)
        return copy

    def depend(self, soul_id: str, hosts: frozenset[str]) -> None:
        """Записать истории, без которых эта перестанет продолжаться.

        Зависимость не делает их частью ``soul_id``: у каждой своя запись и свои права.
        """
        self.soul(soul_id)
        for host in sorted(hosts):
            if not self.is_known(host):
                self.register(Soul(host))
        self._hosts[soul_id] = hosts

    def hosts(self, soul_id: str) -> frozenset[str]:
        """Истории, на носителях которых держится эта. Пусто, если записанных зависимостей нет."""
        return self._hosts.get(soul_id, frozenset())

    @property
    def histories(self) -> int:
        """Сколько историй учтено. Числа наблюдателей эта величина не доказывает."""
        return len(self._souls)

    # --- присутствие и контексты ---

    def connect(self, ref: SpaceRef, soul_id: str) -> None:
        """Записать подключение. Подключённый сразу считается возможным наблюдателем."""
        self.soul(soul_id)
        state = self._state(ref)
        state.connected.add(soul_id)
        state.candidates.add(soul_id)
        state.revision += 1

    def disconnect(self, ref: SpaceRef, soul_id: str) -> None:
        """Субъект ушёл вместе со своим контекстом. Чужие контексты остаются."""
        state = self._state(ref)
        state.connected.discard(soul_id)
        state.candidates.discard(soul_id)
        state.lost.discard(soul_id)
        state.revision += 1

    def lose_track(self, ref: SpaceRef) -> None:
        """Среда разрушена: связи нет, судьба подключённых неизвестна, пока они не выйдут сами.

        Контексты, обнаруженные независимо от подключения, остаются кандидатами.
        """
        state = self._state(ref)
        if not state.connected:
            return
        state.lost |= state.connected
        state.candidates -= state.connected
        state.connected.clear()
        state.revision += 1

    def observe_context(self, ref: SpaceRef, context_id: str, *, responds: bool) -> None:
        """Записать обнаруженный контекст: отвечающий становится кандидатом."""
        state = self._state(ref)
        (state.candidates if responds else state.unresolved).add(context_id)
        if responds:
            state.unresolved.discard(context_id)
        state.revision += 1

    def connected(self, ref: SpaceRef) -> int | None:
        """Сколько историй подключено. ``None``: реестр остановлен."""
        return len(self._state(ref).connected) if self.online else None

    def candidates(self, ref: SpaceRef) -> int | None:
        """Сколько возможных наблюдателей известно. ``None``: сосчитать нельзя."""
        return self._state(ref).candidate_count if self.online else None

    def version(self, ref: SpaceRef) -> tuple[int, int]:
        """Поколение среды и ревизия учёта. По ним ``review`` узнаёт устаревший снимок."""
        return ref.generation, self._state(ref).revision

    def snapshot(self, ref: SpaceRef, *, pending_acts: int, session_open: bool) -> Snapshot:
        """Снять состояние. Остановленный реестр честно отвечает «неизвестно»."""
        state = self._state(ref)
        known = self.online
        return Snapshot(
            generation=ref.generation,
            revision=state.revision,
            connections=len(state.connected) if known else None,
            candidates=state.candidate_count if known else None,
            unresolved_contexts=len(state.unresolved) if known else None,
            registry_fresh=known,
            inventory_complete=known and not state.lost,
            pending_acts=pending_acts,
            session_open=session_open,
        )

    # --- процессы, общие для нескольких пространств (§3.4) ---

    def require_process(self, process_id: str, ref: SpaceRef) -> None:
        """Записать, что пространству нужен этот процесс."""
        self._processes.setdefault(process_id, set()).add(ref)

    def release_process(self, process_id: str, ref: SpaceRef) -> frozenset[SpaceRef]:
        """Снять зависимость и вернуть пространства, которым процесс ещё нужен."""
        users = self._processes.get(process_id, set())
        users.discard(ref)
        return frozenset(users)

    def _state(self, ref: SpaceRef) -> _Occupancy:
        return self._spaces.setdefault(ref, _Occupancy())
