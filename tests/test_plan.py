"""Сценарий ведущего: проверка, хранение и то, как он доходит до участников."""

import json

import pytest

from kenosis.cli import main
from kenosis.clocks import run_virtual
from kenosis.observe.director import Director
from kenosis.observe.pace import Pace
from kenosis.observe.plan import Cue, Part, Plan, PlanError, PlanStore, Thing
from kenosis.observe.session import Observation
from kenosis.stage import Stage


LANTERN = Plan(
    "Фонарь",
    parts=(Part("Альфа", "Ищи фонарь."), Part("Бета", "Прочти записку.")),
    premise="Туман над водой.",
    things=(Thing("фонарь", "стоит на камне, не горит"), Thing("записка", "намокла")),
    cues=(Cue(30, "Мигнул свет."), Cue(90, "/раскол")),
    ceiling=3,
)


@pytest.mark.parametrize("plan", [Plan(), Plan(ark=True), LANTERN])
def test_file_keeps_the_whole_plan(plan, tmp_path):
    store = PlanStore(tmp_path / "simulations")
    path = store.save(plan)
    assert store.load(path) == plan and store.titles() == {path.stem: path}


@pytest.mark.parametrize(("fields", "reason"), [
    ({"title": " "}, "Название"),
    ({"parts": ()}, "участников"),
    ({"parts": (Part("А"), Part("а"))}, "уже занято"),
    ({"parts": (Part("А Б"),)}, "не подходит"),
    ({"things": (Thing("Ковчег", "сундук"),)}, "не представима"),
    ({"things": (Thing("альфа", "двойник"),)}, "субъект"),
    ({"things": (Thing("маяк", "тёмный"), Thing("Маяк", "горит"))}, "дважды"),
    ({"cues": (Cue(-1, "Снег"),)}, "время"),
    ({"cues": (Cue(5, ""),)}, "Событие"),
    ({"ceiling": 5}, "Потолок"),
    ({"limit": 0}, "Предел"),
])  # fmt: skip
def test_impossible_plan_is_explained(fields, reason):
    with pytest.raises(PlanError, match=reason):
        Plan(**fields)


@pytest.mark.parametrize("text", [
    "", "[]", "{", '{"titel": "А"}', '{"parts": "Альфа"}', '{"parts": ["Альфа"]}', '{"parts": [{}]}',
    '{"ceiling": "1"}', '{"ceiling": true}', '{"limit": 1.5}', '{"cues": [{"after": "3", "line": "Снег"}]}',
])  # fmt: skip
def test_broken_file_is_refused_with_a_reason(text):
    with pytest.raises(PlanError):
        Plan.from_json(text)


def test_save_does_not_silently_overwrite(tmp_path):
    store = PlanStore(tmp_path)
    plan = Plan("Мой мир")
    store.save(plan)
    with pytest.raises(PlanError, match="уже есть"):
        store.save(plan)
    store.save(Plan(plan.title, limit=3), replace=True)
    assert store.load(store.path(plan.title)).limit == 3


def test_title_cannot_escape_the_folder(tmp_path):
    assert PlanStore(tmp_path).path("../../чужое").parent == tmp_path


class Listener:
    def __init__(self):
        self.histories = []

    async def respond(self, history):
        self.histories.append(history)
        return None


def test_voices_get_their_own_role_and_the_common_setting():
    a, b = Listener(), Listener()

    async def scene():
        session = Observation(Stage(lambda _: None), (a, b), setting=LANTERN.setting, pace=Pace(1, 2))
        await session.run_rounds()

    run_virtual(scene())
    role = LANTERN.parts[0].role
    assert role in a.histories[0][0] and role not in str(b.histories)
    for voice in (a, b):
        assert f"Среда: {LANTERN.premise}" in voice.histories[0]
        assert "«фонарь»: стоит на камне, не горит" in voice.histories[0][0]


def test_cues_come_in_time_and_may_be_commands():
    output, moments = [], {}

    async def scene():
        import asyncio

        session = Observation(Stage(output.append), (Listener(), Listener()), pace=Pace(1, 60))
        session.space.on_event.subscribe(
            lambda event: moments.setdefault(event.description, asyncio.get_running_loop().time()))

        async def ask():
            await asyncio.Event().wait()  # ведущий молчит, сеанс закончит сценарий

        start = asyncio.get_running_loop().time()
        await Director(session, (Cue(30, "/раскол"), Cue(10, "Снег"), Cue(40, "/выход"))).run(ask)
        return session, asyncio.get_running_loop().time() - start

    session, lasted = run_virtual(scene())
    snow = next(e for e in session.space.events if e.description == "Снег")
    assert snow.event_id.startswith("EXTERNAL-") and not snow.outside  # по сценарию говорит среда, а не ведущий
    assert moments["Снег"] == pytest.approx(10, abs=0.1) and lasted == pytest.approx(40, abs=0.5)
    assert str(session.space.integrity) == "DEGRADED"


def test_cli_runs_a_saved_plan(tmp_path, capsys):
    path = PlanStore(tmp_path).save(Plan("Маяк", premise="Маяк молчит.", things=(Thing("маяк", "тёмный"),)))
    assert main(["observe", "--plan", str(path), "--rounds", "1"]) == 0
    output = capsys.readouterr().out
    assert "── Маяк ──" in output and "Среда: Маяк молчит." in output


@pytest.mark.parametrize(("options", "reason"), [
    (["Гамма"], "задаёт сам сценарий"), (["--level", "2"], "задаёт сам сценарий"),
    (["--rounds", "1"], "уберите --rounds"),
])  # fmt: skip
def test_cli_explains_conflicts_with_a_plan(options, reason, tmp_path, capsys):
    path = PlanStore(tmp_path).save(LANTERN)
    with pytest.raises(SystemExit) as error:
        main(["observe", "--plan", str(path), *options])
    assert error.value.code == 2 and reason in capsys.readouterr().err


def test_missing_and_broken_files_are_usage_errors(tmp_path, capsys):
    (tmp_path / "bad.json").write_text(json.dumps({"parts": []}), encoding="utf-8")
    for name in ("none.json", "bad.json"):
        with pytest.raises(SystemExit) as error:
            main(["observe", "--plan", str(tmp_path / name)])
        assert error.value.code == 2
