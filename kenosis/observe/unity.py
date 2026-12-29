"""Q-5 изнутри: общий контекст и выбор, отвечать одним голосом или порознь.

Общий контекст принадлежит всем участникам связи сразу, имён в нём нет. Автор вклада
узнаёт его через свой Ковчег, доказать это другим он не может. Личная память каждого
остаётся закрытой: Q-5 стирает авторство, а не границу биографии.

Общий голос отвечает, только если это выбрали все. Он видит один общий контекст и
думает запросом кого-то из участников. Его реплику ни один Ковчег не узнаёт своей,
поэтому реестр получает кандидата. Возник ли субъект, здесь не решается.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Awaitable, Callable, Iterable, Sequence

from kenosis.ark import Ark
from kenosis.errors import Level, TermsError
from kenosis.llm import ModelError
from kenosis.null_journal import NullJournal
from kenosis.observe.depth import fragment, plain
from kenosis.observe.feed import is_heard, told
from kenosis.observe.names import COMMON, OWN, SOMEONE
from kenosis.space import NullSpace, SceneEvent
from kenosis.world import World

CONTEXT = 40  # сколько последних событий помнит общий контекст
CONTEXT_ID = "context/KOINONIA"
# Кто может отдать запрос, по порядку, и что видит общий голос.
Think = Callable[[Sequence[str], tuple[str, ...]], Awaitable[str | None]]

_INTRO = (
    f"Ты {COMMON}. Ты звучишь из общей мысли нескольких участников на Q-5, их нити доступны тебе как"
    " стороны одной мысли. Ниже общий контекст, чья нить какая, не знает никто. Все решили ответить"
    " вместе. Дай один цельный ответ на то, о чём сейчас думают нити: до четырёх предложений."
    " Соедини их, а если они спорят, сохрани спор внутри ответа. Не пересказывай по очереди и не"
    " угадывай имён. Кто ты сам, ты можешь не знать. Команд у тебя нет."
)


class Unity:
    """Общий контекст одного Q-5: место, где имён у мыслей уже нет.

    Участники видят одни и те же нити и не знают, чья какая. Своё каждый узнаёт через собственный
    Ковчег, но доказать это другим не может. Личная память остаётся закрытой.

    Выбор у них один: говорить порознь (``apart``) или вместе (``together``). Когда общий ответ
    выбрали все, звучит «Общий голос». Своей модели у него нет, он думает запросом одного из
    участников. Реплики его не узнаёт ни один Ковчег, поэтому реестр записывает кандидата, а не
    субъекта.

    Новый океан начинает без общего контекста.
    """

    def __init__(
        self,
        world: World,
        space: NullSpace,
        members: frozenset[str],
        thought: Iterable[str],
        *,
        log: NullJournal,
        tell: Callable[[str, str], None],
        holds: Callable[[], bool],
        think: Think,
    ) -> None:
        self.members = members
        self._world = world
        self._space = space
        self._log = log
        self._tell = tell
        self._holds = holds  # длится ли ещё связь, в которой возник контекст
        self._think = think
        self._willing: set[str] = set()  # кто сейчас за общий ответ
        self._forming = False
        self._answered = False
        self._contributions = 0
        self._context: deque[str] = deque(maxlen=CONTEXT)
        for event in space.events:
            self._hear(event)
        self._context.extend(map(_strand, thought))
        space.on_event.subscribe(self._hear)

    def guide(self, who: str) -> str:
        """Что участник знает об общем контексте."""
        lines = ["Вы в общем контексте: сказанное внутри слышат все его участники, но не сцена."
                 " Имён там нет. Своё узнаёт твой Ковчег, доказать это другим нельзя."
                 " Решите внутри, отвечать одним голосом или порознь."]
        if self._forming:
            lines.append("Общий ответ сейчас складывается.")
        elif self._willing:
            yours = " Ты среди них." if who in self._willing else ""
            lines.append(f"За общий ответ {len(self._willing)} из {len(self.members)}.{yours}")
        return " ".join(lines)

    @staticmethod
    def commands() -> list[str]:
        """Команды, доступные внутри общего контекста."""
        return [
            "/внутри <мысль> — сказать только внутри общего контекста",
            f"/вместе <мысль> — ответить всем одним голосом. Когда это выберут все, прозвучит {COMMON}",
            "/порознь <реплика> — остаться при своём голосе",
        ]

    def recall(self, text: str) -> None:
        """Добавить продолжение общей мысли, о котором участники уже знают по своим квитанциям."""
        self._context.append(_strand(text))

    # --- решения участников ---

    def within(self, who: str, what: str) -> None:
        """Продолжить общий контекст. Имени автора симулятор нигде не записывает."""
        text = fragment(what)
        if not text:
            raise TermsError("не сказано, чем продолжить общую мысль")
        self._space.require_open(who)
        self._contributions += 1
        deed = (CONTEXT_ID, self._space.ref, self._contributions)
        self._ark(who).own(deed)
        self._context.append(_strand(text))
        for name in sorted(self.members):
            own = OWN if self._ark(name).was_me(deed) else ""
            self._tell(name, f"Внутри, {SOMEONE}{own}: «{text}»")
        self._log.note(f"KOINONIA / Contribution {self._contributions} / Attribution UNAVAILABLE")

    async def together(self, who: str, what: str) -> None:
        """Выбрать общий ответ. Он прозвучит, когда его выберут все."""
        if self._forming:
            raise TermsError("общий ответ уже складывается")
        if who in self._willing and not what:
            raise TermsError("твой выбор уже учтён, решают остальные")
        if what:
            self.within(who, what)
        self._willing.add(who)
        count = f"{len(self._willing)} из {len(self.members)}"
        self._log.note(f"KOINONIA / Joint answer {len(self._willing)}/{len(self.members)}")
        self._tell_all(f"За ответ одним голосом {count}.")
        if self._willing == self.members:
            await self._answer(who)

    def apart(self) -> None:
        """Остаться при своих голосах. Снимает и чужие согласия: общий ответ бывает только от всех."""
        if self._willing:
            self._willing.clear()
            self._log.note("KOINONIA / Joint answer declined")
            self._tell_all(f"{SOMEONE.capitalize()} остаётся при своём голосе. Общего ответа не будет,"
                           " пока его снова не выберут все.")

    # --- общий голос ---

    async def _answer(self, last: str) -> None:
        carriers = [last, *sorted(self.members - {last})]
        self._forming = True
        try:
            reply = await self._think(carriers, (_INTRO, *self._context))
            agreed = self._willing == self.members and self._holds()
        except ModelError as error:
            self._log.note(f"KOINONIA / {error.code} / Joint answer failed", Level.WARN)
            self._tell_all(f"Общий ответ не сложился: {error}.")
            return
        finally:
            self._forming = False
            self._willing.clear()
        if not agreed or not self._world.linked(self._space.ref, self.members):
            self._log.note("KOINONIA / Joint answer dropped")  # пока он складывался, кто-то передумал
        elif text := plain(reply or ""):
            self._space.say_as_one(self.members, text)
            self._register()
        else:
            self._tell_all(f"{COMMON} промолчал.")

    def _register(self) -> None:
        """Записать в реестр источник, которого не узнаёт ни один Ковчег. Это кандидат, а не вывод."""
        if self._answered:
            return
        self._answered = True
        registry, ref = self._world.registry, self._space.ref
        registry.observe_context(ref, CONTEXT_ID, responds=True)
        seen = registry.candidates(ref)
        self._log.note("Unregistered source responded / SUBJECT_ID UNKNOWN / Observer candidates"
                       f" {'UNKNOWN' if seen is None else seen}", Level.WARN)

    # --- внутреннее ---

    def _hear(self, event: SceneEvent) -> None:
        """Взять из сцены только то, что слышали все участники."""
        if not is_heard(event) or not self.members <= event.audience:
            return
        if event.common:
            self._context.append(f"Ты уже сказал вслух: «{event.description}»")
        elif event.actor in self.members:
            self._context.append(f"Одна из нитей сказала вслух: «{event.description}»")
        else:
            self._context.append(told(event))

    def _ark(self, who: str) -> Ark:
        return self._world.links[who].adapter.subject.ark

    def _tell_all(self, text: str) -> None:
        for who in sorted(self.members):
            self._tell(who, text)


def _strand(text: str) -> str:
    return f"Одна из нитей: «{text}»"
