"""Единый договор персонажа, сюжета и модели. Обработчики остаются внутри мира."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from kenosis.subject import Subject

Action = tuple[str, dict[str, str]]


class Brain(Protocol):
    async def choose(self, persona: str, history: tuple[str, ...],
                     tools: list[dict[str, object]]) -> Action: ...


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, str]
    handler: Callable[..., str]

    def schema(self) -> dict[str, object]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", self.name):
            raise ValueError(f"Недопустимое имя действия {self.name}")
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {
                "type": "object",
                "properties": {key: {"type": "string", "description": info}
                               for key, info in self.parameters.items()},
                "required": list(self.parameters), "additionalProperties": False,
            },
        }}

    def call(self, arguments: dict[str, str]) -> str:
        if arguments.keys() != self.parameters.keys():
            raise ValueError("Неверный набор параметров")
        for value in arguments.values():
            if (not isinstance(value, str) or not value.strip() or len(value) > 1000
                    or not value.isprintable()):
                raise ValueError("Нужна непустая строка до 1000 печатных символов")
        return self.handler(**arguments)


class Character(ABC):
    name: str
    persona: str

    def __init__(self, subject: Subject) -> None:
        self.subject = subject

    @abstractmethod
    def tools(self) -> tuple[Tool, ...]:
        """Личные способности этого экземпляра персонажа."""


class Story(ABC):
    title: str
    premise: str
    cast: tuple[str, ...]

    @abstractmethod
    def tools(self, who: str) -> tuple[Tool, ...]:
        """Доступные сейчас действия участника."""

    @abstractmethod
    def outcome(self) -> str | None:
        """Публичная развязка, пока её нет — None."""

    def demo(self, who: str) -> tuple[Action, ...]:
        return (("silence", {}),)
