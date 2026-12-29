"""Бесконечный диалог: без предела запросов, со сбоями сети и взаимным молчанием."""

import asyncio
import json
import subprocess
import sys
from unittest.mock import patch

import pytest

from kenosis.cli import main
from kenosis.clocks import run_virtual
from kenosis.llm import ChatModel, ModelError
from kenosis.observe.casting import PACES, Voices
from kenosis.observe.director import Director
from kenosis.observe.launch import observe_session
from kenosis.observe.pace import LONGEST, Pace
from kenosis.observe.session import Observation
from kenosis.providers import SONNET, sonnet
from kenosis.stage import Stage

ROUTER = {"OPEN_ROUTER_API": "test"}


class Talkative:
    """Говорит всегда. Перед нужным по счёту ответом может случиться сбой."""

    def __init__(self, **failures):
        self.failures = {int(number.removeprefix("at")): error for number, error in failures.items()}
        self.times = []

    async def respond(self, history):
        self.times.append(asyncio.get_running_loop().time())
        if error := self.failures.get(len(self.times)):
            raise error
        return f"Реплика {len(self.times)}"


class Quiet(Talkative):
    async def respond(self, history):
        await super().respond(history)
        return None


def live(voices, seconds, *lines, pace=PACES[Voices.ENDLESS]):
    """Прожить столько секунд виртуального времени, затем ввести строки и выйти."""
    output = []

    async def scene():
        session = Observation(Stage(output.append), voices, pace=pace)
        script = iter(lines)

        async def ask():
            await asyncio.sleep(seconds)
            return next(script, None)

        await Director(session).run(ask)
        assert not session.space.members

    run_virtual(scene())
    return "\n".join(output)


def test_dialogue_goes_on_until_the_director_leaves():
    voices = Talkative(), Talkative()
    output = live(voices, 600, "/статус")
    assert all(len(voice.times) > 500 for voice in voices)
    assert "Request limit" not in output and "Запросов: Альфа 3" in output


def test_temporary_failures_are_waited_out():
    down = ModelError("Нет связи", transient=True)
    voice = Talkative(at2=down, at3=down)
    output = live((voice, Talkative()), 120)
    assert "Retry in 5 s" in output and "Retry in 10 s" in output
    assert "Voice disconnected" not in output and len(voice.times) > 40


@pytest.mark.parametrize(("error", "pace"), [
    (ModelError("HTTP 402"), PACES[Voices.ENDLESS]),  # кредиты кончились: повтор не поможет
    (ModelError("HTTP 429", transient=True), Pace(limit=10)),  # режимы с пределом ведут себя как раньше
])  # fmt: skip
def test_voice_is_switched_off_when_waiting_is_pointless(error, pace):
    voice, other = Talkative(at2=error), Talkative()
    output = live((voice, other), 60, pace=pace)
    assert len(voice.times) == 2 and "Voice disconnected" in output
    assert len(other.times) >= 10


def test_mutual_silence_does_not_burn_requests():
    voices = Quiet(), Quiet()
    live(voices, 600)
    assert all(len(voice.times) < 20 for voice in voices)  # без разрежения было бы около 300
    assert all(b - a <= LONGEST + 3 for v in voices for a, b in zip(v.times, v.times[1:]))


def test_event_wakes_a_silent_voice():
    voices = Quiet(), Quiet()
    live(voices, 300, "Снег")
    for voice in voices:
        assert any(0 <= moment - 300 <= 3 for moment in (t - voice.times[0] for t in voice.times))


def test_endless_uses_sonnet_for_everyone(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    output = []

    async def leave():
        return None

    with patch.dict("os.environ", ROUTER, clear=True), \
            patch("kenosis.observe.launch.Observation", wraps=Observation) as session, \
            patch.object(ChatModel, "_completion", lambda *_, **__: {"content": "[SILENCE]"}):
        asyncio.run(observe_session(Stage(output.append), Voices.ENDLESS, ask=leave))
    assert [m.model for m in session.call_args.args[1]] == [SONNET, SONNET]
    assert session.call_args.kwargs["pace"].limit is None
    assert "Предела запросов нет" in "\n".join(output)


@pytest.mark.parametrize(("options", "environment", "reason"), [
    (["--rounds", "2"], ROUTER, "не делится на раунды"),
    ([], {}, "нужен OPEN_ROUTER_API"),
])  # fmt: skip
def test_endless_cli_explains_refusal(options, environment, reason, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    with patch.dict("os.environ", environment, clear=True), pytest.raises(SystemExit) as error:
        main(["observe", "Альфа", "Бета", "--endless", *options])
    assert error.value.code == 2 and reason in capsys.readouterr().err


# --- запрос ---


def request(model, status=200, body=None):
    """Отправить запрос с таким ответом API. Вернуть то, что ушло провайдеру."""
    with patch("kenosis.llm.HTTPSConnection") as https:
        response = https.return_value.getresponse.return_value
        response.status = status
        response.read.return_value = json.dumps(
            body or {"choices": [{"message": {"content": "Да"}}]}).encode()
        asyncio.run(model.respond(("Я",)))
        return json.loads(https.return_value.request.call_args.args[2])


def test_constant_rules_are_cached_for_claude_only():
    models = sonnet(ROUTER), ChatModel("https://openrouter.ai/api/v1", "openrouter/free", "test")
    cached, plain = (request(model)["messages"][0]["content"] for model in models)
    (block,) = cached
    assert block["cache_control"] == {"type": "ephemeral"} and block["text"] == plain


@pytest.mark.parametrize(("status", "body", "transient"), [
    (429, None, True), (408, None, True), (503, None, True),
    (401, None, False), (402, None, False), (400, None, False),
    (200, {"error": {"code": 502}}, True),
    (200, {"choices": [{"message": {"content": "Обры"}, "finish_reason": "error"}]}, True),
    (200, {"choices": [{"message": {"content": ""}}]}, True),
])  # fmt: skip
def test_failure_knows_whether_to_try_again(status, body, transient):
    with pytest.raises(ModelError) as error:
        request(sonnet(ROUTER), status, body)
    assert error.value.transient is transient


def test_lexicon_does_not_load_the_networks():
    code = ("import sys; from kenosis.cli import main; main(['lexicon', 'tehom']);"
            "sys.exit('torch' in sys.modules)")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True).returncode == 0
