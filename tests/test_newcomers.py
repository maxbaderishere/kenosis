"""LCP для любого числа участников и вход новичка в идущую беседу."""

import asyncio
from itertools import product

import pytest

from kenosis.cli import main
from kenosis.learning.sensorium import learned_sensoria, learned_sensorium, understanding
from kenosis.llm import ChatModel
from kenosis.observe.casting import Casting, Voices
from kenosis.observe.demo import Demo
from kenosis.observe.director import Director
from kenosis.observe.launch import observe_session
from kenosis.observe.pace import Pace
from kenosis.observe.session import Observation
from kenosis.qualia.adapter import PlainSensorium
from kenosis.stage import Stage
from kenosis.space import Access

NEWCOMERS = ("Альфа", "Бета", "Гамма", "Дельта")


def test_newcomers_understand_members_and_each_other():
    everyone = {name: learned_sensorium(name) for name in (*learned_sensoria(), *NEWCOMERS)}
    pairs = understanding(everyone)
    assert len(pairs) == 9 * 8
    assert min(pairs.values()) >= 0.9
    for speaker, listener in product(NEWCOMERS, repeat=2):
        for percept in everyone[speaker].neutral("thermal.cold.right_hand"):
            heard = everyone[listener].reconstruct(everyone[speaker].encode(percept))
            assert abs(heard.intensity - percept.intensity) < 0.25


def test_newcomer_leaves_the_shared_format_alone():
    members = learned_sensoria()
    probe = [members["GABRIEL"].neutral("pain.sharp")[0]]
    before = [m.encode(p).tolist() for m in members.values() for p in probe]
    learned_sensorium("Эпсилон")
    assert before == [m.encode(p).tolist() for m in members.values() for p in probe]


def test_known_subject_keeps_its_own_body():
    assert learned_sensorium("PROVIDENCE") is learned_sensoria()["PROVIDENCE"]


def test_untrained_adapters_do_not_understand_each_other():
    assert min(understanding(learned_sensoria(translate=False)).values()) < 0.5


class Attentive:
    def __init__(self, *lines):
        self.lines = iter(lines)
        self.histories = []

    async def respond(self, history):
        self.histories.append(history)
        return next(self.lines, None)


@pytest.mark.parametrize("names", [("Один",), ("А", "Б", "В", "Г", "Д")])
def test_any_number_of_voices_speaks_at_once(names):
    async def check():
        voices = [Attentive(f"Я {name}") for name in names]
        session = Observation(Stage(lambda _: None), voices, names=names, pace=Pace(0, 2))
        assert await asyncio.wait_for(session.run_rounds(), 2)
        for voice in voices:
            assert len(voice.histories) == 2
            assert ", ".join(names) in voice.histories[0][0]
            assert not any("Я " in line for line in voice.histories[0][1:])  # первым не был никто
            assert {f"{n}: Я {n}" for n in names} <= set(voice.histories[1])
        assert not session.space.members

    asyncio.run(check())


@pytest.mark.parametrize("names", [(), ("А", "а"), ("Среда",), ("А: Б",), ("/выход",), ("А", " ")])
def test_ambiguous_names_are_rejected(names):
    async def check():
        with pytest.raises(ValueError):
            Observation(Stage(lambda _: None), [Attentive() for _ in names], names=names)

    asyncio.run(check())


def admit(*lines, recruit=None):
    """Ввести команды в беседе Альфы и Беты, где новичков озвучивает ``guest``."""
    guest, hosts, output = Attentive("Я пришёл"), (Attentive(), Attentive()), []

    async def welcome(name, slot):
        return guest, PlainSensorium()

    async def check():
        session = Observation(Stage(output.append), hosts, recruit=recruit or welcome,
                              pace=Pace(0.001, 200))
        script = iter(lines)

        async def ask():
            await asyncio.sleep(0.03)
            line = next(script, None)
            if line is None:
                session.present = session.space.members
            return line

        await asyncio.wait_for(Director(session).run(ask), 5)
        return session

    return asyncio.run(check()), guest, hosts, "\n".join(output)


def test_newcomer_joins_a_running_conversation():
    session, guest, hosts, _ = admit("/событие Снег", "/впустить Гамма", "/событие Дождь")
    assert session.present == {"Альфа", "Бета", "Гамма"} and not session.space.members
    told = guest.histories[-1]
    assert told[0].startswith("Ты Гамма.") and "Альфа, Бета, Гамма" in told[0]
    assert "Среда: Дождь" in told and "Среда: Снег" not in told  # прошлого он не видел
    for host in hosts:
        assert "Гамма" not in host.histories[0][0] and "Гамма" in host.histories[-1][0]
        assert "Гамма: Я пришёл" in host.histories[-1]


def test_newcomer_follows_to_the_next_ocean():
    session, *_ = admit("/впустить Гамма", "/раскрытие", "/новый")
    assert session.space.ref.generation == 2 and "Гамма" in session.present


@pytest.mark.parametrize(("lines", "answer"), [
    (["/впустить бета"], "уже занято"),
    (["/впустить"], "не подходит"),
    (["/телеметрия", "/впустить Гамма"], "сейчас не войти"),
    (["/попытка", "/впустить Гамма"], "новую начнёт /новый"),
])  # fmt: skip
def test_refused_newcomer_leaves_no_trace(lines, answer):
    session, guest, _, output = admit(*lines)
    assert answer in output
    assert session.names == ["Альфа", "Бета"] == list(session.world.links)
    assert not guest.histories


def test_ocean_isolated_while_the_newcomer_learns():
    async def slow(name, slot):
        await asyncio.sleep(0.02)
        return Attentive(), PlainSensorium()

    async def check():
        session = Observation(Stage(lambda _: None), (Attentive(), Attentive()), recruit=slow,
                              pace=Pace(0.001, 50))
        lines = iter(["/впустить Гамма", None])

        async def ask():
            line = next(lines)
            if line:
                asyncio.get_running_loop().call_later(
                    0.01, session.world.supervisor.telemetry_lost, session.space.ref)
            else:
                assert session.space.access is Access.ISOLATED
            return line

        await asyncio.wait_for(Director(session).run(ask), 5)
        assert "Гамма" not in session.names and "Гамма" not in session.world.links

    asyncio.run(check())


def test_cli_plays_the_named_cast(capsys):
    assert main(["observe", "Альфа", "Бета", "Гамма", "--rounds", "2"]) == 0
    output = capsys.readouterr().out
    assert "Гамма: Я здесь" in output and "LCP verified / Directions 6" in output


def test_slots_are_dealt_in_turn_and_local_voices_cost_nothing(monkeypatch):
    for name in ("GROQ_API_KEY", "OPEN_ROUTER_API"):
        monkeypatch.setenv(name, "test")
    casting = Casting(Voices.LIVE, ark=False)
    a, b, local, d = (casting.voice(n, s) for n, s in
                      (("А", ""), ("Б", ""), ("В", "LOCAL"), ("Г", "")))
    assert isinstance(a, ChatModel) and isinstance(b, ChatModel) and isinstance(d, ChatModel)
    assert a.base_url != b.base_url and d.base_url == b.base_url
    assert isinstance(local, Demo)


@pytest.mark.parametrize("options", [
    {"voices": Voices.LOCAL, "brains": ["Альфа=A"]},
    {"voices": Voices.LIVE, "brains": ["Гамма=A"]},
    {"voices": Voices.LIVE, "brains": ["Альфа=A", "альфа=B"]},
    {"voices": Voices.LIVE, "brains": ["Альфа=C"]},
    {"voices": Voices.SONNET, "brains": ["Альфа=A"]},
    {"voices": Voices.ENDLESS, "brains": ["Альфа=B"]},
])  # fmt: skip
def test_wrong_assignment_is_reported_before_the_session(options, monkeypatch):
    for name in ("GROQ_API_KEY", "OPEN_ROUTER_API"):
        monkeypatch.setenv(name, "test")
    with pytest.raises(ValueError, match="Альфа|Гамма|альфа|Модели C"):
        asyncio.run(observe_session(Stage(lambda _: None), rounds=None if options["voices"] is Voices.ENDLESS else 1, **options))
