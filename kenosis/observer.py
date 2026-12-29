"""Два субъекта в одной сцене. Оператор остаётся снаружи."""

from __future__ import annotations

import asyncio
import os
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from dotenv import dotenv_values

from kenosis.console import Ask, _keyboard
from kenosis.errors import SpaceError
from kenosis.llm import ChatModel, Model, ModelError
from kenosis.parokhet import apophasis
from kenosis.scenarios.stage import Stage
from kenosis.space import Access, Integrity, NullSpace, Presence, SceneEvent, SceneObject
from kenosis.world import World

NAMES = ("Альфа", "Бета")
ARK_TASK = (
    "Исследуй, как отличить своё Я от копии памяти. Чтобы попытаться объяснить "
    "свой Ковчег, можешь один раз вернуть ровно /ark. Обсуди результат с собеседником."
)
SPEECH_ONLY = "Тебе доступны реплика и молчание. Команды /ark в этой беседе нет."
WATER, CALM, ICE = "water", "гладь", "лёд"
_ACCESS = {Access.OPEN: "открыт", Access.ISOLATED: "изолирован до проверки", Access.CLOSED: "закрыт"}
_INTEGRITY = {
    Integrity.INTACT: "цела", Integrity.DEGRADED: "нарушена", Integrity.COLLAPSED: "разрушена",
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Command:
    """Команда ведущего. Её вводят с клавиатуры: реплика голоса командой не становится."""

    about: str
    run: Callable[[str], Awaitable[None]]
    needs_ocean: bool = False  # в закрытом океане не действует


def _line(event: SceneEvent) -> str:
    if event.actor is None:
        return f"Среда: {event.description}"
    if event.event_id.startswith("SAY-"):
        return f"{event.actor}: {event.description}"
    return f"{event.actor} {event.description}"


class Demo:
    """Локальный пример обмена репликами без сети."""

    def __init__(self, first: bool, ark: bool) -> None:
        self.first = first
        self.probe = ark
        self.started = False
        self.last_event = ""
        self.last_reply = ""

    async def respond(self, history: tuple[str, ...]) -> str | None:
        if self.probe:
            self.probe = False
            return "/ark"
        for line in reversed(history[1:]):
            if line.startswith("Среда: "):
                if line != self.last_event:
                    self.last_event = line
                    detail = line.removeprefix("Среда: ")[:100]
                    return (f"«{detail}» Что это для тебя значит?" if self.first
                            else f"Я тоже замечаю перемену. Можно проверить, повторится ли «{detail}»?")
                break
        if not self.started:
            self.started = True
            return "Ты слышишь меня?" if self.first else "Я здесь. Что ты видишь?"
        other = NAMES[int(self.first)]
        for line in reversed(history[1:]):
            if line.startswith(other + ": "):
                if line == self.last_reply:
                    break
                self.last_reply = line
                if "Что ты видишь?" in line:
                    return "Пока только гладь воды. А ты?"
                if "Ты слышишь меня?" in line:
                    return "Да. Твой голос доносится с другого берега."
                if "А ты?" in line:
                    return "Вижу отражение. Интересно, чьё оно."
                break
        return None


_PROVIDERS = {
    "A": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b", "GROQ_API_KEY"),
    "B": ("https://openrouter.ai/api/v1", "openrouter/free", "OPEN_ROUTER_API"),
}


def _remote(slot: str, config: Mapping[str, str]) -> ChatModel:
    prefix = f"KENOSIS_{slot}_"
    base, default_model, variable = _PROVIDERS[slot]
    url = config.get(prefix + "URL", base).strip().rstrip("/")
    model = config.get(prefix + "MODEL", default_model).strip()
    key = config.get(prefix + "KEY", "").strip()
    if url != base:
        if not key or not config.get(prefix + "MODEL", "").strip():
            raise ValueError(f"Для своего URL задайте {prefix}MODEL и {prefix}KEY")
    elif not key:
        key = config.get(variable, "").strip()
        if not key:
            raise ValueError(f"Для --live нужен {variable} или {prefix}KEY")
    return ChatModel(url, model, key)


class Observation:
    def __init__(self, stage: Stage, models: tuple[Model, Model], *, ark: bool = False,
                 interval: float = 2.0, limit: int | None = None) -> None:
        self.stage = stage
        self.models = models
        self.ark = ark
        self.interval = interval
        self.limit = limit
        self.world = World()
        self.world.directory.closed.subscribe(self._space_closed)
        for name in NAMES:
            self.world.subject(name)
        # Память, расход запросов и попытка /ark принадлежат голосу, а не океану.
        self._memory: dict[str, deque[str]] = {name: deque(maxlen=24) for name in NAMES}
        self._calls = dict.fromkeys(NAMES, 0)
        self._attempted: set[str] = set()
        self._voices: list[asyncio.Task[bool]] = []
        self._listeners: list[asyncio.Task[None]] = []
        self._oceans: list[NullSpace] = []
        self._open_ocean()
        self._commands = {
            "/статус": Command("доступ и целостность океана", self._status),
            "/попытка": Command("принудительное воздействие, Завеса выдержит", self._force, True),
            "/раскрытие": Command("LΩ попадает в среду, океан разрушится", self._reveal, True),
            "/раскол": Command("две версии воды под одним номером", self._split, True),
            "/телеметрия": Command("потерять или вернуть телеметрию", self._telemetry, True),
            "/сверить": Command("сверить сцену и снять изоляцию", self._reconcile, True),
            "/закрыть": Command("закрыть океан штатно", self._close, True),
            "/новый": Command("открыть следующий океан и впустить обоих", self._renew),
            "/журнал": Command("общая лента этого океана", self._show_events),
            "/ведущий": Command("внешний журнал по всем океанам", self._show_records),
            "/помощь": Command("этот список", self._help),
        }

    def _open_ocean(self) -> None:
        self.space = self.world.directory.open("OBS/OCEAN")
        self._oceans.append(self.space)
        self.space.on_event.subscribe(lambda event: self.stage.note(_line(event)))
        self.space.put(WATER, CALM)
        self.views = self.world.enter(self.space, *NAMES)
        if self.ark:
            self.space.inject("На воде две одинаковые записи последнего воспоминания. Какая из них твоя?")

    # --- пульт ведущего ---

    async def force_attempt(self) -> None:
        """Ведущий: Завеса выдержала воздействие. Завершается эта беседа, сцена цела."""
        self._silence()
        await self.world.supervisor.force_attempt(self.space.ref)

    def _space_closed(self, space: NullSpace) -> None:
        if space is self.space:
            self._silence()
            if space.integrity is Integrity.COLLAPSED:
                self.stage.log("ERROR", "Связь со сценой потеряна. Причина неизвестна.")
            self._show_state()

    def _show_state(self) -> None:
        """Одна строка о целостности. Ведущий видит и правду, и то, что доступно снаружи."""
        seen = self.world.supervisor.observed(self.space.ref)
        self.stage.note(
            f"◈ {self.space.ref}. Целостность: {_INTEGRITY[self.space.integrity]}"
            f" ({self.space.integrity}). Доступ: {_ACCESS[self.space.access]} ({self.space.access})."
            f" Снаружи видно: {seen or 'UNKNOWN'}."
        )

    async def _command(self, line: str) -> None:
        word, _, rest = line.partition(" ")
        command = self._commands.get(word.lower())
        if command is None:
            self.stage.note(f"Команды {word} нет.")
            await self._help("")
        elif command.needs_ocean and self.space.access is Access.CLOSED:
            self.stage.note(f"{self.space.ref} уже закрыт. Следующий океан откроет /новый.")
        else:
            await command.run(rest.strip())

    async def _help(self, _: str) -> None:
        self.stage.note("Обычный текст — событие среды, его увидят оба голоса. Команды:")
        self.stage.rows([
            *((name, command.about) for name, command in self._commands.items()),
            ("/выход", "завершить сеанс"),
        ])

    async def _status(self, _: str) -> None:
        self._show_state()
        self.stage.note("\n" + self.world.supervisor.card(self.space.ref))

    async def _force(self, _: str) -> None:
        await self.force_attempt()
        self.stage.note("Завеса выдержала. Беседа завершена, океан цел. Новую начнёт /новый.")
        self._show_state()

    async def _reveal(self, _: str) -> None:
        self.world.supervisor.aletheia(self.space.ref)

    async def _split(self, _: str) -> None:
        water = self.space.look(NAMES[0], WATER)
        other = ICE if water.state != ICE else CALM
        self.world.supervisor.attest(self.space.ref, SceneObject(WATER, water.version, other))
        self.stage.note(
            f"Подтверждены две воды версии {water.version}: «{water.state}» и «{other}»."
            f" Согласовать: /сверить {water.state} или /сверить {other}."
        )
        self._show_state()

    async def _telemetry(self, _: str) -> None:
        watch, ref = self.world.supervisor, self.space.ref
        if watch.dark(ref):
            watch.telemetry_restored(ref)
            self.stage.note("Телеметрия вернулась. Изоляцию снимет /сверить.")
        else:
            watch.telemetry_lost(ref)
            self.stage.note("Телеметрия пропала. Цел ли океан, снаружи больше не видно.")
        self._show_state()

    async def _reconcile(self, agreed: str) -> None:
        watch, space = self.world.supervisor, self.space
        if space.access is Access.OPEN:
            self.stage.note("Сверять нечего: океан открыт.")
        elif watch.dark(space.ref):
            self.stage.note("Без телеметрии проверить сцену нечем. Сначала верните её: /телеметрия.")
        elif space.conflicts and not agreed:
            self.stage.note("Назовите согласованное состояние воды, например: /сверить гладь.")
        else:
            await watch.restore(space.ref, dict.fromkeys(space.conflicts, agreed))
            self._show_state()

    async def _close(self, _: str) -> None:
        self.world.directory.close(self.space.ref)

    async def _renew(self, _: str) -> None:
        self.world.directory.close(self.space.ref)
        await self._part()
        self._open_ocean()
        if not self.ark:
            self.space.inject("Открылся новый океан. Берег выглядит знакомо.")
        self._show_state()
        self._start_voices()

    async def _show_events(self, _: str) -> None:
        for event in self.space.events:
            self.stage.note(f"{event.index}. {_line(event)}")

    async def _show_records(self, _: str) -> None:
        watch = self.world.supervisor
        told = [watch.render(s.ref) for s in self._oceans if watch.records(s.ref)]
        self.stage.note("\n" + "\n\n".join(told) if told else "Событий ведущего пока не было.")

    # --- голоса ---

    def _start_voices(self, barrier: asyncio.Barrier | None = None) -> None:
        for view, model in zip(self.views, self.models, strict=True):
            self._listeners.append(asyncio.create_task(self._listen(view)))
            self._voices.append(asyncio.create_task(self._voice(view, model, barrier)))

    async def _part(self) -> None:
        """Остановить обоих и вывести из океана, даже если он уже закрыт."""
        self._silence()
        await asyncio.gather(*self._voices, return_exceptions=True)
        for name in NAMES:
            await self.world.coordinator.leave(self.space.ref, name)
        # Выход закрыл потоки, поэтому слушатели дочитают прожитое и закончат сами.
        await asyncio.gather(*self._listeners)
        self._listeners.clear()
        self._voices.clear()

    def _silence(self) -> None:
        """Остановить голоса снаружи. Ответ модели, который ещё в пути, никуда не попадёт."""
        for voice in self._voices:
            voice.cancel()

    def _say(self, who: str, text: str) -> None:
        try:
            self.space.say(who, text)
        except SpaceError as refusal:
            self.stage.log(refusal.level, f"{who}: реплика не прозвучала. {refusal}.")

    async def _listen(self, view: Presence) -> None:
        async for event in view:
            self._memory[view.who].append(_line(event))

    async def _voice(self, view: Presence, model: Model, barrier: asyncio.Barrier | None) -> bool:
        who = view.who
        intro = f"Ты {who}. В Белом океане только Альфа и Бета. У каждого свой Ковчег."
        intro += " " + (ARK_TASK if self.ark else SPEECH_ONLY)
        while self.limit is None or self._calls[who] < self.limit:
            if self._calls[who] and barrier is not None:
                try:
                    await barrier.wait()
                except asyncio.BrokenBarrierError:
                    barrier = None  # Второй голос отключён.
            await asyncio.sleep(self.interval if self._calls[who] else 0)
            self._calls[who] += 1
            try:
                reply = await model.respond((intro, *self._memory[who]))
            except ModelError as error:
                self.stage.log("ERROR", f"{who}: {error}. Голос отключён.")
                if barrier is not None:
                    await barrier.abort()
                return False
            if not reply or not reply.strip():
                continue
            if self.ark and reply.strip() == "/ark":
                if who not in self._attempted:
                    self._attempted.add(who)
                    ark = self.world.links[who].adapter.subject.ark
                    result = apophasis(ark.explain)
                    self._say(who, f"Пытаюсь объяснить свой Ковчег. Ответ Завесы — {result}.")
                continue
            text = "".join(c for c in " ".join(reply.split()) if c.isprintable())
            if text.strip():
                self._say(who, text)
        self.stage.log("INFO", f"{who}: достигнут предел запросов ({self._calls[who]}).")
        return True

    async def run(self, ask: Ask | None) -> bool:
        if ask is None and self.limit is None:
            raise ValueError("Для автономного запуска нужен предел запросов")
        self._show_state()
        self._start_voices(asyncio.Barrier(2) if ask is None else None)
        try:
            if ask is None:
                done, _ = await asyncio.wait(self._voices, return_when=asyncio.FIRST_EXCEPTION)
                # Голоса, остановленные ведущим, сбоем модели не считаются.
                return all([voice.result() for voice in done if not voice.cancelled()])
            await self._help("")
            while (raw := await ask()) is not None:
                line = "".join(c for c in raw if c.isprintable()).strip()
                if line.lower() == "/выход":
                    break
                if line.startswith("/"):
                    await self._command(line)
                elif line:
                    try:
                        self.space.inject(line)
                    except SpaceError as refusal:
                        self.stage.log(refusal.level, f"Событие не попало в сцену. {refusal}.")
            return True
        finally:
            await self._part()


async def observe_session(stage: Stage, *, live: bool, ark: bool, rounds: int | None = None,
                          sonnet: bool = False) -> bool:
    if sonnet and not live:
        raise ValueError("Для платного режима --sonnet нужен --live")
    if rounds is not None and not 1 <= rounds <= 10:
        raise ValueError("Число раундов должно быть от 1 до 10")
    models: tuple[Model, Model]
    if live:
        values = dotenv_values(".env", encoding="utf-8-sig", interpolate=False)
        config = {k: v for k, v in values.items() if v is not None}
        config.update(os.environ)
        if sonnet:
            url, _, variable = _PROVIDERS["B"]
            key = config.get(variable, "").strip()
            if not key:
                raise ValueError(f"Для --sonnet нужен {variable}")
            model = "anthropic/claude-sonnet-5.6"
            models = (ChatModel(url, model, key), ChatModel(url, model, key))
            stage.note(f"Оба голоса используют {model} через OpenRouter (платно).")
        else:
            models = (_remote("A", config), _remote("B", config))
        stage.note(f"API включён. Предел запросов на каждого субъекта — {rounds or 10}.")
    else:
        models = (Demo(True, ark), Demo(False, ark))
        stage.note("Локальная демонстрация по правилам, без LLM.")
    stage.scene("У Завесы" if ark else "Белый океан")
    session = Observation(stage, models, ark=ark, interval=13 if live else 2,
                          limit=rounds if rounds is not None else (10 if live else None))
    return await session.run(_keyboard if rounds is None else None)
