"""Пошаговая игра. Модель выбирает действие, мир связывает его с участником."""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping

from kenosis.llm import ModelError
from kenosis.providers import MIX_SLOTS, PROVIDERS, assigned, configuration, remote
from kenosis.roles import Action, Brain, Character, Story, Tool
from kenosis.space import SceneEvent
from kenosis.stage import Stage
from kenosis.world import World

MAX_CALLS = 5


class Script:
    """Локальный участник для воспроизводимого прогона без API."""

    def __init__(self, actions: tuple[Action, ...]) -> None:
        self.actions = iter(actions)

    async def choose(self, persona: str, history: tuple[str, ...],
                     tools: list[dict[str, object]]) -> Action:
        return next(self.actions, ("silence", {}))


class Player:
    def __init__(self, character: Character, brain: Brain) -> None:
        self.character = character
        self.brain = brain
        self.history: deque[str] = deque(maxlen=24)
        self.notes: list[str] = []

    def remember(self, text: str) -> str:
        self.notes.append(text)
        return "Записано."

    def recall(self, query: str) -> str:
        matches = [note for note in self.notes if query.casefold() in note.casefold()]
        return " | ".join(matches[-5:]) or "Совпадений нет."


class Game:
    def __init__(self, story: Story, characters: Mapping[str, type[Character]],
                 brains: Mapping[str, Brain], stage: Stage, *, max_calls: int = MAX_CALLS) -> None:
        self.stage = stage
        self.max_calls = max_calls
        self.story = story
        self.world = World()
        self.space = self.world.directory.open("PLAY")
        self.players: dict[str, Player] = {}
        for who in story.cast:
            if who in self.players or who not in characters or characters[who].name != who:
                raise ValueError(f"Проверьте состав персонажей, роль {who}")
            subject = self.world.subject(who, policy=lambda _: False).subject
            self.players[who] = Player(characters[who](subject), brains[who])
        self.space.on_event.subscribe(self._receive)

    def _receive(self, event: SceneEvent) -> None:
        for who in event.audience:
            self.players[who].history.append(f"{event.actor or 'Среда'}: {event.description}")
        if event.actor and event.event_id.startswith("SAY-"):
            self.stage.speech(event.actor, event.description)

    def _tools(self, who: str) -> dict[str, Tool]:
        player = self.players[who]

        def speak(text: str) -> str:
            self.space.say(who, text)
            return ""

        available = (
            Tool("speak", "Произнести реплику и закончить ход.", {"text": "Реплика"}, speak),
            Tool("silence", "Молча закончить ход.", {}, lambda: ""),
            Tool("remember", "Сохранить личную заметку до конца игры.",
                 {"text": "Заметка"}, player.remember),
            Tool("recall", "Найти до пяти последних личных заметок по подстроке.",
                 {"query": "Фрагмент текста"}, player.recall),
            *player.character.tools(), *self.story.tools(who),
        )
        tools = {tool.name: tool for tool in available}
        if len(tools) != len(available):
            raise ValueError(f"Совпали имена действий у {who}")
        return tools

    async def turn(self, who: str) -> None:
        player = self.players[who]
        role = (f"Ты {who}. {player.character.persona}\nУчастники: {', '.join(self.story.cast)}."
                f"\n{self.story.premise}")
        for remaining in range(self.max_calls, 0, -1):
            tools = self._tools(who)
            name, args = await player.brain.choose(
                f"{role}\nОсталось вызовов в этом ходу: {remaining}.",
                tuple(player.history), [t.schema() for t in tools.values()],
            )
            if name not in tools:
                raise ModelError(f"{who} выбрал недоступное действие")
            try:
                result = tools[name].call(args)
            except ValueError as exc:
                player.history.append(f"Ошибка {name}: {exc}")
                continue
            if name in ("speak", "silence"):
                return
            player.history.append(f"Личное действие {name} {args}: {result}")
        self.stage.log("WARN", f"{who} исчерпал запросы на ход.")

    async def run(self, rounds: int) -> str | None:
        if not 1 <= rounds <= 10:
            raise ValueError("Число раундов должно быть от 1 до 10")
        self.stage.scene(self.story.title)
        self.stage.note(self.story.premise)
        self.world.enter(self.space, *self.story.cast)
        try:
            for _ in range(rounds):
                for who in self.story.cast:
                    await self.turn(who)
                    outcome = self.story.outcome()
                    if outcome is not None:
                        self.space.inject(outcome)
                        self.stage.note(outcome)
                        return outcome
            self.stage.note("Раунды закончились. Развязка остаётся открытой.")
            return None
        finally:
            for who in self.story.cast:
                await self.world.coordinator.leave(self.space.ref, who)
            self.world.directory.close(self.space.ref)


async def play_session(story: Story, stage: Stage, rounds: int, live: bool,
                       assignments: list[str], *, mix: bool = False) -> str | None:
    from kenosis.characters import CHARACTERS

    brains: dict[str, Brain] = {}
    max_calls = 3 if mix else MAX_CALLS
    if live:
        slots = assigned(assignments, story.cast)
        if unknown := set(slots.values()) - PROVIDERS.keys():
            raise ValueError(f"Модели {', '.join(sorted(unknown))} нет. Доступны {', '.join(PROVIDERS)}")
        config = configuration()
        defaults = MIX_SLOTS if mix else ("A",)
        for index, who in enumerate(story.cast):
            model = remote(slots.get(who, defaults[index % len(defaults)]), config)
            brains[who] = model
            stage.note(f"{who} — {model.model}")
        stage.note(f"API включён. До {rounds * max_calls} запросов на персонажа, "
                   f"всего до {rounds * max_calls * len(story.cast)}.")
    else:
        if assignments:
            raise ValueError("Для --brain нужен --live")
        stage.note("Локальная демонстрация по сценарию без LLM.")
        brains = {who: Script(story.demo(who)) for who in story.cast}
    return await Game(story, CHARACTERS, brains, stage, max_calls=max_calls).run(rounds)
