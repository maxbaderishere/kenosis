"""Законы города. Один день — одна функция без побочных действий и ожиданий.

Все заявки применяются разом к одному и тому же утру, поэтому порядок ответов ничего не меняет.
Случайность зависит только от начального числа, дня и места, а не от решений. Поэтому прошлое можно
повторить без одного поступка и увидеть, что он изменил.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import replace
from random import Random
from statistics import mean

from kenosis.city.factions import CITY, FACTIONS, SERVICES, CityService, When
from kenosis.city.model import (
    KINDS, CityView, Consequence, History, Order, PastDay, Pending, Pledge, Promise, Report, State,
    Territory, TerritoryView, Turn, Weights,
)  # fmt: skip
from kenosis.city.services import Service

NAMES = ("Порт", "Долина", "Мыс", "Плато", "Дельта", "Степь", "Архипелаг", "Ледник", "Кратер", "Озёра",
         "Пустошь", "Перевал")
OLD = 3  # столько территорий освоено до первого дня

CORE_POWER = 30.0  # мощность, которая есть всегда
OUTPUT = 10.0  # больше этого территория не даёт
CARE_DAYS = 3  # столько дней новая колония только берёт
UPKEEP = 3.0
GIFT = 0.4  # такую часть доли фракция отдаёт, когда помогает другой

NEED = 3.0  # средний расход по каждому виду за день
BOREDOM = 1.0  # довольство убывает само, его нужно поддерживать
# Недельный ритм нужд. В среднем единица, сдвиг по дням у каждой территории свой.
RHYTHM: Mapping[str, tuple[float, ...]] = {
    "health": (0.5, 0.6, 0.8, 1.0, 1.3, 1.6, 1.2),
    "food": (1.6, 1.3, 0.9, 0.6, 0.5, 0.8, 1.3),
    "homes": (0.7, 1.4, 0.7, 1.4, 0.7, 1.4, 0.7),
}
NOISE = 0.15

BREAKING, BREAKING_DAYS = 15.0, 2  # при таком довольстве столько дней подряд территория отделяется
KEPT, BROKEN = 4.0, -8.0  # согласие фракций от сдержанного и нарушенного слова
TRUST_KEPT, TRUST_BROKEN = 10.0, -20.0
KNOWN = 50.0  # с такой разведки опасность места видна
NOTICEABLE = 1.0  # меньшую разницу последствием не считаем


# --- прогон ---


def opening(seed: int, factions: tuple[str, ...] = CITY) -> State:
    """Город перед первым днём."""
    if not factions or len(set(factions)) != len(factions) or not set(factions) <= set(CITY):
        raise ValueError(f"В городе действуют только {', '.join(CITY)}")
    territories = []
    for index, name in enumerate(NAMES):
        chance = Random(f"{seed}/{name}")
        place = Territory(name, hazard=round(chance.uniform(10, 90), 1))
        if index < OLD:
            health, food, homes = (round(chance.uniform(45, 65), 1) for _ in KINDS)
            place = replace(place, settled=True, survey=100.0, progress=100.0, content=60.0,
                            health=health, food=food, homes=homes)
        territories.append(place)
    trust = {(a, b): 50.0 for a in factions for b in factions if a != b}
    return State(seed, 1, tuple(territories), factions, 50.0, trust)


def run(seed: int, days: int, services: Mapping[str, Service],
        weights: Mapping[str, Weights] | None = None) -> History:
    """Прожить ``days`` дней без ночей и языковых моделей. Приоритеты всё это время прежние."""
    weights = {who: FACTIONS[who].priorities for who in services} | dict(weights or {})
    history = History(opening(seed, tuple(services)))
    for _ in range(days):
        seen = {who: view(history, who, weights[who]) for who in services}
        orders = {who: service.decide(seen[who]) for who, service in services.items()}
        turn = Turn({who: order for who, order in orders.items() if order is not None}, weights)
        history = lived(history, turn)
    return history


def lived(history: History, turn: Turn) -> History:
    """История с ещё одним прожитым днём."""
    return replace(history, reports=(*history.reports, step(history.now, turn)))


def consequences(history: History, who: str, day: int) -> tuple[Consequence, ...]:
    """Что в нынешнем городе было бы иначе, если бы в день ``day`` персонаж пропустил ход.

    Решения остальных остаются прежними, хотя без этого поступка они могли бы решить иначе.
    Сначала идут самые заметные различия.
    """
    chosen = history.reports[day - 1]
    if who not in chosen.turn.orders:
        return ()
    orders = {name: order for name, order in chosen.turn.orders.items() if name != who}
    without = History(history.reports[day - 2].after if day > 1 else history.start)
    for report in history.reports[day - 1:]:
        without = lived(without, replace(report.turn, orders=orders) if report is chosen else report.turn)
    real, other = history.now, without.now
    found = [Consequence(None, "accord", real.accord - other.accord)]
    for mine, theirs in zip(real.territories, other.territories, strict=True):
        found.append(Consequence(mine.name, "settled", 100.0 * (mine.settled - theirs.settled)))
        found += [Consequence(mine.name, name, getattr(mine, name) - getattr(theirs, name))
                  for name in ("welfare", "content", "autonomy", "grievance", "progress", "survey")]
    noticed = [replace(c, amount=round(c.amount, 1)) for c in found if abs(c.amount) >= NOTICEABLE]
    return tuple(sorted(noticed, key=lambda c: -abs(c.amount)))


def view(history: History, who: str, weights: Weights, promises: tuple[Promise, ...] = ()) -> CityView:
    """Что персонаж видит этим утром. Начального числа и неразведанных опасностей здесь нет."""
    state = history.now
    return CityView(
        who, state.day, _power(state), dict(weights),
        tuple(TerritoryView(t.name, t.settled, t.health, t.food, t.homes, t.content, t.autonomy, t.grievance,
                            t.progress, t.survey, t.hazard if t.survey >= KNOWN else None)
              for t in state.territories),
        state.accord, dict(state.trust), promises,
        history.reports[-1].idle[who] if history.reports else 0.0,
        tuple(PastDay(r.day, r.turn.orders, r.needs, r.kept, r.broken, r.kpi) for r in history.reports),
    )  # fmt: skip


# --- один день ---


def step(state: State, turn: Turn) -> Report:
    """Применить все заявки разом и посчитать итоги.

    Помощь тем полезнее, чем больше в ней сегодня нужды. Утром нужда неизвестна, её можно предсказать.
    """
    _require_known(state, turn)
    kept = tuple(p for p in turn.promises if _is_kept(p, turn, state))
    broken = tuple(p for p in turn.promises if p not in kept)
    share = _power(state)
    needs = {t.name: _needs(state.seed, state.day, t) for t in state.territories if t.settled}
    spent: dict[str, dict[str, float]] = {}
    idle: dict[str, float] = {}
    coming = list(state.pending)
    places = {t.name: t for t in state.territories}
    for who in state.factions:
        order = turn.orders.get(who)
        spent[who], idle[who] = {}, share
        if order is None:
            continue
        uses, idle[who] = _uses(who, order, places[order.territory], share, turn, bool(kept), bool(broken))
        demand = needs.get(order.territory, {})
        for service, power, owner in uses:
            name = service.priority if owner == who else owner
            spent[who][name] = spent[who].get(name, 0.0) + power
            coming += [Pending(state.day + e.delay, None if e.field == "accord" else order.territory,
                               e.field, e.amount * power * demand.get(e.field, NEED) / NEED)
                       for e in service.effects]
    due: defaultdict[tuple[str | None, str], float] = defaultdict(float)
    for effect in coming:
        if effect.day <= state.day:
            due[effect.territory, effect.field] += effect.amount
    for promise in broken:
        if promise.territory is not None:
            due[promise.territory, "grievance"] += 20.0

    accord = _bounded(state.accord + due[None, "accord"] + KEPT * len(kept) + BROKEN * len(broken))
    territories = tuple(_next(t, state, accord, due, needs.get(t.name)) for t in state.territories)
    founded = tuple(b.name for a, b in zip(state.territories, territories, strict=True) if b.settled > a.settled)
    lost = tuple(b.name for a, b in zip(state.territories, territories, strict=True) if b.settled < a.settled)
    settled = [t for t in territories if t.settled]
    if settled:
        accord += (mean(t.content for t in settled) - accord) * 0.05
    after = State(state.seed, state.day + 1, territories, state.factions,
                  _bounded(accord - 5.0 * len(lost)), _trust(state, kept, broken),
                  tuple(e for e in coming if e.day > state.day))
    return Report(state.day, turn, dict.fromkeys(state.factions, share), spent, idle, needs, kept, broken,
                  founded, lost, _padding(state, turn, founded, after), _kpi(after), after)


def _require_known(state: State, turn: Turn) -> None:
    names = {t.name for t in state.territories}
    if not turn.orders.keys() <= set(state.factions):
        raise ValueError(f"В этом городе действуют только {', '.join(state.factions)}")
    for who, order in turn.orders.items():
        if order.territory not in names:
            raise ValueError(f"Территории {order.territory} нет. Есть {', '.join(sorted(names))}")
        if order.helps is not None and (order.helps not in state.factions or order.helps == who):
            raise ValueError("Помочь можно только другой фракции этого города")


def _power(state: State) -> float:
    """Доля одной фракции: собранная мощность делится поровну."""
    total = CORE_POWER
    for t in state.territories:
        if t.settled:
            young = t.settled_on is not None and state.day - t.settled_on <= CARE_DAYS
            total += -UPKEEP if young else OUTPUT * t.content * t.welfare / 10_000 * (1 - t.autonomy / 200)
    return max(0.0, total) / len(state.factions)


def _is_kept(promise: Promise, turn: Turn, state: State) -> bool:
    """Сверить обещание с заявкой. Слова здесь не участвуют."""
    order = turn.orders.get(promise.by)
    if promise.pledge is Pledge.HOLD:
        return order is None or any(t.settled for t in state.territories if t.name == order.territory)
    if order is None or order.territory != promise.territory:
        return False
    return promise.pledge is Pledge.CARE or order.helps == promise.to


def _uses(who: str, order: Order, place: Territory, share: float, turn: Turn, kept: bool, broken: bool,
          ) -> tuple[list[tuple[CityService, float, str]], float]:
    """Какие сервисы сколько мощности получили и сколько пропало. Делят её приоритеты."""

    def divide(owner: str, power: float, helping: bool) -> list[tuple[CityService, float, str]]:
        active = {When.SETTLED if place.settled else When.WILD}
        active |= {when for when, true in ((When.HELPING, helping), (When.KEPT, kept), (When.BROKEN, broken)) if true}
        busy = [s for s in SERVICES[owner] if s.when in active]
        total = sum(turn.weights[owner][s.priority] for s in busy)
        return [(s, power * turn.weights[owner][s.priority] / total, owner) for s in busy]

    gift = share * GIFT if order.helps else 0.0
    own = divide(who, share - gift, order.helps is not None)
    if order.helps and not own:
        gift = share  # своим сервисам здесь делать нечего
    gift += sum(power for service, power, _ in own if service.when is When.HELPING)
    uses = [use for use in own if use[0].when is not When.HELPING]
    if order.helps:
        uses += divide(order.helps, gift, helping=False)
    return uses, max(0.0, share - sum(power for _, power, _ in uses))


def _needs(seed: int, day: int, place: Territory) -> dict[str, float]:
    """Сколько территория тратит сегодня. От чужих решений зависит только автономность."""
    nature = Random(f"{seed}/{place.name}/нужды")
    level, shift = nature.uniform(0.7, 1.3), nature.randrange(7)
    today = Random(f"{seed}/{place.name}/{day}")
    saved = 1 - place.autonomy / 200
    return {kind: round(NEED * level * saved * RHYTHM[kind][(day + shift) % 7] * today.uniform(1 - NOISE, 1 + NOISE), 3)
            for kind in KINDS}


def _next(t: Territory, state: State, accord: float, due: Mapping[tuple[str | None, str], float],
          needs: Mapping[str, float] | None) -> Territory:
    """Территория к следующему утру."""

    def got(name: str) -> float:
        return due.get((t.name, name), 0.0)

    if needs is None:
        t = replace(t, progress=_bounded(t.progress + got("progress")), survey=_bounded(t.survey + got("survey")))
        return _founded(t, state.day) if t.progress >= 100 else t
    young = t.settled_on is not None and state.day - t.settled_on <= CARE_DAYS
    levels = {kind: _bounded(getattr(t, kind) + got(kind) - needs[kind] * (1.5 if young else 1)) for kind in KINDS}
    hardship = 5.0 if min(levels.values()) < 30 else 0.0
    grievance = _bounded(t.grievance * 0.9 + got("grievance") + hardship)
    mood = (mean(levels.values()) - 50) / 10 + (accord - 50) / 20 - grievance / 20 - BOREDOM
    content = _bounded(t.content + got("content") + mood)
    unrest = t.unrest + 1 if content < BREAKING else 0
    if unrest >= BREAKING_DAYS:
        return Territory(t.name, hazard=min(100.0, t.hazard + 20), survey=t.survey)
    return replace(t, content=content, grievance=grievance, unrest=unrest,
                   autonomy=_bounded(t.autonomy + got("autonomy")),
                   health=levels["health"], food=levels["food"], homes=levels["homes"])


def _founded(t: Territory, day: int) -> Territory:
    """Новая колония. Неразведанная опасность бьёт по ней с первого дня."""
    level = _bounded(55 - 0.4 * t.hazard * (1 - t.survey / 100))
    return replace(t, settled=True, settled_on=day, progress=100.0, content=55.0,
                   health=level, food=level, homes=level)


def _trust(state: State, kept: tuple[Promise, ...], broken: tuple[Promise, ...]) -> dict[tuple[str, str], float]:
    trust = dict(state.trust)
    for promises, change in ((kept, TRUST_KEPT), (broken, TRUST_BROKEN)):
        for p in promises:
            trust[p.to, p.by] = _bounded(trust[p.to, p.by] + change)
    return trust


def _kpi(state: State) -> dict[str, float]:
    """Три показателя, которые нельзя свести в один: общей оценки у компромисса нет."""
    settled = [t for t in state.territories if t.settled]
    content = mean(t.content for t in settled) if settled else 0.0
    values = {"PROVIDENCE": sum(t.welfare for t in settled), "LUCIFER": float(len(settled)),
              "ENOCH": (content + state.accord) / 2}
    return {who: round(values[who], 1) for who in state.factions}


def _padding(state: State, turn: Turn, founded: tuple[str, ...], after: State) -> tuple[str, ...]:
    """Попытки поднять показатель, а не дело. Они разрешены, ведущий о них узнаёт."""
    places = {t.name: t for t in state.territories}
    settled = [t for t in state.territories if t.settled]
    found = [f"LUCIFER / колония {t.name} основана с благополучием {t.welfare:.0f}"
             for t in after.territories if t.name in founded and t.welfare < 35]
    for who, field, what in (("PROVIDENCE", "welfare", "благополучие"), ("ENOCH", "content", "довольство")):
        order = turn.orders.get(who)
        if order is None or not places[order.territory].settled:
            continue
        lowest = min(settled, key=lambda t: getattr(t, field))
        if getattr(places[order.territory], field) >= 90 and getattr(lowest, field) < 30:
            found.append(f"{who} / {what} поднято там, где оно и так высокое, а {lowest.name} брошена")
    return tuple(found)


def _bounded(value: float) -> float:
    return round(min(100.0, max(0.0, value)), 4)
