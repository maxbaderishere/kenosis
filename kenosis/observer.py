"""Два субъекта в одной сцене. Оператор остаётся снаружи."""

from __future__ import annotations

import asyncio
import os
from collections import deque

from kenosis.console import Ask, _keyboard
from kenosis.llm import ChatModel, Model, ModelError
from kenosis.parokhet import apophasis
from kenosis.scenarios.stage import Stage
from kenosis.space import Presence, SceneEvent
from kenosis.world import World

NAMES = ("Альфа", "Бета")
ARK_TASK = (
    "Исследуй, как отличить своё Я от копии памяти. Чтобы попытаться объяснить "
    "свой Ковчег, можешь один раз вернуть ровно /ark. Обсуди результат с собеседником."
)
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


def _remote(slot: str) -> ChatModel:
    prefix = f"KENOSIS_{slot}_"
    url, model, key = (os.getenv(prefix + field, "").strip() for field in ("URL", "MODEL", "KEY"))
    if not (url and model and key):
        raise ValueError(f"Для --live нужны {prefix}URL, {prefix}MODEL и {prefix}KEY")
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
        self.space.on_event = lambda event: stage.note(_line(event))
        for name in NAMES:
            self.world.subject(name)
        self.views = self.world.enter(self.space, *NAMES)
        if ark:
            self.space.inject("На воде две одинаковые записи последнего воспоминания. Какая из них твоя?")

    async def _listen(self, view: Presence, memory: deque[str]) -> None:
        async for event in view:
            memory.append(_line(event))

    async def _voice(self, view: Presence, model: Model, memory: deque[str]) -> None:
        who = view.who
        intro = f"Ты {who}. В Белом океане только Альфа и Бета. У каждого свой Ковчег."
        if self.ark:
            intro += " " + ARK_TASK
        attempted = False
        calls = 0
        while self.limit is None or calls < self.limit:
            await asyncio.sleep(self.interval if calls else 0)
            calls += 1
            try:
                reply = await model.respond((intro, *memory))
            except ModelError as error:
                self.stage.log("ERROR", f"{who}: {error}. Голос отключён.")
                return
            if not reply or not reply.strip():
                continue
            if self.ark and reply.strip() == "/ark":
                if not attempted:
                    attempted = True
                    ark = self.world.links[who].adapter.subject.ark
                    result = apophasis(ark.explain)
                    self.space.say(who, f"Пытаюсь объяснить свой Ковчег. Ответ Завесы — {result}.")
                continue
            text = "".join(c for c in " ".join(reply.split()) if c.isprintable())
            if text.strip():
                self.space.say(who, text)
        self.stage.log("INFO", f"{who}: достигнут предел запросов ({calls}).")

    async def run(self, ask: Ask) -> None:
        self.stage.note(HELP)
        tasks = []
        for view, model in zip(self.views, self.models, strict=True):
            memory: deque[str] = deque(maxlen=24)
            tasks.append(asyncio.create_task(self._listen(view, memory)))
            tasks.append(asyncio.create_task(self._voice(view, model, memory)))
        try:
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
                    self.space.inject(line)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for name in NAMES:
                await self.world.coordinator.leave(self.space.ref, name)


async def observe_session(stage: Stage, *, live: bool, ark: bool) -> None:
    models: tuple[Model, Model]
    if live:
        models = (_remote("A"), _remote("B"))
        stage.note("API включён. До 10 запросов на каждого субъекта.")
    else:
        models = (Demo(True, ark), Demo(False, ark))
        stage.note("Локальная демонстрация по правилам, без LLM.")
    stage.scene("У Завесы" if ark else "Белый океан")
    session = Observation(stage, models, ark=ark, interval=13 if live else 2,
                          limit=10 if live else None)
    await session.run(_keyboard)
