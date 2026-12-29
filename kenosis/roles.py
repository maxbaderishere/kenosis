"""Единый договор персонажа, сюжета и модели. Обработчики остаются внутри мира."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import ClassVar, Protocol

from kenosis.personality import Core, Personality
from kenosis.subject import Subject

Action = tuple[str, dict[str, str]]


class Brain(Protocol):
    """Тот, кто выбирает действие за персонажа: языковая модель или готовый сценарий.

    Мир ему недоступен: он видит роль, память и список разрешённых действий, а исполняет выбор
    ``Game``.
    """

    async def choose(self, persona: str, history: tuple[str, ...],
                     tools: list[dict[str, object]]) -> Action:
        """Выбрать одно действие из ``tools`` и назвать его аргументы."""
        ...


@dataclass(frozen=True)
class Tool:
    """Действие, которое модель может выбрать. Что оно делает, знает только ``handler``.

    Модель получает имя, описание и параметры, но не код. Все аргументы — непустые строки до 1000
    знаков, и проверяются они до вызова.
    """

    name: str
    description: str
    parameters: dict[str, str]
    handler: Callable[..., str]

    def schema(self) -> dict[str, object]:
        """Описание действия в формате вызова функций OpenAI."""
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
        """Проверить аргументы модели и выполнить действие."""
        if arguments.keys() != self.parameters.keys():
            raise ValueError("Неверный набор параметров")
        for value in arguments.values():
            if (not isinstance(value, str) or not value.strip() or len(value) > 1000
                    or not value.isprintable()):
                raise ValueError("Нужна непустая строка до 1000 печатных символов")
        return self.handler(**arguments)


class Character(ABC):
    """Персонаж: роль и личные способности, привязанные к одному субъекту.

    ``persona`` читает модель, ``subject`` принадлежит миру. Поэтому сменить модель можно, а
    биография и Ковчег останутся у того же субъекта.

    ``personality`` принадлежит оболочке, а не субъекту. Чтобы персонаж пришёл на новую встречу с
    прежним опытом, ему передают прежнюю личность. ``priorities`` задаёт приоритеты новой.
    """

    name: str
    persona: str
    priorities: ClassVar[Mapping[str, int]] = {}

    def __init__(self, subject: Subject, personality: Personality | None = None) -> None:
        self.subject = subject
        self.personality = personality or Personality(Core(self.name, self.persona), self.priorities)

    @abstractmethod
    def tools(self) -> tuple[Tool, ...]:
        """Личные способности этого экземпляра персонажа."""


class Story(ABC):
    """Сюжет пошаговой игры: завязка, состав, доступные действия и условие развязки.

    Сюжет задаёт обстоятельства. Что в них сделают участники, он не предписывает.
    """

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
        """Готовые действия участника для прогона без модели. По умолчанию он молчит."""
        return (("silence", {}),)
