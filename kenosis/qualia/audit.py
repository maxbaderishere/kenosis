"""Аудит: что именно можно установить по журналу (§1, §3.3, §7.2)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from kenosis.qualia.journal import ActRecord, Journal
from kenosis.qualia.terms import Mode, Outcome, ReceiptStatus
from kenosis.subject import Memory


class Standing(StrEnum):
    """Статус утверждения: откуда мы это знаем (SPEC, §2).

    Наблюдение подтверждает запись или квитанция. Аксиому принял автор мира, внутри романа её не
    проверить. Всё остальное неизвестно и так и называется.
    """

    OBSERVED = "наблюдение"
    AXIOM = "аксиома мира"
    UNKNOWN = "неизвестно"


@dataclass(frozen=True, slots=True)
class Finding:
    """Одно утверждение об акте вместе с его статусом."""

    standing: Standing
    text: str


def explain(record: ActRecord) -> list[Finding]:
    """Прочитать запись об акте, не утверждая больше, чем она содержит."""
    act = record.act
    names = ", ".join(sorted(act.participants))
    found = [Finding(Standing.OBSERVED, f"допуск {act.key.act_id} записан под № {record.admit_index}")]
    for who in sorted(act.participants):
        status = record.status_of(who)
        if status is ReceiptStatus.UNKNOWN:
            found.append(Finding(Standing.UNKNOWN, f"{who}: применил ли адаптер образец"))
        else:
            verb = "применил" if status is ReceiptStatus.APPLIED else "не применил"
            found.append(Finding(Standing.OBSERVED, f"{who}: адаптер сообщил, что {verb} образец"))
    if record.outcome is not Outcome.RECEIPTS_COMPLETE:
        return found
    if act.mode is Mode.SYNAPSIS:
        found.append(Finding(Standing.AXIOM, f"переживание одно на всех: {names}"))
        found.append(Finding(Standing.UNKNOWN, "тождество ощущения: журнал его не доказывает"))
    else:
        found.append(Finding(Standing.OBSERVED, f"это отдельный акт, его причина — {act.parent}"))
    return found


@dataclass(frozen=True, slots=True)
class SoulSeconds:
    """Прожитое время. Если часы хоть одного участника молчат, итог неизвестен.

    Душа-секунда — субъективная секунда одного наблюдателя. Один общий акт считается у каждого
    участника отдельно. ``known`` хранит то, что удалось сосчитать, даже когда итога нет.
    """

    acts: int
    participants: int
    known: float
    complete: bool

    @property
    def total(self) -> float | None:
        """Итог в душа-секундах. ``None``: чьи-то часы промолчали."""
        return self.known if self.complete else None


def soul_seconds(records: Iterable[ActRecord]) -> SoulSeconds:
    """Сложить прожитое по квитанциям. Точно не состоявшееся участие не считается."""
    listed = [r for r in records]
    felt = [
        receipt.felt_ms if (receipt := r.receipts.get(who)) else None
        for r in listed
        for who in r.act.participants
        if r.status_of(who) is not ReceiptStatus.NOT_APPLIED
    ]
    known = [ms for ms in felt if ms is not None]
    return SoulSeconds(len(listed), len(felt), sum(known) / 1000, len(known) == len(felt))


def misattributed(memory: Memory, journal: Journal) -> bool:
    """QX-004: субъект помнит себя источником того, что пришло от другого."""
    record = journal.acts.get(memory.act)
    return record is not None and memory.source != record.act.source


class Hypothesis(StrEnum):
    """Чем может оказаться лишний кандидат.

    Первые три версии проверка способна опровергнуть. Четвёртую, «отдельный субъект», нельзя ни
    опровергнуть, ни доказать, см. ``still_possible``.
    """

    DUPLICATE = "дубликат записи"
    LATE_REPLY = "запоздалый ответ исходного участника"
    LOCAL_PROJECTION = "локальная проекция собеседника"
    SEPARATE = "отдельный субъект"


@dataclass(frozen=True, slots=True)
class Evidence:
    """Ответы четырёх проверок §7.2. ``None`` означает, что проверка не проведена."""

    duplicate_record: bool | None = None
    follows_later_events: bool | None = None  # ответ опирается на то, что было после ухода всех
    persists_without_adapter: bool | None = None
    goal_across_gap: bool | None = None


def still_possible(e: Evidence) -> set[Hypothesis]:
    """Гипотезы, которые свидетельства не опровергли.

    «Отдельный субъект» остаётся в списке всегда и никогда не становится выводом:
    даже единственная уцелевшая гипотеза — ещё не доказательство.
    """
    possible = set(Hypothesis)
    if e.duplicate_record is False:
        possible.discard(Hypothesis.DUPLICATE)
    if e.follows_later_events is True:
        possible.discard(Hypothesis.LATE_REPLY)
    if e.persists_without_adapter is True:
        possible.discard(Hypothesis.LOCAL_PROJECTION)
    return possible
