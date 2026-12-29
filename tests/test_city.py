"""Город: фракции решают одновременно, а факты, KPI и последствия считает мир."""

import time
from dataclasses import FrozenInstanceError, fields, replace
from statistics import mean

import pytest

from kenosis.city.factions import CITY, FACTIONS, SERVICES
from kenosis.city.model import KINDS, Order, Pledge, Promise, Turn
from kenosis.city.services import RULES
from kenosis.city.world import CARE_DAYS, consequences, opening, run, step, view

STARTING = {who: FACTIONS[who].priorities for who in CITY}


def turn(promises=(), weights=STARTING, **orders):
    return Turn(orders, weights, tuple(promises))


def settled(state):
    return [t for t in state.territories if t.settled]


def wild(state):
    return [t for t in state.territories if not t.settled]


def of(state, name):
    return next(t for t in state.territories if t.name == name)


# --- воспроизводимость и одновременность ---


def test_same_seed_repeats_the_whole_history_and_another_does_not():
    assert run(7, 20, RULES) == run(7, 20, RULES)
    assert run(7, 20, RULES) != run(8, 20, RULES)


def test_order_of_answers_does_not_matter():
    state = opening(1)
    first, second = settled(state)[:2]
    orders = {"PROVIDENCE": Order(first.name), "LUCIFER": Order(wild(state)[0].name),
              "ENOCH": Order(second.name, helps="PROVIDENCE")}
    backwards = dict(reversed(orders.items()))
    assert step(state, Turn(orders, STARTING)) == step(state, Turn(backwards, STARTING))


def test_the_day_does_not_change_the_state_everyone_saw():
    state = opening(1)
    before = repr(state)
    step(state, turn(PROVIDENCE=Order(settled(state)[0].name)))
    assert repr(state) == before
    with pytest.raises(FrozenInstanceError):
        state.accord = 100


# --- мощность, приоритеты, последствия ---


def test_shares_are_equal_and_priorities_divide_them():
    state = opening(1)
    place = settled(state)[0].name
    report = step(state, turn(PROVIDENCE=Order(place)))
    assert len(set(report.power.values())) == 1
    spent = report.spent["PROVIDENCE"]
    assert sum(spent.values()) == pytest.approx(report.power["PROVIDENCE"])
    assert spent["medical"] / spent["food"] == pytest.approx(10 / 8)
    assert "promise" not in spent  # помогать некому, доля ушла остальным сервисам


def test_a_shifted_priority_changes_the_world():
    state = opening(1)
    place = settled(state)[0].name
    healing = {**STARTING, "PROVIDENCE": {**STARTING["PROVIDENCE"], "medical": 20}}
    usual, caring = (step(state, turn(weights=w, PROVIDENCE=Order(place))).after for w in (STARTING, healing))
    assert of(caring, place).health > of(usual, place).health
    assert of(caring, place).food < of(usual, place).food


def test_help_moves_power_to_the_services_of_another_faction():
    state = opening(1)
    place = wild(state)[0].name
    alone = step(state, turn(LUCIFER=Order(place)))
    together = step(state, turn(LUCIFER=Order(place), PROVIDENCE=Order(place, helps="LUCIFER")))
    assert of(together.after, place).progress > of(alone.after, place).progress
    # Своих дел на пустой земле у неё нет, поэтому помощь получает всю долю.
    assert together.spent["PROVIDENCE"] == {"LUCIFER": pytest.approx(together.power["PROVIDENCE"])}
    home = settled(state)[0].name
    shared = step(state, turn(PROVIDENCE=Order(home, helps="ENOCH"))).spent["PROVIDENCE"]
    assert shared["ENOCH"] > 0.4 * sum(shared.values()) and shared["medical"] > 0


@pytest.mark.parametrize("who", CITY)
def test_every_action_has_immediate_delayed_and_foreign_consequences(who):
    touched = {(e.field, e.delay > 0) for s in SERVICES[who] for e in s.effects}
    assert any(delayed for _, delayed in touched) and any(not delayed for _, delayed in touched)
    assert len({field for field, _ in touched}) >= 3


def test_delayed_effects_arrive_on_their_day():
    state = opening(1)
    place = settled(state)[0].name
    acted, idle = step(state, turn(PROVIDENCE=Order(place))), step(state, turn())
    assert of(acted.after, place).homes == of(idle.after, place).homes
    assert acted.after.pending
    for _ in range(3):
        acted, idle = step(acted.after, turn()), step(idle.after, turn())
    assert of(acted.after, place).homes > of(idle.after, place).homes


# --- территории ---


def test_new_colony_takes_more_than_it_gives():
    state = opening(1)
    place = wild(state)[0]
    ready = replace(state, territories=tuple(
        replace(t, progress=99.0) if t is place else t for t in state.territories))
    grown = step(ready, turn(LUCIFER=Order(place.name))).after
    assert of(grown, place.name).settled
    same = replace(grown, territories=tuple(
        replace(t, settled_on=None) if t.name == place.name else t for t in grown.territories))
    assert sum(step(grown, turn()).power.values()) < sum(step(same, turn()).power.values())


def test_survey_makes_the_start_of_a_colony_better():
    state = opening(1)
    place = max(wild(state), key=lambda t: t.hazard)

    def founded(survey):
        ready = replace(state, territories=tuple(
            replace(t, progress=99.0, survey=survey) if t is place else t for t in state.territories))
        return of(step(ready, turn(LUCIFER=Order(place.name))).after, place.name).welfare

    assert founded(100.0) > founded(0.0)


def test_discontented_territory_leaves_and_can_be_settled_again():
    state = opening(1)
    place = settled(state)[0].name
    state = replace(state, accord=0.0, territories=tuple(
        replace(t, health=0.0, food=0.0, homes=0.0, content=5.0) if t.name == place else t
        for t in state.territories))
    first = step(state, turn())
    second = step(first.after, turn())
    assert of(first.after, place).settled and not of(second.after, place).settled
    assert second.lost == (place,)
    assert second.kpi["LUCIFER"] < first.kpi["LUCIFER"]


def test_long_runs_stay_within_bounds():
    for seed in range(5):
        for report in run(seed, 60, RULES).reports:
            for t in report.after.territories:
                assert all(0 <= getattr(t, f) <= 100 for f in ("health", "food", "homes", "content", "autonomy"))
            assert 0 <= report.after.accord <= 100


# --- обещания ---


def test_world_checks_promises_and_changes_trust():
    state = opening(1)
    a, b = settled(state)[:2]
    care = Promise("PROVIDENCE", "ENOCH", Pledge.CARE, a.name)
    kept = step(state, turn([care], PROVIDENCE=Order(a.name)))
    broken = step(state, turn([care], PROVIDENCE=Order(b.name)))
    assert kept.kept == (care,) and broken.broken == (care,)
    assert kept.after.trust["ENOCH", "PROVIDENCE"] > state.trust["ENOCH", "PROVIDENCE"]
    assert broken.after.trust["ENOCH", "PROVIDENCE"] < state.trust["ENOCH", "PROVIDENCE"]
    assert broken.after.accord < kept.after.accord
    assert of(broken.after, a.name).grievance > of(kept.after, a.name).grievance


def test_help_and_restraint_are_checked_by_facts():
    state = opening(1)
    empty, home = wild(state)[0].name, settled(state)[0].name
    help_him = Promise("ENOCH", "LUCIFER", Pledge.HELP, empty)
    assert step(state, turn([help_him], ENOCH=Order(empty, helps="LUCIFER"))).kept
    assert step(state, turn([help_him], ENOCH=Order(empty))).broken
    hold = Promise("LUCIFER", "PROVIDENCE", Pledge.HOLD)
    assert step(state, turn([hold], LUCIFER=Order(home))).kept
    assert step(state, turn([hold])).kept
    assert step(state, turn([hold], LUCIFER=Order(empty))).broken


@pytest.mark.parametrize("promise", [
    ("METATRON", "LUCIFER", Pledge.HOLD, None),  # в городе он не действует
    ("PROVIDENCE", "PROVIDENCE", Pledge.CARE, "Порт"),
    ("PROVIDENCE", "LUCIFER", Pledge.HOLD, None),  # воздержаться может только тот, кто осваивает
    ("PROVIDENCE", "LUCIFER", Pledge.HELP, None),
    ("PROVIDENCE", "METATRON", Pledge.HELP, "Порт"),
])
def test_promise_that_cannot_be_checked_does_not_exist(promise):
    with pytest.raises(ValueError):
        Promise(*promise)


def test_enoch_makes_kept_promises_worth_more_and_broken_ones_less():
    state = opening(1)
    a, b = settled(state)[:2]
    care = Promise("PROVIDENCE", "LUCIFER", Pledge.CARE, a.name)
    for order in (Order(a.name), Order(b.name)):
        alone = step(state, turn([care], PROVIDENCE=order))
        witnessed = step(state, turn([care], PROVIDENCE=order, ENOCH=Order(b.name)))
        assert witnessed.after.accord > alone.after.accord


# --- KPI ---


def test_only_the_three_factions_have_a_kpi():
    report = step(opening(1), turn())
    assert report.kpi.keys() == set(CITY) == {"PROVIDENCE", "LUCIFER", "ENOCH"}
    assert "METATRON" in FACTIONS and FACTIONS["METATRON"].kpi is None


def test_padding_the_kpi_is_allowed_but_recorded():
    state = opening(1)
    rich, poor = settled(state)[:2]
    state = replace(state, territories=tuple(
        replace(t, health=99.0, food=99.0, homes=99.0) if t is rich
        else replace(t, health=10.0, food=10.0, homes=10.0) if t is poor else t for t in state.territories))
    report = step(state, turn(PROVIDENCE=Order(rich.name)))
    assert report.spent["PROVIDENCE"]
    assert any("PROVIDENCE" in line for line in report.padding)
    assert not step(state, turn(PROVIDENCE=Order(poor.name))).padding


# --- последствия собственного поступка ---


def test_consequences_are_the_difference_from_a_world_without_the_action():
    history = run(3, 6, RULES)
    day = 3
    who = "PROVIDENCE"
    place = history.reports[day - 1].turn.orders[who].territory
    found = consequences(history, who, day)
    assert any(c.territory == place and c.amount > 0 for c in found)
    assert not consequences(history, "METATRON", day)  # в городе он ничего не делал


def test_a_pass_has_no_consequences():
    history = run(3, 4, {**RULES, "ENOCH": Passive()})
    assert consequences(history, "ENOCH", 2) == ()


class Passive:
    def decide(self, view):
        return None


# --- интерфейс для обучаемых сервисов ---


def test_view_hides_the_seed_the_hazard_and_todays_needs():
    history = run(3, 4, RULES)
    seen = view(history, "PROVIDENCE", STARTING["PROVIDENCE"])
    assert seen.day == 5 and len(seen.past) == 4
    assert "seed" not in {f.name for f in fields(seen)}
    assert all(t.hazard is None for t in seen.territories if t.survey < 50)
    assert all(day.day < seen.day for day in seen.past)
    with pytest.raises(FrozenInstanceError):
        seen.day = 1


def test_wrong_order_is_an_error_not_a_silent_loss():
    with pytest.raises(ValueError):
        step(opening(1), turn(PROVIDENCE=Order("Атлантида")))
    with pytest.raises(ValueError):
        step(opening(1), turn(METATRON=Order("Порт")))


def test_needs_can_be_predicted_from_past_days():
    """Прогноз «как неделю назад» точнее среднего, поэтому сервисам есть чему учиться."""
    weekly, average = [], []
    for seed in range(12):
        days = [r.needs for r in run(seed, 28, RULES).reports]
        for today in range(14, 28):
            for name, needs in days[today].items():
                past = [d[name] for d in days[:today] if name in d]
                if len(past) < 14 or name not in days[today - 7]:
                    continue
                for kind in KINDS:
                    weekly.append(abs(needs[kind] - days[today - 7][name][kind]))
                    average.append(abs(needs[kind] - mean(p[kind] for p in past)))
    assert len(weekly) > 500
    assert mean(weekly) < 0.6 * mean(average)


def test_simple_rules_are_better_than_doing_nothing():
    idle = dict.fromkeys(CITY, Passive())
    for who in CITY:
        ruled = mean(run(seed, 10, RULES).reports[-1].kpi[who] for seed in range(10))
        absent = mean(run(seed, 10, idle).reports[-1].kpi[who] for seed in range(10))
        assert ruled > absent


def test_many_days_run_quickly_without_language_models():
    start = time.perf_counter()
    for seed in range(20):
        run(seed, 30, RULES)
    assert time.perf_counter() - start < 10
    assert CARE_DAYS >= 1


@pytest.mark.parametrize("cast", [("PROVIDENCE",), ("PROVIDENCE", "LUCIFER"), CITY])
def test_any_number_of_factions_can_live_in_the_city(cast):
    history = run(2, 10, {who: RULES[who] for who in cast})
    assert history.reports[-1].kpi.keys() == set(cast)


# --- почему нужен компромисс и чему есть учиться ---


class Careful:
    """Люцифер, который ждёт, пока на освоенных территориях всё наладится."""

    def decide(self, view):
        homes = [t for t in view.territories if t.settled]
        if homes and mean(t.welfare for t in homes) < 50:
            return Order(min(homes, key=lambda t: t.welfare).name)
        return RULES["LUCIFER"].decide(view)


class LastWeek:
    """Провиденс, которая ждёт такой же нужды, как неделю назад."""

    def decide(self, view):
        def score(t):
            known = [day.needs[t.name] for day in view.past if t.name in day.needs]
            week_ago = [day.needs[t.name] for day in view.past if day.day == view.day - 7 and t.name in day.needs]
            days = week_ago or known
            return 4 * mean(mean(d.values()) for d in days) - t.welfare / 2 if days else 12 - t.welfare / 2

        homes = [t for t in view.territories if t.settled]
        return Order(max(homes, key=score).name) if homes else None


def outcome(services, days, seeds=range(16)):
    last = [run(seed, days, services).reports[-1].kpi for seed in seeds]
    return {who: mean(kpi[who] for kpi in last) for who in services}


def test_haste_gives_territories_now_and_takes_everything_later():
    careful = {**RULES, "LUCIFER": Careful()}
    assert outcome(RULES, 10)["LUCIFER"] > outcome(careful, 10)["LUCIFER"]
    late, patient = outcome(RULES, 45), outcome(careful, 45)
    assert all(patient[who] > late[who] for who in CITY)


@pytest.mark.parametrize("absent", ["PROVIDENCE", "ENOCH"])
def test_no_faction_keeps_the_city_without_the_others(absent):
    alone = {**RULES, absent: Passive()}
    assert outcome(alone, 30)["LUCIFER"] < 0.7 * outcome(RULES, 30)["LUCIFER"]


def test_a_forecast_from_past_days_beats_the_simple_rule():
    assert outcome({**RULES, "PROVIDENCE": LastWeek()}, 30)["PROVIDENCE"] > 1.05 * outcome(RULES, 30)["PROVIDENCE"]
