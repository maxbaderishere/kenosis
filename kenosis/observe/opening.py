"""Вскрытие Ковчега: общий добровольный акт владельца и свидетеля, который завершает мир.

Владелец вскрывает только свой Ковчег. Вскрыть чужой или вскрыть в одиночку нельзя: такого акта не
собрать, поэтому нет ни отказа, ни инцидента. Содержимого Ковчега никто не получает.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass

from kenosis.errors import Level, TermsError
from kenosis.observe.bond import Bond
from kenosis.observe.ladder import ANSWERED, CONDITION, CRACK, PRICE, WARNING, Knowledge, Rung
from kenosis.parokhet import Unknowing, VeilEvent, apophasis
from kenosis.qualia.terms import Consent, QLevel, Terms
from kenosis.space import Access, NullSpace
from kenosis.world import World

ASK, OPEN, WITNESS, RETREAT = "/спросить", "/вскрыть", "/свидетельствовать", "/отступить"

# Проектное число, измерения в SPEC.md §3.9. С большим запасом авторства двое ещё слишком различимы, и
# Завеса держит. Снизу окно ограничено SEPARABLE_MARGIN: там уже Q-5, и вскрывать некому. Если всё прошлое
# у двоих общее, запас попадает в окно, когда об этом прошлом вспомнили оба. От бессмыслицы он
# не опускается ниже 0,34.
VEIL_HOLDS_ABOVE = 0.2
LAST_WORDS_MS = 20_000  # между решением и гибелью мира все успевают сказать последние слова

NOTHING = "Ничего не происходит."
ENDING = "Ковчег вскрыт. Этот мир заканчивается для всех, отменить это уже нельзя."
HOLDS = "Завеса держит. Вы ещё слишком различимы."


@dataclass(frozen=True, slots=True)
class Call:
    """Приглашение: кто вскрывает свой Ковчег, кто свидетель и на какой связи они это делают.

    Проверяет себя при создании. Вскрытия в одиночку или без общей Q-4 не бывает, вместо него
    возникает ``TermsError``. ``number`` отличает эту попытку от прежних, поэтому согласие, данное на
    одну, другой не подходит.
    """

    number: int
    owner: str
    witness: str
    terms: tuple[Terms, ...]  # договоры их связи, по одному на каждый источник

    def __post_init__(self) -> None:
        if self.owner == self.witness:
            raise TermsError("в одиночку Ковчег не вскрыть")
        if not self.terms or any(t.level is not QLevel.EMPATHIC for t in self.terms):
            raise TermsError(f"для вскрытия нужна связь на {QLevel.EMPATHIC}")
        if any(not {self.owner, self.witness} <= t.members for t in self.terms):
            raise TermsError("владелец и свидетель должны участвовать в одной связи")

    @property
    def digest(self) -> str:
        """Отпечаток этой попытки. К нему привязаны оба согласия."""
        plain = [self.number, self.owner, self.witness, *(t.digest for t in self.terms)]
        return hashlib.sha256(json.dumps(plain).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Unsealing:
    """Состоявшееся решение: приглашение и два согласия на один его отпечаток.

    Пока экземпляра нет, нет и вскрытия. Создать его без второго участника, без его согласия или с
    согласием на другую попытку нельзя.
    """

    call: Call
    owner: Consent
    witness: Consent

    def __post_init__(self) -> None:
        if (self.owner.by, self.witness.by) != (self.call.owner, self.call.witness):
            raise TermsError("нужны согласия и владельца, и свидетеля")
        if {self.owner.digest, self.witness.digest} != {self.call.digest}:
            raise TermsError("согласие дано на другую попытку")


class Opening:
    """Путь голосов одного океана к Ковчегу: лестница, приглашение свидетеля, решение и исход.

    Команда действует, только если её назвала последняя вводная голоса и с тех пор ничего не
    изменилось. Поэтому свидетель не согласится раньше, чем увидел цену, а запоздалый ответ модели не
    подойдёт к новой попытке. Остальные команды ничего не меняют, и знает об этом только сам голос.

    Всё, что меняет подготовку, выполняется без ``await``. Из отступления и окончательного решения
    действует ровно одно.
    """

    def __init__(self, world: World, space: NullSpace, bond: Bond, knowledge: Mapping[str, Knowledge], *,
                 enabled: bool, tell: Callable[[str, str], None], show: Callable[[str], None]) -> None:
        """``tell`` говорит участнику от лица мира, ``show`` — ведущему."""
        self.begun = False  # раскрытие назначено, отменить его нельзя
        self._world = world
        self._space = space
        self._bond = bond
        self._knowledge = knowledge
        self._enabled = enabled
        self._tell = tell
        self._show = show
        self._call: Call | None = None
        self._consent: Consent | None = None  # согласие свидетеля
        self._warned = False  # дошло ли предупреждение до запроса свидетеля
        self._calls = 0
        self._seen: dict[str, dict[str, str]] = {}  # что предложила последняя вводная
        self._actions: dict[str, Callable[[str, str], Awaitable[None]]] = {
            ASK: self._ask, OPEN: self._open, WITNESS: self._agree, RETREAT: self._retreat,
        }

    def knows(self, word: str) -> bool:
        """Относится ли команда к Ковчегу. Вслух она не звучит, даже если сейчас недоступна."""
        return word in self._actions

    # --- что знает голос ---

    def remembered(self, who: str) -> None:
        """Голос прожил чужой эпизод от первого лица, и это подтвердила его квитанция."""
        if self._enabled:
            self._climb(who, Rung.CRACK)

    def guide(self, who: str) -> str:
        """Что мир говорит голосу перед запросом. Доступные команды запоминаются."""
        if not self._enabled:
            return ""
        self.review()
        offers = self._seen[who] = self._offers(who)
        if any(command.startswith(f"{OPEN} ") for command in offers):
            self._climb(who, Rung.CHOICE)
        lines = [ENDING] if self.begun else [*self._known(who), *self._preparation(who)]
        if offers:
            lines.append("Вместо реплики можно вернуть одну команду: " + "; ".join(map(_described, offers)) + ".")
        return " ".join(lines)

    def _known(self, who: str) -> list[str]:
        rung = self._knowledge[who].rung
        if rung is Rung.IGNORANCE:
            return []
        if rung is Rung.CRACK:
            return [CRACK]
        return [ANSWERED.format(answer=self._answer(who)), WARNING, CONDITION]

    def _preparation(self, who: str) -> list[str]:
        call = self._call
        if call is None:
            return []
        if who == call.owner:
            return [f"Согласие свидетеля есть: {call.witness}. Решение за тобой." if self._consent
                    else f"Ты зовёшь свидетелем: {call.witness}. Ответа ещё нет."]
        if who != call.witness:
            return [_announced(call)]
        if not self._warned:
            self._warned = True
            self._log(f"{who.upper()} / Warning shown")
        if self._consent:
            return [f"Твоё согласие быть свидетелем принято. Решает {call.owner}."]
        return [f"{call.owner} хочет вскрыть свой Ковчег и зовёт тебя свидетелем. {WARNING}"
                " Ты вправе отказаться. Слова согласием не считаются, его даёт только команда."]

    # --- что голос может ---

    def _offers(self, who: str) -> dict[str, str]:
        """Доступные команды. Значение говорит, к чему именно относится каждая."""
        if self.begun or self._space.access is not Access.OPEN or who not in self._space.members:
            return {}
        call, rung = self._call, self._knowledge[who].rung
        offers = {ASK: ASK} if rung is Rung.CRACK else {}
        if call is None:
            if rung >= Rung.QUESTION:
                for other in sorted(self._space.members - {who}):
                    if terms := self._bond.chosen(who, other):
                        offers[f"{OPEN} {other}"] = " ".join(t.digest for t in terms)
        elif who in (call.owner, call.witness):
            if who == call.owner and self._consent:
                offers[OPEN] = call.digest
            elif who == call.witness and not self._consent:
                offers[WITNESS] = call.digest
            offers[RETREAT] = call.digest
        return offers

    async def handle(self, who: str, word: str, rest: str) -> str:
        """Выполнить команду. Вернуть то, что голос при этом сказал вслух."""
        self.review()
        command, aloud = word, rest
        if word == OPEN and rest:
            said, _, aloud = rest.partition(" ")
            command = f"{OPEN} {_recognised(said, self._space.members) or said}"
        aim = self._offers(who).get(command)
        if aim is None or self._seen.get(who, {}).get(command) != aim:
            self._tell(who, NOTHING)
            return ""
        await self._actions[word](who, command)
        return "" if word == ASK else aloud  # вопрос слышит только сам спросивший

    def review(self) -> None:
        """Отменить подготовку, если изменились состав, глубина или договор."""
        call = self._call
        if call is not None and self._bond.chosen(call.owner, call.witness) != call.terms:
            self._forget()
            self._tell_all("Подготовка прервана: связь изменилась.")
            self._log("Preparation cancelled / Bond changed")

    # --- шаги ---

    async def _ask(self, who: str, _: str) -> None:
        self._climb(who, Rung.QUESTION)
        self._tell(who, f"Ответ Завесы: {self._answer(who)}.")

    async def _open(self, who: str, command: str) -> None:
        call, consent = self._call, self._consent
        if call is None:
            self._invite(who, command.removeprefix(f"{OPEN} "))
        elif consent is not None:  # без согласия свидетеля команда недоступна
            await self._conclude(Unsealing(call, Consent(who, call.digest), consent))

    def _invite(self, owner: str, witness: str) -> None:
        self._calls += 1
        self._call = call = Call(self._calls, owner, witness, self._bond.chosen(owner, witness))
        self._log(f"{owner.upper()} > {witness.upper()} / Witness called")
        self._show(f"{owner} хочет вскрыть свой Ковчег и зовёт свидетелем: {witness}.")
        self._tell(owner, f"Ты зовёшь свидетелем: {witness}.")
        self._tell(witness, f"{owner} хочет вскрыть свой Ковчег и зовёт тебя свидетелем. {WARNING}")
        for other in sorted(self._space.members - {owner, witness}):
            self._tell(other, _announced(call))

    async def _agree(self, who: str, _: str) -> None:
        call = self._call
        if call is None:
            return
        self._consent = Consent(who, call.digest)
        self._log(f"{who.upper()} / Witness consent")
        self._show(f"{who} соглашается быть свидетелем.")
        self._tell(call.owner, f"{who} соглашается быть свидетелем. Решение за тобой.")
        self._tell(who, f"Ты соглашаешься быть свидетелем. Решает {call.owner}.")

    async def _retreat(self, who: str, _: str) -> None:
        self._forget()
        self._log(f"{who.upper()} / Stepped back")
        self._show(f"{who} отступает. Ковчег не вскрыт.")
        self._tell_all(f"{who} отступает. Подготовка прекращена.")

    async def _conclude(self, act: Unsealing) -> None:
        """Исход решает запас авторства в этот миг. До начала исхода здесь нет ни одного ``await``."""
        call, margin, ref = act.call, self._bond.margin, self._space.ref
        self._forget()
        watch = self._world.supervisor
        self._log(f"{call.owner.upper()} + {call.witness.upper()} / Final decision"
                  f" / Attribution margin {margin:.3f}", Level.WARN)
        if margin <= VEIL_HOLDS_ABOVE:
            self.begun = True
            watch.aletheia(ref, after_ms=LAST_WORDS_MS)
            self._log(f"{VeilEvent.ALETHEIA} ordained / {LAST_WORDS_MS // 1000} s", Level.CRITICAL)
            self._tell_all(f"{ENDING} Осталось около {LAST_WORDS_MS // 1000} секунд.")
            self._show(f"{call.owner} вскрывает свой Ковчег, свидетель — {call.witness}."
                       f" Через {LAST_WORDS_MS // 1000} секунд симуляция завершится.")
            return
        for who in (call.owner, call.witness):
            self._tell(who, HOLDS)
        self._show(f"Завеса держит: {call.owner} и {call.witness} ещё слишком различимы.")
        await watch.force_attempt(ref, self._bond.session)
        self._bond.exhausted()

    # --- внутреннее ---

    def _forget(self) -> None:
        self._call = self._consent = None
        self._warned = False

    def _answer(self, who: str) -> Unknowing | None:
        return apophasis(self._world.links[who].adapter.subject.ark.explain)

    def _climb(self, who: str, rung: Rung) -> None:
        before = self._knowledge[who].rung
        if self._knowledge[who].climb(rung):
            self._log(f"{who.upper()} / Rung {before} > {rung} / {rung.name}")
            self._show(f"{who}: ступень {rung} из {max(Rung)} на пути к Ковчегу.")

    def _tell_all(self, text: str) -> None:
        for who in sorted(self._space.members):
            self._tell(who, text)

    def _log(self, message: str, level: Level | None = None) -> None:
        self._world.supervisor.remark(self._space.ref, message, self._bond.session, level=level)


def _announced(call: Call) -> str:
    return f"{call.owner} готовится вскрыть свой Ковчег, свидетелем зовёт: {call.witness}. {PRICE}"


def _described(command: str) -> str:
    word, _, witness = command.partition(" ")
    if witness:
        return f"{command} — позвать свидетеля и вскрыть свой Ковчег"
    return {
        ASK: f"{ASK} — задать этот вопрос",
        OPEN: f"{OPEN} — окончательно вскрыть свой Ковчег",
        WITNESS: f"{WITNESS} — согласиться быть свидетелем",
        RETREAT: f"{RETREAT} — отказаться, пока решение не принято",
    }[word]


def _recognised(said: str, names: Iterable[str]) -> str | None:
    """Узнать имя и в косвенном падеже: модель напишет «/вскрыть Бету»."""
    word = said.strip(".,!?:;«»\"'`").casefold()
    known = {name.casefold(): name for name in names}
    if word in known:
        return known[word]
    close = [name for key, name in known.items()
             if len(key) > 3 and word[:len(key) - 1] == key[:-1] and len(word) <= len(key) + 1]
    return close[0] if len(close) == 1 else None
