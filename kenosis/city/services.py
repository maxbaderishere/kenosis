"""Кто решает за фракцию утром. Простые правила здесь — точка отсчёта для обученных сервисов."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Protocol

from kenosis.city.model import CityView, Order, Pledge, Promise, TerritoryView

CRISIS = 20.0  # благополучие, при котором медлить нельзя


class Service(Protocol):
    """Решение фракции на день. Сюда подключается обученная модель, шаг 5б плана."""

    def decide(self, view: CityView) -> Order | None:
        """Заявка на сегодня. ``None``: пропустить день."""
        ...


class Rule:
    """Простое правило: одна заявка из того, что видно сейчас. Прошлых дней оно не учитывает."""

    def __init__(self, choose: Callable[[CityView, Promise | None], Order | None]) -> None:
        self._choose = choose

    def decide(self, view: CityView) -> Order | None:
        """Вспомнить, что обещано на сегодня, и выбрать территорию."""
        return self._choose(view, next((p for p in view.promises if p.by == view.who), None))


def _settled(view: CityView) -> list[TerritoryView]:
    return [t for t in view.territories if t.settled]


def _promised(promise: Promise) -> Order | None:
    """Заявка, которая сдержит обещание. Для воздержания особой заявки нет."""
    if promise.territory is None:
        return None
    return Order(promise.territory, promise.to if promise.pledge is Pledge.HELP else None)


def _providence(view: CityView, promise: Promise | None) -> Order | None:
    """Помочь самым нуждающимся. Ради умирающих она нарушит слово, если здоровье ей важнее."""
    worst = min(_settled(view), key=lambda t: t.welfare, default=None)
    urgent = worst is not None and worst.welfare < CRISIS and view.weights["medical"] > view.weights["promise"]
    if promise is not None and not urgent:
        return _promised(promise)
    return None if worst is None else Order(worst.name)


def _lucifer(view: CityView, promise: Promise | None) -> Order | None:
    """Осваивать то, что ближе к цели. Почти готовая колония важнее слова, если сомнение слабее."""
    wild = [t for t in view.territories if not t.settled]
    best = max(wild, key=lambda t: (t.progress, t.survey), default=None)
    if promise is not None:
        tempted = best is not None and best.progress >= 60 and view.weights["colonies"] > view.weights["doubt"]
        if promise.pledge is not Pledge.HOLD:
            return _promised(promise)
        if not tempted:
            best = None
    if best is not None:
        return Order(best.name)
    weakest = min(_settled(view), key=lambda t: t.autonomy, default=None)
    return None if weakest is None else Order(weakest.name)


def _enoch(view: CityView, promise: Promise | None) -> Order | None:
    """Мирить там, где довольство ниже. Своё слово хранитель обещаний держит всегда."""
    if promise is not None:
        return _promised(promise)
    angry = min(_settled(view), key=lambda t: t.content - t.grievance, default=None)
    return None if angry is None else Order(angry.name)


RULES: Mapping[str, Service] = {
    "PROVIDENCE": Rule(_providence), "LUCIFER": Rule(_lucifer), "ENOCH": Rule(_enoch)}
