"""Дни в городе и ночи в Нулевом пространстве: что переходит из мира в мир и что остаётся в памяти."""

import asyncio
import json

import pytest

from kenosis.cli import main
from kenosis.city.factions import CITY, FACTIONS
from kenosis.city.life import TwoWorlds, live
from kenosis.city.minds import METATRON, ModelMind, Reach, RuleMind, Said, scripted
from kenosis.city.model import Order, Pledge, Promise
from kenosis.city.services import RULES
from kenosis.clocks import run_virtual
from kenosis.llm import CallError
from kenosis.space import Access
from kenosis.stage import Stage

ALL = (*CITY, METATRON)


def lived(seed=3, days=10, minds=None, lines=None):
    async def main():
        worlds = TwoWorlds(seed, minds or scripted(), Stage((lines if lines is not None else []).append))
        await worlds.run(days)
        return worlds

    return run_virtual(main())


class Watched(RuleMind):
    """Скриптовый персонаж, который запоминает, что ему показали."""

    def __init__(self, who, order=None):
        super().__init__(who)
        self.order = order
        self.days, self.nights = [], []

    async def day(self, personality, view, news):
        self.days.append((view, news))
        return self.order or await super().day(personality, view, news)

    async def night(self, personality, view):
        self.nights.append(view)
        return await super().night(personality, view)


# --- прогон целиком ---


def test_ten_days_are_reproducible():
    first, second = lived(lines=(a := [])), lived(lines=(b := []))
    assert a == b and first.history == second.history and first.nights == second.nights
    assert len(first.history.reports) == len(first.nights) == 10
    assert lived(4).history != first.history


def test_all_four_meet_but_only_factions_act_in_the_city():
    worlds = lived()
    assert all({line.who for line in night.lines} == set(ALL) for night in worlds.nights)
    assert all(METATRON not in r.turn.orders and METATRON not in r.power for r in worlds.history.reports)
    assert all(p.by in CITY for night in worlds.nights for p in night.promises)


def test_metatron_does_not_see_the_city_and_nobody_shows_him_a_score():
    minds = {who: Watched(who) for who in ALL}
    lived(days=4, minds=minds)
    assert not minds[METATRON].days
    assert all(view.city is None and view.pain for view in minds[METATRON].nights)
    assert all(view.city is not None and view.pain is None for view in minds["ENOCH"].nights)
    assert FACTIONS[METATRON].kpi is None


def test_priorities_and_memories_grow_from_what_was_lived():
    worlds = lived()
    for who in ALL:
        person = worlds.personality(who)
        assert 0 < len(person.memories) <= 7
        assert dict(person.priorities) != FACTIONS[who].priorities
        assert all(1 <= weight <= 20 for weight in person.priorities.values())


def test_changed_priorities_reach_the_next_day():
    minds = {who: Watched(who) for who in ALL}
    worlds = lived(days=5, minds=minds)
    weights = [dict(view.weights) for view, _ in minds["LUCIFER"].days]
    assert weights[0] == FACTIONS["LUCIFER"].priorities and weights[-1] != weights[0]
    assert worlds.history.reports[-1].turn.weights["LUCIFER"] == weights[-1]


# --- одновременность ---


def test_everyone_decides_before_anyone_is_heard():
    """Никто не видит чужого решения этого дня и реплик этого круга, даже если отвечает последним."""

    class Slow(Watched):
        async def day(self, personality, view, news):
            await asyncio.sleep(5)
            return await super().day(personality, view, news)

        async def night(self, personality, view):
            await asyncio.sleep(5)
            return await super().night(personality, view)

    quick = {who: Watched(who) for who in ALL}
    late = {**quick, "ENOCH": Slow("ENOCH")}
    a, b = lived(days=3, minds=quick), lived(days=3, minds=late)
    assert a.history == b.history and a.nights == b.nights
    for view, _ in late["ENOCH"].days:
        assert all(day.day < view.day for day in view.past)
    assert all(not view.heard for view in late["ENOCH"].nights if view.circle == 1)


# --- обещания переходят из океана в город ---


def test_promise_of_the_night_is_checked_the_next_day():
    word = Promise("PROVIDENCE", "ENOCH", Pledge.CARE, "Порт")

    class Giver(Watched):
        async def night(self, personality, view):
            return Said("Обещаю.", word) if view.may_promise and view.day == 1 else Said()

    honest = {**scripted(), "PROVIDENCE": Giver("PROVIDENCE", Order("Порт"))}
    liar = {**scripted(), "PROVIDENCE": Giver("PROVIDENCE", Order("Мыс"))}
    kept, broken = (lived(days=2, minds=m).history.reports[1] for m in (honest, liar))
    assert word in kept.kept and word in broken.broken
    assert kept.after.trust["ENOCH", "PROVIDENCE"] > broken.after.trust["ENOCH", "PROVIDENCE"]


def test_one_promise_a_night_from_each_faction_and_none_on_the_last():
    worlds = lived()
    for night in worlds.nights:
        assert len({p.by for p in night.promises}) == len(night.promises)
    assert any(night.promises for night in worlds.nights) and not worlds.nights[-1].promises


def test_someone_elses_promise_is_not_accepted():
    class Forger(Watched):
        async def night(self, personality, view):
            return Said("За Еноха.", Promise("ENOCH", "PROVIDENCE", Pledge.CARE, "Порт")) if view.may_promise else Said()

    with pytest.raises(ValueError):
        lived(days=2, minds={**scripted(), "LUCIFER": Forger("LUCIFER")})


# --- Метатрон ---


@pytest.mark.parametrize(("priority", "expected"), [("freedom", None), ("suffering", Pledge.CARE)])
def test_metatron_changes_what_a_faction_promises(priority, expected):
    class Touch(RuleMind):
        async def night(self, personality, view):
            return Said("Послушай.", reach=Reach("LUCIFER", priority)) if view.circle == 1 else Said()

    worlds = lived(days=1 + 1, minds={**scripted(), METATRON: Touch(METATRON)})
    mine = next((p for p in worlds.nights[0].promises if p.by == "LUCIFER"), None)
    assert mine is None if expected is None else mine is not None and mine.pledge is expected


def test_only_metatron_can_reach():
    class Pretender(RuleMind):
        async def night(self, personality, view):
            return Said("Я", reach=Reach("ENOCH", "love"))

    with pytest.raises(ValueError):
        lived(days=1, minds={**scripted(), "LUCIFER": Pretender("LUCIFER")})


# --- память и сцена ---


def test_witnesses_share_keys_and_own_consequences_are_private():
    worlds = lived(days=6)
    seen = {who: {r.key: r.text for r in worlds.meetings[who][-1].events} for who in ALL}
    common = seen["PROVIDENCE"].keys() & seen["ENOCH"].keys()
    assert common and all(seen["PROVIDENCE"][k] == seen["ENOCH"][k] for k in common)
    mine = [text for key, text in seen["LUCIFER"].items() if key not in common]
    assert any("Без твоего решения" in text for text in mine)
    assert not any("Без твоего решения" in text for text in seen[METATRON].values())


def test_every_night_is_a_new_ocean_and_it_is_closed_in_the_morning():
    worlds = lived(days=3)
    refs = [night.ref for night in worlds.nights]
    assert len(set(refs)) == 3
    for ref in refs:
        space = worlds.world.directory.recall(ref)
        assert space is not None and space.access is Access.CLOSED and not space.members
    assert all(not worlds.world.links[who].adapter.subject.ark.is_linked(refs[-1]) for who in ALL)


def test_a_failure_leaves_nobody_in_the_ocean():
    class Broken(RuleMind):
        async def night(self, personality, view):
            raise RuntimeError("сбой")

    kept = []

    async def main():
        worlds = TwoWorlds(1, {**scripted(), "ENOCH": Broken("ENOCH")}, Stage(lambda _: None))
        kept.append(worlds)
        with pytest.raises(RuntimeError):
            await worlds.run(1)

    run_virtual(main())
    assert all(not s.members for s in [kept[0].world.directory.recall(kept[0].ocean)])


@pytest.mark.parametrize("cast", [("PROVIDENCE", "LUCIFER"), ("ENOCH", METATRON)])
def test_smaller_casts_live_too(cast):
    worlds = lived(days=3, minds={who: RuleMind(who) for who in cast})
    assert worlds.history.now.factions == tuple(w for w in cast if w in CITY)


# --- языковая модель ---


class Brain:
    """Отвечает по имени доступного действия и записывает, что ей показали."""

    def __init__(self, answers):
        self.answers, self.requests = answers, []

    async def choose(self, persona, history, tools):
        names = [t["function"]["name"] for t in tools]
        self.requests.append((persona, history, names))
        for name in names:
            if self.answers.get(name):
                answer = self.answers[name].pop(0)
                if answer is None:
                    raise CallError("модель")
                return name, answer
        return names[-1], {}


SETTLE = dict(remember="-", forget="-", priority="-", direction="-", because="-")


def test_model_names_the_territory_and_never_the_shares():
    brain = Brain({"act": [{"territory": "Порт", "helps": "-"}], "settle": [SETTLE]})
    worlds = lived(days=1, minds={**scripted(), "PROVIDENCE": ModelMind("PROVIDENCE", brain)})
    assert worlds.history.reports[0].turn.orders["PROVIDENCE"] == Order("Порт")
    persona, history, names = brain.requests[0]
    assert names == ["act", "skip"] and FACTIONS["PROVIDENCE"].goal in persona
    assert any("Порт" in line for line in history)


def test_wrong_calls_are_explained_and_then_the_day_is_skipped():
    wrong = [{"territory": "Атлантида", "helps": "-"}, None, {"territory": "Порт", "helps": "METATRON"}]
    brain = Brain({"act": wrong, "settle": [SETTLE]})
    lines = []
    worlds = lived(days=1, minds={**scripted(), "PROVIDENCE": ModelMind("PROVIDENCE", brain)}, lines=lines)
    assert "PROVIDENCE" not in worlds.history.reports[0].turn.orders
    assert "Атлантида" in brain.requests[1][1][-1]
    assert sum(names[0] == "act" for _, _, names in brain.requests) == 3


def test_model_promises_and_metatron_reaches_by_tools():
    promise = {"text": "Обещаю", "to": "ENOCH", "pledge": "заняться", "territory": "Порт"}
    her = Brain({"promise": [promise]})
    his = Brain({"reach": [{"to": "PROVIDENCE", "service": "love", "text": "Я с тобой"}]})
    worlds = lived(days=2, minds={**scripted(), "PROVIDENCE": ModelMind("PROVIDENCE", her),
                                  METATRON: ModelMind(METATRON, his)})
    assert Promise("PROVIDENCE", "ENOCH", Pledge.CARE, "Порт") in worlds.nights[0].promises
    assert any(line.reach == Reach("PROVIDENCE", "love") for line in worlds.nights[0].lines)
    assert not any("act" in names or "promise" in names for _, _, names in his.requests)
    assert not any("KPI" in line for _, history, _ in his.requests for line in history)


def test_model_learns_where_its_services_work_and_what_was_wasted():
    brain = Brain({"act": [{"territory": "Плато", "helps": "-"}, None, None, None], "settle": [SETTLE] * 2})
    seen = []

    class Reader(Brain):
        async def choose(self, persona, history, tools):
            seen.extend(t["function"]["description"] for t in tools)
            return await brain.choose(persona, history, tools)

    worlds = lived(days=2, minds={**scripted(), "PROVIDENCE": ModelMind("PROVIDENCE", Reader({}))})
    assert worlds.history.reports[0].idle["PROVIDENCE"] > 0  # Плато ещё не освоено
    assert any("на освоенных территориях: medical" in text and "мощность пропадёт" in text for text in seen)
    assert any("Обещанием она не считается" in text for text in seen)
    second_morning = next(h for _, h, names in brain.requests[1:] if "act" in names)
    assert any("Вчера без дела пропало" in line for line in second_morning)


def test_reaching_someone_absent_is_explained_not_fatal():
    his = Brain({"reach": [{"to": "LUCIFER", "service": "love", "text": "Где ты?"}]})
    worlds = lived(days=1, minds={"ENOCH": RuleMind("ENOCH"), METATRON: ModelMind(METATRON, his)})
    assert not any(line.reach for line in worlds.nights[0].lines)
    assert any("Рядом только ENOCH" in history[-1] for _, history, _ in his.requests)


# --- запуск ---


def test_command_runs_locally_by_default(capsys, monkeypatch):
    monkeypatch.setattr("kenosis.ollama.OllamaModel._chat", lambda *_: pytest.fail("запрос к модели"))
    assert main(["city", "--days", "2", "--seed", "5", "--color", "never"]) == 0
    first = capsys.readouterr().out
    assert "День 2" in first and all(who in first for who in ALL)
    main(["city", "--days", "2", "--seed", "5", "--color", "never"])
    assert capsys.readouterr().out == first


def test_command_offers_only_local_models(monkeypatch, capsys):
    asked = []

    def chat(self, messages, schema=None):
        asked.append(self.model)
        names = [call["properties"]["name"]["const"] for call in schema["anyOf"]]
        name = next(n for n in ("skip", "silence", "settle") if n in names)
        return json.dumps({"name": name, "arguments": SETTLE if name == "settle" else {}})

    monkeypatch.setattr("kenosis.ollama.OllamaModel._chat", chat)
    assert main(["city", "--days", "1", "--ollama", "--model", "mine:1b"]) == 0
    assert set(asked) == {"mine:1b"}
    for wrong in (["--model", "mine:1b"], ["--live"], ["--days", "0"], ["--ollama", "--model", "big:cloud"]):
        with pytest.raises(SystemExit):
            main(["city", *wrong])
    capsys.readouterr()


def test_services_are_replaceable_one_by_one():
    class Always:
        def decide(self, view):
            return Order("Мыс")

    minds = scripted({**RULES, "ENOCH": Always()})
    worlds = lived(days=2, minds=minds)
    assert all(r.turn.orders["ENOCH"] == Order("Мыс") for r in worlds.history.reports)


def test_live_returns_the_whole_run():
    worlds = asyncio.run(live(Stage(lambda _: None), seed=1, days=1))
    assert len(worlds.history.reports) == 1
