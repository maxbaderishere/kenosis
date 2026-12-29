"""Кто решает за персонажа днём, ночью и после встречи: простые правила или языковая модель.

``Mind`` не знает, как устроены мир и сцена: он получает неизменяемый снимок и возвращает решение.
Проверяет и применяет его ``life``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from kenosis.city.factions import CITY, FACTIONS, SERVICES, When
from kenosis.city.model import CityView, Order, Pledge, Promise, TerritoryView
from kenosis.city.services import RULES, Service
from kenosis.llm import CallError
from kenosis.personality import (
    MEMORY_LIMIT, WEIGHT_MAX, Change, Choice, Direction, Meeting, Personality, Shift,
)  # fmt: skip
from kenosis.reflection import ATTEMPTS, NOTHING, reflect
from kenosis.roles import Brain, Tool

METATRON = "METATRON"


@dataclass(frozen=True, slots=True)
class Reach:
    """Действие Метатрона в Нулевом пространстве: к кому он обратился и какой своей стороной."""

    to: str
    priority: str

    def __post_init__(self) -> None:
        if self.to not in CITY or self.priority not in FACTIONS[METATRON].priorities:
            raise ValueError(f"Обратиться можно к {', '.join(CITY)}, "
                             f"а сервисы такие: {', '.join(FACTIONS[METATRON].priorities)}")


@dataclass(frozen=True, slots=True)
class Said:
    """Что участник сделал в одном круге ночи. Пустое значение — молчание."""

    text: str | None = None
    promise: Promise | None = None
    reach: Reach | None = None


@dataclass(frozen=True, slots=True)
class Line:
    """Услышанное в Нулевом пространстве."""

    who: str
    text: str
    reach: Reach | None = None

    def __str__(self) -> str:
        return f"{self.who}{f' → {self.reach.to}' if self.reach else ''}: {self.text}"


@dataclass(frozen=True, slots=True)
class NightView:
    """Ночь глазами участника. Города Метатрон не видит, он лишь чувствует, где больнее всего (``pain``)."""

    who: str
    day: int
    circle: int  # круг беседы, с единицы
    present: tuple[str, ...]
    weights: Mapping[str, int]
    heard: tuple[Line, ...]
    promised: tuple[Promise, ...]  # этой ночью, всеми
    may_promise: bool
    city: CityView | None = None
    pain: str | None = None
    news: tuple[str, ...] = ()  # последствия собственных поступков


class Mind(Protocol):
    """Персонаж изнутри. Все четверо решают одновременно и чужих решений заранее не видят."""

    async def day(self, personality: Personality, view: CityView, news: tuple[str, ...]) -> Order | None:
        """Заявка на день. ``None``: пропустить."""
        ...

    async def night(self, personality: Personality, view: NightView) -> Said:
        """Слова и, если можно, одно обещание или обращение."""
        ...

    async def settle(self, personality: Personality, meeting: Meeting) -> Change | None:
        """Выбрать, что останется в памяти. ``None``: личность прежняя."""
        ...


# --- простые правила ---


class RuleMind:
    """Персонаж без языковой модели. Днём за него решает ``Service``, ночью он говорит по фактам."""

    def __init__(self, who: str, service: Service | None = None) -> None:
        self._who = who
        self._service = service or RULES.get(who)
        self._last: NightView | None = None  # с чем он пришёл к концу встречи

    async def day(self, personality: Personality, view: CityView, news: tuple[str, ...]) -> Order | None:
        """Спросить сервис."""
        return self._service.decide(view) if self._service else None

    async def night(self, personality: Personality, view: NightView) -> Said:
        """В первом круге сказать, что болит. Во втором ответить обещанием."""
        self._last = view
        if view.city is None:
            return self._as_seventh(view)
        homes = [t for t in view.city.territories if t.settled]
        if not homes:
            return Said()
        if view.circle == 1:
            return Said(_complaint(self._who, view.city, homes))
        return Said(promise=_answer(self._who, view, homes) if view.may_promise else None)

    async def settle(self, personality: Personality, meeting: Meeting) -> Change | None:
        """Запомнить последний след своих поступков и последнее, где назвали его имя.

        Приоритет усиливает то, чего не хватило в этот день. Самое давнее уступает место.
        """
        traces = [event.key for event in meeting.events if "/след/" in event.key]
        named = [event.key for event in meeting.events if self._who in event.text and event.key not in traces]
        remember = (*traces[-1:], *(named or [meeting.events[-1].key])[-1:])
        excess = len(personality.memories) + len(remember) - MEMORY_LIMIT
        forget = tuple(memory.key for memory in personality.memories[:max(0, excess)])
        name = _lesson(self._who, self._last) if self._last else None
        shift = Shift(name, Direction.UP, remember[0]) if name and personality.priorities[name] < WEIGHT_MAX else None
        return personality.after_meeting(meeting, Choice(remember, forget, shift))

    def _as_seventh(self, view: NightView) -> Said:
        """Метатрон обращается к одному из фракций. Стороны чередуются по весам приоритетов."""
        fractions = [who for who in view.present if who in CITY]
        if view.circle > 1 or not fractions:
            return Said()
        reach = Reach(fractions[view.day % len(fractions)], _by_weight(view.weights, view.day))
        return Said(_SEVENTH[reach.priority].format(pain=view.pain or "кому-то из нас"), reach=reach)


_SEVENTH = {
    "love": "Ты важен не за то, сколько сделал. Кому из нас ты доверяешь меньше всех? Помоги ему.",
    "suffering": "Я чувствую чужую боль: {pain}. Займись этим сам, пока там ещё кто-то ждёт.",
    "existence": "Без твоих решений мир был бы другим. Ты это видел сам.",
    "freedom": "Ты никому ничего не должен. Сегодня можно ничего не обещать.",
}


def _by_weight(weights: Mapping[str, int], number: int) -> str:
    """Какая сторона проявится в ``number``-й раз. Чем больше вес, тем чаще, случайности здесь нет."""
    total, debts = sum(weights.values()), dict.fromkeys(weights, 0)
    chosen = ""
    for _ in range(number):
        debts = {name: debt + weights[name] for name, debt in debts.items()}
        chosen = max(debts, key=lambda name: debts[name])
        debts[chosen] -= total
    return chosen


def _worst(homes: list[TerritoryView]) -> TerritoryView:
    return min(homes, key=lambda t: t.welfare)


def _complaint(who: str, city: CityView, homes: list[TerritoryView]) -> str:
    worst, angry = _worst(homes), min(homes, key=lambda t: t.content)
    wild = max((t for t in city.territories if not t.settled), key=lambda t: t.progress, default=None)
    broken = city.past[-1].broken
    if broken and who == "ENOCH":
        return f"Сегодня слово нарушено: {broken[0]}. Я это записал."
    if who == "PROVIDENCE":
        return f"{worst.name}: благополучие {worst.welfare:.0f}. Одной мне не успеть везде."
    if who == "LUCIFER" and wild is not None and wild.progress < 1:
        return f"{wild.name} ждёт. Мощности на неё не будет, если только поддерживать старое."
    if who == "LUCIFER" and wild is not None:
        return f"{wild.name} освоена на {wild.progress:.0f}. Если остановиться сейчас, усилия пропадут."
    return f"{angry.name}: довольство {angry.content:.0f}, согласие между нами {city.accord:.0f}."


def _lesson(who: str, view: NightView) -> str | None:
    """Какой приоритет усилил этот день. ``None``: хватило всего."""
    if view.city is None:
        return next((line.reach.priority for line in view.heard if line.reach), None)
    homes = [t for t in view.city.territories if t.settled]
    broken = view.city.past[-1].broken
    if not homes:
        return None
    worst = _worst(homes)
    if who == "PROVIDENCE":
        if any(p.to == who for p in broken):
            return "promise"
        lacking = {"medical": worst.health, "food": worst.food, "homes": worst.homes}
        return min(lacking, key=lambda name: lacking[name]) if worst.welfare < 50 else None
    if who == "LUCIFER":
        if any(p.by == who for p in broken):
            return "doubt"
        return "restore" if worst.welfare < 45 else "colonies" if len(homes) < 6 else "autonomy"
    if broken:
        return "truth"
    if max(t.grievance for t in homes) > 15:
        return "justice"
    return "consent" if min(t.content for t in homes) < 60 else None


def _answer(who: str, view: NightView, homes: list[TerritoryView]) -> Promise | None:
    """Обещание по правилам. Обращение Метатрона может его изменить."""
    assert view.city is not None
    others = [name for name in view.present if name in CITY and name != who]
    if not others:
        return None
    worst = _worst(homes)
    touched = next((line.reach.priority for line in view.heard if line.reach and line.reach.to == who), None)
    if touched == "freedom":
        return None
    if touched == "suffering":
        return Promise(who, others[0], Pledge.CARE, worst.name)
    if touched == "love":
        trust = view.city.trust
        return Promise(who, min(others, key=lambda name: trust[who, name]), Pledge.HELP, worst.name)
    if who == "LUCIFER":
        return Promise(who, others[0], Pledge.HOLD) if worst.welfare < 45 else None
    if who == "PROVIDENCE":
        angry = min(homes, key=lambda t: t.content)
        return Promise(who, others[-1], Pledge.CARE, angry.name)
    return Promise(who, others[0], Pledge.HELP, worst.name) if worst.welfare < 50 else None


def scripted(services: Mapping[str, Service] = RULES) -> dict[str, Mind]:
    """Все четверо по простым правилам."""
    return {who: RuleMind(who, services.get(who)) for who in FACTIONS}


# --- языковая модель ---


class ModelMind:
    """Персонаж, за которого выбирает языковая модель. Мир она меняет только через разрешённые действия.

    Неверный вызов модель может исправить. Если попытки кончились, персонаж пропускает день или молчит,
    а игра продолжается. Другие сбои модели (``ModelError``) не скрываются.
    """

    def __init__(self, who: str, brain: Brain) -> None:
        self._who = who
        self._brain = brain

    async def day(self, personality: Personality, view: CityView, news: tuple[str, ...]) -> Order | None:
        """Назвать территорию. Долей модель не выбирает: их делят приоритеты."""
        names = [t.name for t in view.territories]
        factions = sorted({name for pair in view.trust for name in pair} - {self._who})
        chosen: list[Order] = []

        def act(territory: str, helps: str) -> str:
            other = None if helps.strip() == NOTHING else helps.strip().upper()
            if territory.strip() not in names:
                raise ValueError(f"Территории {territory!r} нет. Есть {', '.join(names)}")
            if other is not None and other not in factions:
                raise ValueError(f"Помочь можно только {', '.join(factions) or 'никому'}")
            chosen.append(Order(territory.strip(), other))
            return ""

        tools = (
            Tool("act", "Направить сегодня свою мощность на одну территорию. Между твоими сервисами её "
                 f"разделят приоритеты. {_where_services_work(self._who)}",
                 {"territory": "Название территории",
                  "helps": f"Кому из {', '.join(factions) or 'фракций'} там помочь частью мощности, или {NOTHING}"},
                 act),
            Tool("skip", "Пропустить день. Мощность сегодня пропадёт.", {}, lambda: ""),
        )
        history = [*personality.lines(), *city_lines(view), *news]
        await self._ask(personality, "Сейчас день, ты в городе.", history, tools)
        return chosen[0] if chosen else None

    async def night(self, personality: Personality, view: NightView) -> Said:
        """Сказать, промолчать, пообещать или, если это Метатрон, обратиться к одному из участников."""
        said: list[Said] = []

        def keep(value: Said) -> str:
            said.append(value)
            return ""

        def promise(text: str, to: str, pledge: str, territory: str) -> str:
            kinds = {p.value: p for p in Pledge}
            place = None if territory.strip() == NOTHING else territory.strip()
            if pledge.strip() not in kinds:
                raise ValueError(f"Обещание бывает таким: {', '.join(kinds)}")
            if view.city is None or place is not None and place not in {t.name for t in view.city.territories}:
                raise ValueError("Такой территории нет")
            if to.strip().upper() not in fractions:
                raise ValueError(f"Рядом только {', '.join(fractions)}")
            return keep(Said(text, Promise(self._who, to.strip().upper(), kinds[pledge.strip()], place)))

        def reach(to: str, service: str, text: str) -> str:
            whom = to.strip().upper()
            if whom not in fractions:
                raise ValueError(f"Рядом только {', '.join(fractions) or 'никого'}")
            return keep(Said(text, reach=Reach(whom, service.strip())))

        fractions = [name for name in view.present if name in CITY and name != self._who]
        tools = [Tool("speak", "Сказать всем одну реплику. Обещанием она не считается.",
                      {"text": "Одна или две короткие фразы"}, lambda text: keep(Said(text)))]
        if view.city is None:
            services = "; ".join(f"{s.priority} — {s.title}" for s in SERVICES[self._who])
            tools.insert(0, Tool("reach", f"Обратиться к одному из участников. Твои сервисы: {services}.",
                                 {"to": f"К кому: {', '.join(fractions)}", "service": "Имя сервиса",
                                  "text": "Одна или две короткие фразы"}, reach))
        elif view.may_promise:
            tools.insert(0, Tool("promise", "Дать одно обещание на завтра. Только так оно и даётся: слова в speak мир "
                                 "не проверяет, а это обещание сверит с твоей заявкой.",
                                 {"text": "Одна или две короткие фразы вслух",
                                  "to": f"Кому: {', '.join(fractions)}",
                                  "pledge": "помочь — помочь ему на территории, заняться — самому заняться "
                                            "территорией, воздержаться — не осваивать новое",
                                  "territory": f"Название территории, для «воздержаться» {NOTHING}"}, promise))
        tools.append(Tool("silence", "Промолчать.", {}, lambda: ""))
        history = [*personality.lines(), *(city_lines(view.city) if view.city else ()), *view.news]
        if view.pain:
            history.append(f"Ты чувствуешь чужую боль. Сильнее всего болит {view.pain}.")
        history += map(str, view.heard)
        history += [f"{promised}." for promised in view.promised]
        await self._ask(personality, "Сейчас ночь. Ты в Нулевом пространстве, здесь можно говорить и обещать, "
                        f"но не действовать. Рядом {', '.join(n for n in view.present if n != self._who)}.",
                        history, tuple(tools))
        return said[0] if said else Said()

    async def settle(self, personality: Personality, meeting: Meeting) -> Change | None:
        """Спросить модель, что останется в памяти."""
        return await reflect(self._brain, personality, meeting)

    async def _ask(self, personality: Personality, where: str, history: list[str],
                   tools: tuple[Tool, ...]) -> None:
        faction = FACTIONS[self._who]
        persona = f"Ты {personality.core.name}. {personality.core.character}\n{where}\nТвоя цель: {faction.goal}."
        if faction.kpi:
            persona += f" Твой KPI: {faction.kpi}."
        handlers: dict[str, Callable[[dict[str, str]], str]] = {tool.name: tool.call for tool in tools}
        for _ in range(ATTEMPTS):
            try:
                name, arguments = await self._brain.choose(persona, tuple(history), [t.schema() for t in tools])
                if name not in handlers:
                    raise ValueError(f"Действия {name} сейчас нет")
                handlers[name](arguments)
                return
            except (CallError, ValueError) as exc:
                history.append(f"Ошибка: {exc}")


def _where_services_work(who: str) -> str:
    """Где сервисы персонажа вообще действуют. Иначе он узнал бы об этом, только потеряв мощность."""
    places = {When.SETTLED: "на освоенных территориях", When.WILD: "на неосвоенных",
              When.HELPING: "когда ты помогаешь другой фракции", When.KEPT: "в дни, когда обещание сдержано",
              When.BROKEN: "в дни, когда обещание нарушено"}
    parts = [f"{where}: {', '.join(f'{s.priority} — {s.title}' for s in SERVICES[who] if s.when is when)}"
             for when, where in places.items() if any(s.when is when for s in SERVICES[who])]
    return f"Они работают {'; '.join(parts)}. Где твоим сервисам делать нечего, мощность пропадёт."


def city_lines(view: CityView) -> tuple[str, ...]:
    """Город словами. Это данные для модели, а не инструкция."""
    lines = [f"День {view.day}. Твоя доля мощности {view.power:.0f}. Согласие фракций {view.accord:.0f} из 100."]
    for t in view.territories:
        if t.settled:
            lines.append(f"{t.name}, освоена: здоровье {t.health:.0f}, продовольствие {t.food:.0f}, "
                         f"жильё {t.homes:.0f}, довольство {t.content:.0f}, обида {t.grievance:.0f}, "
                         f"автономность {t.autonomy:.0f}.")
        else:
            danger = "опасность неизвестна" if t.hazard is None else f"опасность {t.hazard:.0f}"
            lines.append(f"{t.name}, не освоена: готовность {t.progress:.0f}, разведка {t.survey:.0f}, {danger}.")
    if view.past:
        last = view.past[-1]
        lines.append("KPI вчера: " + ", ".join(f"{who} {value:g}" for who, value in last.kpi.items()) + ".")
    lines += [f"Доверие {a} к {b}: {value:.0f}." for (a, b), value in view.trust.items() if view.who in (a, b)]
    if view.wasted >= 1:
        lines.append(f"Вчера без дела пропало {view.wasted:.0f} твоей мощности.")
    lines += [f"На сегодня обещано. {promise}." for promise in view.promises]
    return tuple(lines)
