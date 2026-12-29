"""Лента океана: чьё это событие и как оно звучит одной строкой."""

from __future__ import annotations

from kenosis.matter import is_deed
from kenosis.observe.names import COMMON, ENVIRONMENT, OUTSIDER
from kenosis.space import SceneEvent


def is_speech(event: SceneEvent) -> bool:
    """Реплика одного участника."""
    return event.event_id.startswith("SAY-")


def is_heard(event: SceneEvent) -> bool:
    """Идёт ли событие в беседу. Вход и выход видны только в журнале."""
    return is_speech(event) or event.actor is None


def speaker(event: SceneEvent) -> str:
    """От чьего имени событие показано в ленте."""
    if event.common:
        return COMMON
    return OUTSIDER if event.outside else event.actor or ENVIRONMENT


def shown(event: SceneEvent) -> tuple[str, str] | None:
    """Строка беседы для ведущего: кто и что. ``None``: событие видно только в журнале."""
    if is_deed(event):
        return ENVIRONMENT, f"{event.actor} {event.description}"
    return (speaker(event), event.description) if is_heard(event) else None


def told(event: SceneEvent) -> str:
    """Событие одной строкой ленты."""
    return f"{speaker(event)}{':' if is_heard(event) else ''} {event.description}"
