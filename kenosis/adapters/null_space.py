"""Адаптер Нулевого пространства: одна дверь для любой формы мышления (§1.2, §2, §3).

Адаптер предлагает участие, передаёт согласие и доставляет квитанцию. Ковчег он
только предъявляет среде: прочесть, сравнить или скопировать его нечем. Биологический
и искственный разум проходят один и тот же путь, различаются лишь их формы.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from kenosis.adapters.forms import MindForm, calibrated_channels
from kenosis.clocks import SubjectiveClock, WorldTime
from kenosis.errors import (
    AdapterConflict, AlreadyPresent, Denial, NoSemanticLink, NothingToShare, NotPresent,
    OntologicalIncompatibility, QualiaDenied,
)  # fmt: skip
from kenosis.parokhet import Layer, require_representable
from kenosis.qualia.adapter import Code, Percept, SubjectAdapter
from kenosis.qualia.journal import ActRecord
from kenosis.qualia.realm import Realm
from kenosis.qualia.terms import ActKey, Consent, Mode, Terms, level_of
from kenosis.space import NullSpace, Presence
from kenosis.subject import Subject
from kenosis.world import World


class FormAdapter(SubjectAdapter):
    """Адаптер субъекта, который знает устройство его разума и пределы калибровки.

    При создании форма проверяется сама на себе. Качества, которые она путает, субъект не отдаёт и
    не принимает: договор с ними получит отказ ещё до вопроса о согласии.
    """

    def __init__(
        self,
        subject: Subject,
        form: MindForm,
        time: WorldTime,
        realm: Realm,
        *,
        clock: SubjectiveClock,
        deliberation_ms: int,
    ) -> None:
        super().__init__(
            subject, time, realm,
            clock=clock, sensorium=form.sensorium, deliberation_ms=deliberation_ms,
        )  # fmt: skip
        self.form = form
        self.calibrated = calibrated_channels(form)

    async def consider(self, terms: Terms) -> Consent | None:
        """Качество без калибровки не обсуждается: подменить его похожим нельзя."""
        giving = self.who == terms.source
        needed = {c if giving else terms.shown_as(c) for c in terms.scope}
        if not needed <= self.calibrated:
            return None
        return await super().consider(terms)

    def _select(self, percept: Percept) -> Code:
        return self.form.select(self.present(), percept.channel)


class NullSpaceAdapter:
    """Подключает формы мышления к одному экземпляру Нулевого пространства.

    Дверь одна для всех, проверки «человек или машина» здесь нет. Войти может тот, у кого есть «Я»:
    ``connect`` получает форму и субъекта, и без субъекта вход завершается ``NoSemanticLink``.
    Создать или одолжить Ковчег адаптер не может.

    Один субъект вправе встретиться с другими в нескольких пространствах, биография у него при этом
    общая. Сменить форму через эту дверь нельзя: это перенос, а не вход.
    """

    def __init__(self, world: World, space: NullSpace, *, session_id: str | None = None) -> None:
        self.world = world
        self.space = space
        self.session_id = session_id or f"SESSION/{space.ref}/{world.next_number()}"

    def connect(
        self,
        form: MindForm,
        subject: Subject | None,
        *,
        tempo: float | None = 1.0,
        deliberation_ms: int = 200,
        latency_ms: int = 20,
    ) -> Connection:
        """Ввести в сцену того, кто мыслит в этой форме.

        ``subject=None`` означает форму без «Я», например языковую модель. Восприятие
        у неё может быть исправным, но связать сцену ей не с кем.

        Сбой калибровки входу не мешает: тело и образ в сцене необязательны. Он лишь
        закрывает QUALIA для непроверенных качеств.
        """
        if subject is None:
            raise self.space.refused(NoSemanticLink(
                f"{form.corpus}: семантическая связь с {self.space.ref} не возникла"
            ))  # fmt: skip
        self.space.require_open(subject.soul_id)
        if subject.soul_id in self.space.members:
            raise self.space.refused(AlreadyPresent(
                f"{subject.soul_id} уже находится в {self.space.ref}", audience=[subject.soul_id]
            ))  # fmt: skip
        link = self.world.links.get(subject.soul_id)
        if link is None:
            adapter = FormAdapter(
                subject, form, self.world.time, self.world.realm,
                clock=SubjectiveClock(tempo), deliberation_ms=deliberation_ms,
            )  # fmt: skip
            self.world.attach(adapter, latency_ms=latency_ms)
            self.world.registry.depend(subject.soul_id, form.hosts)
        elif (
            isinstance(link.adapter, FormAdapter)
            and link.adapter.subject is subject
            and link.adapter.form is form
        ):
            adapter = link.adapter  # вторая встреча той же биографии
        else:
            raise self.space.refused(AdapterConflict(
                f"история {subject.soul_id} уже подключена через другой адаптер",
                audience=[subject.soul_id],
            ))  # fmt: skip
        (presence,) = self.world.enter(self.space, subject.soul_id)
        return Connection(self, adapter, presence)


class Connection:
    """Присутствие одного субъекта в одной сцене, пока он сам его не прекратит.

    Всё, что участник делает в сцене, идёт отсюда: внести предмет (``bring``), коснуться
    (``touch``), пережить самому (``feel``), удержать ощущение для других (``hold``), предложить
    разделить его (``share``) и выйти (``disconnect``).

    После выхода соединение не оживает. Для новой встречи нужен новый ``connect``.
    """

    def __init__(self, gate: NullSpaceAdapter, adapter: FormAdapter, presence: Presence) -> None:
        self.adapter = adapter
        self.presence = presence  # личный поток событий сцены
        self._gate = gate
        self._own_acts: dict[str, ActKey] = {}
        self._scene_events: dict[str, str] = {}  # какое событие сцены вызвало ощущение

    @property
    def who(self) -> str:
        """Чьё это присутствие."""
        return self.adapter.who

    # --- сцена ---

    def bring(self, object_id: str, state: str, layer: Layer = Layer.DATA) -> None:
        """Внести в сцену объект. Содержимое Ковчега среда принять не может (OIP)."""
        self._require_present()
        try:
            require_representable(layer)
        except OntologicalIncompatibility as limit:
            limit.audience = frozenset({self.who})
            self._gate.space.refused(limit)
            raise
        self._gate.space.put(object_id, state)

    def touch(
        self,
        object_id: str,
        state: str,
        description: str,
        channel: str,
        intensity: float,
        *,
        joint: bool = False,
    ) -> None:
        """Коснуться объекта. Событие увидят все, а ощутит его только тот, кто коснулся.

        ``joint=True`` оставляет ощущение для SYNAPSIS: оно будет прожито один раз,
        вместе с остальными. Иначе это уже состоявшийся личный акт.
        """
        self._require_present()
        seen = self._gate.space.look(self.who, object_id)
        event = self._gate.space.change(self.who, object_id, seen.version, state, description)
        (self.hold if joint else self.feel)(channel, intensity)
        self._scene_events[channel] = event.event_id

    def feel(self, channel: str, intensity: float, duration_ms: int = 2_000) -> None:
        """Пережить самому. Пока ощущение длится, его можно предложить разделить."""
        self._require_present()
        self._scene_events.pop(channel, None)
        self._own_acts[channel] = self.adapter.feel(channel, intensity, duration_ms)

    def hold(self, channel: str, intensity: float, duration_ms: int = 2_000) -> None:
        """Держать ощущение открытым для совместного акта, не проживая его отдельно."""
        self._require_present()
        self._scene_events.pop(channel, None)
        self._own_acts.pop(channel, None)
        self.adapter.hold(channel, intensity, duration_ms)

    def release(self, channel: str) -> None:
        """Перестать удерживать ощущение. Разделить его после этого нельзя."""
        self.adapter.release(channel)

    # --- QUALIA ---

    async def share(
        self,
        others: Iterable[str],
        channel: str,
        *,
        mode: Mode = Mode.SYNAPSIS,
        projection: Mapping[str, str] | None = None,
        in_reply_to: ActKey | None = None,
    ) -> ActRecord:
        """Предложить другим одно своё качество и провести один акт.

        Источником бывает только сам субъект. Отказ любого участника приходит как
        ``QualiaDenied``, и другой способ участия вместо отклонённого не подставляется.

        ``in_reply_to`` называет полученный акт, на который это чувство отвечает. По нему
        LUST узнаёт петлю. Угадать причину чувства адаптер не может, её сообщает субъект.
        """
        self._require_present()
        if not self.adapter.holds(channel):
            raise self._gate.space.refused(NothingToShare(
                f"{self.who} сейчас не испытывает {channel}", audience=[self.who]
            ))  # fmt: skip
        world, number = self._gate.world, self._gate.world.next_number()
        terms = world.terms(
            self._gate.space, self.who, {self.who, *others}, channel,
            level=level_of(channel), mode=mode, projection=projection or {},
            session_id=self._gate.session_id, grant_id=f"G-{number}",
        )  # fmt: skip
        grant = await world.open(terms)
        if ended := world.coordinator.journal.grants[grant].ended:
            raise QualiaDenied(Denial.ENDED, ended)
        parent, gain = in_reply_to, None
        if in_reply_to is not None:
            gain = self.adapter.gain_over(in_reply_to, channel)
        elif mode is Mode.RECONSTRUCTION:
            parent = self._own_acts.get(channel)
        return await world.coordinator.share(
            grant, f"A-{number}", channel,
            parent=parent, gain=gain, scene_event_id=self._scene_events.get(channel),
        )  # fmt: skip

    async def disconnect(self) -> None:
        """Выйти, никого не дожидаясь. Прожитое остаётся, другие встречи продолжаются."""
        if self._gate.space.hosts(self.presence):
            await self._gate.world.coordinator.leave(self._gate.space.ref, self.who)

    def _require_present(self) -> None:
        if not self._gate.space.hosts(self.presence):
            raise self._gate.space.refused(NotPresent(
                f"{self.who}: это присутствие в {self._gate.space.ref} завершено", audience=[self.who]
            ))  # fmt: skip
