"""Глубина связи между голосами: предложение, согласие, общий акт, отзыв и Q-5.

Голос меняет связь командой вместо реплики. Договоры, допуск и доставку ведёт
координатор QUALIA, здесь только решения голосов и то, что они узнают о своём опыте.
На одной глубине у всех присутствующих по договору в каждую сторону.

Текст эпизода и мысли в журнал протокола не попадает. Q-5 никто не заказывает: его
обнаруживает KOINONIA, когда вклад участников в общую мысль перестаёт различаться.
"""

from __future__ import annotations

import asyncio
import re
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field

from kenosis.errors import Level, NullSpaceError, TermsError
from kenosis.null_journal import NullJournal
from kenosis.observe.depth import (
    MEANING, QUALITIES, bench, content, how_to_share, parse_level, quality_name,
)
from kenosis.observe.names import OWN, SOMEONE
from kenosis.observe.orders import parse
from kenosis.observe.thought import Experience, SharedThought
from kenosis.observe.unity import Think, Unity
from kenosis.personality import Recollection
from kenosis.qualia.incidents import Incident
from kenosis.qualia.journal import ActRecord
from kenosis.qualia.koinonia import SEPARABLE_MARGIN
from kenosis.qualia.terms import ActKey, Mode, QLevel, ReceiptStatus, Terms
from kenosis.space import NullSpace
from kenosis.world import World

MARK = "[QUALIA]"  # с пробелом и скобкой имя участника начаться не может, подделать строку нельзя
INTENSITY = 0.8
ACT_MS = 1_000
LIFETIME_MS = 3_600_000
MAX_ACTS = 1_000


@dataclass(frozen=True, slots=True)
class _Pact:
    """Одна глубина для всего состава: источник → его договор.

    У каждого участника свой договор, где источник он сам, поэтому делиться можно в обе стороны.
    ``by`` — кто предложил, ``agreed`` — кто уже согласился. Открываются договоры вместе.
    """

    level: QLevel
    by: str
    terms: Mapping[str, Terms]
    agreed: set[str] = field(default_factory=set)

    @property
    def members(self) -> frozenset[str]:
        """На кого рассчитана эта связь."""
        return frozenset(self.terms)


class Bond:
    """Связь голосов в одном океане: насколько глубоко они сейчас открыты друг другу.

    Глубину меняют сами голоса. Один предлагает уровень, связь открывается, когда согласились все, а
    выйти из неё каждый может сразу. Отказ прежнюю связь не обрывает.

    На Q-4 каждое продолжение входит в общую мысль. Когда авторство перестаёт различаться, модель
    ставит диагноз Q-5: имена у мыслей пропадают, новые акты останавливаются и открывается общий
    контекст (``Unity``). До конца этого океана глубина уже не согласуется.

    Ведущий может сменить потолок (``limit``) или поднять глубину без согласия (``impose``).
    Участники узнают, что согласия никто не давал.

    На Q-4, на которую согласились сами, двое могут вскрыть Ковчег (``Opening``). Если Завеса выдержала,
    сеанс закрыт, и новой связи в этом океане уже не будет.

    Новый океан начинает связь заново.
    """

    def __init__(
        self,
        world: World,
        space: NullSpace,
        memory: Mapping[str, deque[str]],
        experience: Mapping[str, Experience],
        *,
        log: NullJournal,
        changed: Callable[[], None],
        think: Think,
        remembered: Callable[[str], None] = lambda who: None,
    ) -> None:
        """``experience``: из чего голоса строят общую мысль. ``remembered``: кому сообщить, что участник
        прожил чужой эпизод.
        """
        self.session = log.session
        self._world = world
        self._space = space
        self._memory = memory
        self._experience = experience
        self._log = log
        self._changed = changed
        self._think = think
        self._remembered = remembered
        self._pact: _Pact | None = None
        self._offer: _Pact | None = None
        self._promised: set[tuple[str, str]] = set()  # кто согласился и на какой отпечаток
        self._thought: SharedThought | None = None
        self._unity: Unity | None = None
        self._actions: dict[str, Callable[[str, str], Awaitable[str]]] = {
            "/предложить": self._propose,
            "/согласен": self._agree,
            "/согласна": self._agree,
            "/отказ": self._decline,
            "/разделить": self._share,
            "/отозвать": self._withdraw,
            "/внутри": self._within,
            "/вместе": self._together,
            "/порознь": self._apart,
        }

    # --- состояние ---

    @property
    def ceiling(self) -> QLevel:
        """Глубже этого нынешняя сборка связь не откроет."""
        return self._world.coordinator.runtime.max_level

    @property
    def dissolved(self) -> bool:
        """Был ли в этом океане Q-5. Инцидент сеанса сам не снимается."""
        incidents = self._world.coordinator.journal.incidents
        return Incident.EGO_DISSOLUTION in incidents.get(self.session, ())

    @property
    def level(self) -> QLevel:
        """Глубина по журналу координатора: договор мог закрыться и без участия голосов."""
        if self._pact is None or not self._in_force(self._pact):
            return QLevel.SEMANTIC
        return QLevel.UNITY if self.dissolved else self._pact.level

    @property
    def strangers(self) -> frozenset[str]:
        """Кто вошёл после заключения договора. При них новые акты запрещены."""
        if self._pact is None or self.level is QLevel.SEMANTIC:
            return frozenset()
        return self._space.members - self._pact.members

    @property
    def closed(self) -> bool:
        """Завершён ли сеанс QUALIA. Новой связи в этом океане тогда уже не будет."""
        return self.session in self._world.coordinator.journal.ending

    @property
    def margin(self) -> float:
        """Запас авторства в общей мысли. Пока её нет, все различимы полностью."""
        return 1.0 if self._thought is None else self._thought.margin

    def chosen(self, *who: str) -> tuple[Terms, ...]:
        """Договоры действующей Q-4, на которую согласились все названные.

        Навязанные договоры сюда не входят, согласий у них нет. Пусто и тогда, когда изменился состав
        или авторство уже неразличимо.
        """
        pact = self._pact
        if (pact is None or self.level is not QLevel.EMPATHIC or pact.members != self._space.members
                or self.margin < SEPARABLE_MARGIN):
            return ()
        grants = self._world.coordinator.journal.grants
        terms = tuple(pact.terms.values())
        return terms if all(grants[t.key].consents.issuperset(who) for t in terms) else ()

    def promised(self, who: str, terms: Terms) -> bool:
        """Политика согласия голоса: он принимал ровно этот договор и не передумал."""
        return (who, terms.digest) in self._promised

    def _in_force(self, pact: _Pact) -> bool:
        coordinator = self._world.coordinator
        return all(
            coordinator.journal.grants[t.key].ended is None and coordinator.clock.now < t.valid_until
            for t in pact.terms.values()
        )

    @property
    def offer(self) -> str:
        """Предложение, которое ждёт ответа, одной строкой."""
        if self._offer is None:
            return ""
        waiting = ", ".join(sorted(self._offer.members - self._offer.agreed))
        return f"{self._offer.by} предлагает {self._offer.level}, ещё не ответили: {waiting}"

    def describe(self) -> str:
        """Состояние для ведущего."""
        parts = [f"Связь: {self.level} ({MEANING[self.level]}). Потолок: {self.ceiling}."]
        if self.offer:
            parts.append(f"{self.offer}.")
        if self.strangers:
            parts.append(f"Вне договора: {', '.join(sorted(self.strangers))}. Новые акты остановлены.")
        return " ".join(parts)

    def guide(self, who: str) -> str:
        """Что голос знает о связи и какие команды доступны ему прямо сейчас."""
        level, offer = self.level, self._offer
        lines = [f"Связь сейчас: {level} ({MEANING[level]}). Потолок: {self.ceiling}."]
        commands = []
        if level is QLevel.UNITY:
            lines.append("У мыслей и реплик больше нет автора. Новые общие акты остановлены.")
            if self._unity is not None and who in self._unity.members:
                lines.append(self._unity.guide(who))
                commands += self._unity.commands()
        elif self.strangers:
            lines.append(f"Вне договора: {', '.join(sorted(self.strangers))}. Общие акты"
                         " остановлены, пока все не согласятся заново.")
        elif level is not QLevel.SEMANTIC:
            commands.append(how_to_share(level))
        if offer is not None and who in offer.members - offer.agreed:
            lines.append(f"{offer.by} предлагает {offer.level} ({MEANING[offer.level]}) всем"
                         " присутствующим, в обе стороны. Ты вправе отказаться.")
            commands.append("/согласен или /отказ")
        elif offer is not None:
            lines.append(f"Предложение {offer.level} ждёт ответа остальных.")
        if self.dissolved and level is QLevel.SEMANTIC:
            lines.append("После Q-5 новых договоров в этом океане не заключают.")
        elif self.closed:
            lines.append("Новой связи в этом океане уже не будет.")
        elif not self.dissolved and self.ceiling is not QLevel.SEMANTIC and len(self._space.members) > 1:
            commands.append(f"/предложить Q-N (от Q-1 до {self.ceiling}) — сменить глубину, если согласятся все")
        if level is not QLevel.SEMANTIC or (offer is not None and offer.by == who):
            commands.append("/отозвать — сразу выйти из связи, оставшись в океане")
        if commands:
            lines.append("Вместо реплики можно вернуть одну команду: " + "; ".join(commands) + ".")
        return " ".join(lines)

    # --- голоса ---

    async def handle(self, who: str, reply: str) -> str:
        """Выполнить команду голоса. Вернуть то, что он при этом сказал вслух."""
        word, rest = parse(reply)
        action = self._actions.get(word)
        if action is None:
            return reply
        try:
            return await action(who, rest)
        except NullSpaceError as refusal:
            self._tell(who, f"Не получилось: {refusal}.")
            request = action.__name__.strip("_").upper()
            self._log.note(f"{who.upper()} / {request} refused / {refusal.code}", Level.WARN)
            return ""

    async def _propose(self, who: str, rest: str) -> str:
        raw, _, aloud = rest.partition(" ")
        level, previous = parse_level(raw), self._offer
        if previous is not None and previous.level is level:
            return await self._agree(who, aloud)  # встречное предложение того же — это согласие
        self._require_whole()
        if level is self.level and not self.strangers:
            raise TermsError(f"связь уже на {level}")
        offer = self._draft(level, who)
        for terms in offer.terms.values():
            self._world.coordinator.propose(terms)
        self._offer = offer
        if previous is not None:
            await self._close(previous, who, "новое предложение")
        self._tell_all(f"{who} предлагает {level} ({MEANING[level]}).")
        await self._sign(who, offer)
        return aloud

    async def _agree(self, who: str, aloud: str) -> str:
        offer = self._offer
        if offer is None:
            raise TermsError("предложения сейчас нет")
        if self._space.members != offer.members:
            self._offer = None
            await self._close(offer, offer.by, "состав изменился")
            raise TermsError("состав сцены изменился, нужно новое предложение")
        if who in offer.agreed:
            raise TermsError("твоё согласие уже есть, ждём остальных")
        await self._sign(who, offer)
        return aloud

    async def _decline(self, who: str, aloud: str) -> str:
        offer = self._offer
        if offer is None:
            raise TermsError("предложения сейчас нет")
        self._offer = None
        await self._close(offer, who, "отказ")
        self._tell_all(f"{who} отказывается от {offer.level}. Связь остаётся на {self.level}.")
        return aloud

    async def _withdraw(self, who: str, aloud: str) -> str:
        offer, pact = self._offer, self._pact
        own = offer if offer is not None and offer.by == who else None
        live = pact if pact is not None and self.level is not QLevel.SEMANTIC else None
        if own is None and live is None:
            raise TermsError("отзывать нечего")
        if own is not None:
            self._offer = None
            await self._close(own, who, "отзыв")
            self._tell_all(f"{who} снимает предложение {own.level}.")
        if live is not None:
            await self._close(live, who, "отзыв")
            self._tell_all(f"{who} выходит из связи. Теперь {self.level}. Прожитое остаётся прожитым.")
        self._changed()
        return aloud

    async def departed(self, who: str, before: QLevel) -> None:
        """Участник ушёл из океана. Его договоры координатор уже закрыл, остаётся сказать остальным.

        ``before``: глубина, которая была до ухода.
        """
        offer, pact = self._offer, self._pact
        if offer is not None and who in offer.members:
            self._offer = None
            await self._close(offer, who, "состав изменился")
            self._tell_all(f"Предложение {offer.level} снято: {who} больше не в океане.")
        if pact is not None and who in pact.members:
            await self._close(pact, who, "состав изменился")
            if before is not self.level:
                self._tell_all(f"{who} больше не в океане, связь теперь {self.level}."
                               " Прожитое остаётся прожитым.")
        self._changed()

    async def _share(self, who: str, what: str) -> str:
        """Разделить со всеми одно качество, эпизод или продолжение мысли."""
        pact = self._pact
        if pact is None or self.level is QLevel.SEMANTIC:
            raise TermsError("связь на Q-0, сначала нужен общий договор")
        if who not in pact.members:
            raise TermsError("ты не участник этого договора")
        channel, text = content(pact.level, what)
        adapter = self._world.links[who].adapter
        adapter.hold(channel, INTENSITY, ACT_MS)
        try:
            record = await self._world.coordinator.share(
                pact.terms[who].key, f"A-{self._world.next_number()}", channel
            )
        finally:
            adapter.release(channel)
        self._told_what_was_lived(pact.level, who, text, record)
        if self._thought is not None and self._pact is pact:
            if self._unity is not None:
                self._unity.recall(text)  # акт начался до Q-5, а закончился после
            else:
                await self._continue_thought(self._thought, who, text)
        return ""

    # --- общий контекст Q-5 ---

    async def _within(self, who: str, what: str) -> str:
        self._common_context(who).within(who, what)
        return ""

    async def _together(self, who: str, what: str) -> str:
        await self._common_context(who).together(who, what)
        return ""

    async def _apart(self, who: str, aloud: str) -> str:
        self._common_context(who).apart()
        return aloud

    def _common_context(self, who: str) -> Unity:
        if self._unity is None or self.level is not QLevel.UNITY:
            raise TermsError("общий контекст бывает только на Q-5")
        if who not in self._unity.members:
            raise TermsError("ты не участник этого общего контекста")
        return self._unity

    # --- ведущий ---

    async def limit(self, level: QLevel) -> None:
        """Сменить потолок. Согласий это не создаёт, а более глубокую связь закрывает."""
        runtime, before, ceiling = bench(level), self.level, self.ceiling
        await self._world.limit_depth(runtime)
        if self._offer is not None and not self._in_force(self._offer):
            self._offer = None
        if self.level is not before:
            self._tell_all(f"Среда больше не поддерживает {before}. Связь теперь {self.level}.")
        elif self.ceiling is not ceiling:  # промолчавший голос ждёт события и сам о потолке не узнал бы
            self._tell_all(f"Потолок связи изменён извне: {self.ceiling}.")
        self._changed()

    async def impose(self, level: QLevel) -> None:
        """Поднять глубину без согласия. В журнале это вмешательство, а не договорённость."""
        if level is QLevel.SEMANTIC:
            raise TermsError("связь разрывает /уровень Q-0")
        self._require_whole()
        target = min(level, QLevel.EMPATHIC)
        if self.level is not target or self.strangers:
            pact = self._draft(target, "")
            for terms in pact.terms.values():
                self._world.coordinator.impose(terms)
            offer, self._offer = self._offer, None
            if offer is not None:
                await self._close(offer, offer.by, "вмешательство ведущего")
            await self._replace(pact)
            self._tell_all(f"Глубина связи изменена извне: {target} ({MEANING[target]})."
                           " Согласия никто не давал. Выйти из связи можно сразу: /отозвать.")
            self._changed()
        elif level is not QLevel.UNITY:
            raise TermsError(f"связь уже на {level}")
        if level is QLevel.UNITY and self._thought is not None:
            await self._overwhelm(self._thought)

    def exhausted(self) -> None:
        """Завеса выдержала вскрытие, и сеанс закрыт. Говорить можно, связаться заново нельзя."""
        self._offer = None
        self._promised.clear()
        self._tell_all(f"Связь закрыта, теперь {self.level}. Новой связи в этом океане уже не будет."
                       " Прожитое остаётся прожитым.")
        self._changed()

    # --- договоры ---

    def _require_whole(self) -> None:
        if self.closed:
            raise TermsError("новой связи в этом океане уже не будет")
        if self.dissolved:
            raise TermsError("после Q-5 новых договоров в этом океане не заключают")

    def _draft(self, level: QLevel, by: str) -> _Pact:
        members = self._space.members
        channels = QUALITIES.get(level, {"": ""})  # Q-0 и Q-5 отклонит сам договор
        now = self._world.coordinator.clock.now
        return _Pact(level, by, {
            who: Terms(
                space=self._space.ref, session_id=self.session,
                grant_id=f"G-{self._world.next_number()}", revision=1,
                mode=Mode.SYNAPSIS, level=level, source=who, members=members, scene_members=members,
                scope=frozenset(channels.values()), clock_epoch=self._world.coordinator.clock.epoch,
                valid_from=now, valid_until=now + LIFETIME_MS, max_acts=MAX_ACTS,
            )
            for who in sorted(members)
        })  # fmt: skip

    async def _sign(self, who: str, pact: _Pact) -> None:
        """Записать согласие голоса на каждый договор. Даёт его собственный адаптер.

        Открывает связь тот, чьё согласие записано последним, кем бы он ни был.
        """
        self._promised |= {(who, terms.digest) for terms in pact.terms.values()}
        adapter = self._world.links[who].adapter
        consents = await asyncio.gather(*(adapter.consider(t) for t in pact.terms.values()))
        for terms, consent in zip(pact.terms.values(), consents, strict=True):
            if consent is None:
                raise TermsError("согласие не подтверждено")
            self._world.coordinator.accept(terms.key, consent)
        pact.agreed.add(who)
        if self._offer is pact and pact.agreed == pact.members:
            self._offer = None
            await self._open(pact)

    async def _open(self, pact: _Pact) -> None:
        coordinator = self._world.coordinator
        for terms in pact.terms.values():
            accuracy = await coordinator.calibrate(terms.key)
            if coordinator.journal.grants[terms.key].ended is not None:
                await self._close(pact, pact.by, "калибровка")
                self._tell_all(f"{pact.level} не открыт: участники плохо различают переданное"
                               f" ({accuracy:.0%}). Связь остаётся на {self.level}.")
                return
        await self._replace(pact)
        self._tell_all(f"Согласились все. Связь теперь {pact.level} ({MEANING[pact.level]}).")
        self._changed()

    async def _replace(self, pact: _Pact) -> None:
        """Прежняя связь закрывается только теперь, поэтому отказ её не обрывал."""
        previous, self._pact = self._pact, pact
        self._thought = None
        if pact.level is QLevel.EMPATHIC:
            self._thought = SharedThought(
                {who: self._experience[who] for who in pact.members}, self._world.time)
        if previous is not None:
            await self._close(previous, min(previous.members), "другая глубина")

    async def _close(self, pact: _Pact, by: str, reason: str) -> None:
        self._promised -= {(who, t.digest) for who in pact.members for t in pact.terms.values()}
        coordinator = self._world.coordinator
        await asyncio.gather(*(
            coordinator.revoke(terms.key, by, reason) for terms in pact.terms.values()
            if coordinator.journal.grants[terms.key].ended is None
        ))  # fmt: skip

    # --- прожитое ---

    def _told_what_was_lived(self, level: QLevel, who: str, text: str, record: ActRecord) -> None:
        """Рассказать каждому только о том, что подтвердила его собственная квитанция.

        В журнал идут квитанции и исход, само пережитое остаётся у голосов.
        """
        self._log.finished(record)
        lived = {w for w in record.act.participants if record.status_of(w) is ReceiptStatus.APPLIED}
        felt = {w: self._recognised(w, record.act.key) for w in sorted(lived)}
        for name, quality in felt.items():
            if level is QLevel.MNEMONIC:
                self._experience[name].live(Recollection(str(record.act.key), text))
            if level is QLevel.EMPATHIC:
                # Акт мог начаться до Q-5, а закончиться после: автора тогда уже не назвать.
                author = SOMEONE if self.dissolved else who
                mine = self._world.links[name].adapter.subject.ark.was_me(record.act.key)
                self._tell(name, f"Общая мысль, продолжает {author}{OWN if mine else ''}: «{text}»")
            elif name == who:
                self._tell(name, f"Ты делишься: {text}. Вместе с тобой это переживают:"
                                 f" {', '.join(sorted(lived - {who})) or 'никто'}.")
            elif level is QLevel.MNEMONIC:
                self._tell(name, f"Эпизод, прожитый тобой от первого лица: «{text}»."
                                 f" Владелец этого прошлого — {who}, не ты.")
                self._remembered(name)
            else:
                self._tell(name, f"Ты чувствуешь от первого лица: {quality}. Источник — {who}."
                                 " Причина тебе не передана.")

    def _recognised(self, who: str, act: ActKey) -> str:
        biography = self._world.links[who].adapter.subject.biography
        memory = next(m for m in reversed(biography) if m.act == act)
        return f"{quality_name(memory.recognised)}, сила {memory.intensity:.1f}"

    # --- общая мысль ---

    async def _continue_thought(self, thought: SharedThought, who: str, text: str) -> None:
        close = await thought.extend(who, text)
        self._log.note(f"Shared thought / Closeness {close:.0%} / Attribution margin {thought.margin:.3f}"
                       f" / Threshold {SEPARABLE_MARGIN}")
        self._diagnose(thought)

    async def _overwhelm(self, thought: SharedThought) -> None:
        await thought.overwhelm()
        self._diagnose(thought)
        if not self.dissolved:
            self._log.note("Attribution separable / Q-5 not detected")

    def _diagnose(self, thought: SharedThought) -> None:
        if thought.separable or self.dissolved:
            return
        # Порядок признаков из §13.3: сначала Q-4 и авторство, затем диагноз.
        self._log.note("Q-4 unstable / Attribution DEGRADED", Level.WARN)
        self._log.note("Identity isolation FAILED", Level.ERROR)
        self._world.coordinator.report(self.session, Incident.EGO_DISSOLUTION)
        self._log.note("Q-5 detected / New acts blocked", Level.ERROR)
        for lines in self._memory.values():
            # Имена пропадают, а то, что узнал собственный Ковчег, остаётся.
            blurred = [re.sub(rf"^({re.escape(MARK)} Общая мысль, продолжает) [^:(]+?(?=:| \()",
                              rf"\1 {SOMEONE}", line) for line in lines]
            lines.clear()
            lines.extend(blurred)
        if self._pact is not None:
            self._unity = Unity(self._world, self._space, self._pact.members, thought.texts,
                                log=self._log, tell=self._tell, think=self._think,
                                holds=lambda: self.level is QLevel.UNITY)
        self._tell_all("Q-5. Уже нельзя надёжно сказать, кто продолжает мысль. Новые общие акты"
                       " остановлены. Открылся общий контекст. Выйти из связи может каждый: /отозвать.")
        self._changed()

    # --- вывод ---

    def _tell(self, who: str, text: str) -> None:
        self._memory[who].append(f"{MARK} {text}")

    def _tell_all(self, text: str) -> None:
        for who in self._space.members:
            self._tell(who, text)
