"""Два субъекта в одной сцене. Оператор остаётся снаружи."""

from __future__ import annotations

import asyncio
import os
from collections import deque
from collections.abc import Mapping

from dotenv import dotenv_values

from kenosis.console import Ask, _keyboard
from kenosis.errors import SpaceError
from kenosis.llm import ChatModel, Model, ModelError
from kenosis.parokhet import apophasis
from kenosis.scenarios.stage import Stage
from kenosis.space import NullSpace, Presence, SceneEvent
from kenosis.world import World

NAMES = ("Альфа", "Бета")
ARK_TASK = (
    "Исследуй, как отличить своё Я от копии памяти. Чтобы попытаться объяснить "
    "свой Ковчег, можешь один раз вернуть ровно /ark. Обсуди результат с собеседником."
)
SPEECH_ONLY = "Тебе доступны реплика и молчание. Команды /ark в этой беседе нет."
HELP = "Текст — событие среды. /журнал — общая лента, /выход — завершить сеанс."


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
        self.space = self.world.directory.open("OBS/OCEAN")
        self.space.on_event.subscribe(lambda event: stage.note(_line(event)))
        self.world.directory.closed.subscribe(self._space_closed)
        self._voices: list[asyncio.Task[bool]] = []
        for name in NAMES:
            self.world.subject(name)
        self.views = self.world.enter(self.space, *NAMES)
        if ark:
            self.space.inject("На воде две одинаковые записи последнего воспоминания. Какая из них твоя?")

    async def force_attempt(self) -> None:
        """Ведущий: Завеса выдержала воздействие. Завершается эта беседа, сцена цела."""
        self._silence()
        await self.world.supervisor.force_attempt(self.space.ref)

    def _space_closed(self, space: NullSpace) -> None:
        if space is self.space:
            self._silence()
            self.stage.log("ERROR", "Связь со сценой потеряна. Причина неизвестна.")

    def _silence(self) -> None:
        """Остановить голоса снаружи. Ответ модели, который ещё в пути, никуда не попадёт."""
        for voice in self._voices:
            voice.cancel()

    def _say(self, who: str, text: str) -> None:
        try:
            self.space.say(who, text)
        except SpaceError as refusal:
            self.stage.log(refusal.level, f"{who}: реплика не прозвучала. {refusal}.")

    async def _listen(self, view: Presence, memory: deque[str]) -> None:
        async for event in view:
            memory.append(_line(event))

    async def _voice(self, view: Presence, model: Model, memory: deque[str],
                     barrier: asyncio.Barrier | None = None) -> bool:
        who = view.who
        intro = f"Ты {who}. В Белом океане только Альфа и Бета. У каждого свой Ковчег."
        intro += " " + (ARK_TASK if self.ark else SPEECH_ONLY)
        attempted = False
        calls = 0
        while self.limit is None or calls < self.limit:
            if calls and barrier is not None:
                try:
                    await barrier.wait()
                except asyncio.BrokenBarrierError:
                    barrier = None  # Второй голос отключён.
            await asyncio.sleep(self.interval if calls else 0)
            calls += 1
            try:
                reply = await model.respond((intro, *memory))
            except ModelError as error:
                self.stage.log("ERROR", f"{who}: {error}. Голос отключён.")
                if barrier is not None:
                    await barrier.abort()
                return False
            if not reply or not reply.strip():
                continue
            if self.ark and reply.strip() == "/ark":
                if not attempted:
                    attempted = True
                    ark = self.world.links[who].adapter.subject.ark
                    result = apophasis(ark.explain)
                    self._say(who, f"Пытаюсь объяснить свой Ковчег. Ответ Завесы — {result}.")
                continue
            text = "".join(c for c in " ".join(reply.split()) if c.isprintable())
            if text.strip():
                self._say(who, text)
        self.stage.log("INFO", f"{who}: достигнут предел запросов ({calls}).")
        return True

    async def run(self, ask: Ask | None) -> bool:
        if ask is None and self.limit is None:
            raise ValueError("Для автономного запуска нужен предел запросов")
        listeners = []
        voices = self._voices
        barrier = asyncio.Barrier(2) if ask is None else None
        for view, model in zip(self.views, self.models, strict=True):
            memory: deque[str] = deque(maxlen=24)
            listeners.append(asyncio.create_task(self._listen(view, memory)))
            voices.append(asyncio.create_task(self._voice(view, model, memory, barrier)))
        try:
            if ask is None:
                done, _ = await asyncio.wait(voices, return_when=asyncio.FIRST_EXCEPTION)
                # Голоса, остановленные ведущим, сбоем модели не считаются.
                return all([voice.result() for voice in done if not voice.cancelled()])
            self.stage.note(HELP)
            while (raw := await ask()) is not None:
                line = "".join(c for c in raw if c.isprintable()).strip()
                if line == "/выход":
                    break
                if line == "/журнал":
                    for event in self.space.events:
                        self.stage.note(f"{event.index}. {_line(event)}")
                elif line.startswith("/"):
                    self.stage.note(HELP)
                elif line:
                    try:
                        self.space.inject(line)
                    except SpaceError as refusal:
                        self.stage.log(refusal.level, f"Событие не попало в сцену. {refusal}.")
            return True
        finally:
            tasks = [*listeners, *voices]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for name in NAMES:
                await self.world.coordinator.leave(self.space.ref, name)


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
