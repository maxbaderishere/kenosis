import asyncio
import json
from unittest.mock import patch

import pytest

from fixtures.stories import Council
from kenosis.cli import main
from kenosis.play import play_session
from kenosis.stage import Stage
from kenosis.llm import DEEPSEEK, GEMINI, GPT, ChatModel
from kenosis.observe.casting import Casting, Voices
from kenosis.providers import remote


@pytest.fixture(autouse=True)
def keys(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with patch.dict("os.environ", {"OPEN_ROUTER_API": "test", "GROQ_API_KEY": "groq"}, clear=True):
        yield


def test_council_assigns_mixed_models_and_limits_calls(capsys):
    seen = []

    async def remember(self, persona, history, tools):
        seen.append(self.model)
        return "remember", {"text": "маяк"}

    with patch.object(ChatModel, "choose", remember):
        asyncio.run(play_session(Council(), Stage(), 1, True, [], mix=True))
    assert seen == [m for m in (DEEPSEEK, GEMINI, GPT, DEEPSEEK, GEMINI) for _ in range(3)]
    assert "всего до 15" in capsys.readouterr().out


def test_mix_observation_and_override():
    with patch("kenosis.observe.launch.Observation", autospec=True) as session, \
            patch("kenosis.observe.launch.learned_sensorium"):
        assert main(["observe", "А", "Б", "В", "Г", "--live", "--mix", "--rounds", "1",
                     "--brain", "Г=gpt"]) == 0
        assert [m.model for m in session.call_args.args[1]] == [DEEPSEEK, GEMINI, GPT, GPT]
        assert session.call_args.kwargs["pace"].limit == 1


def test_live_does_not_implicitly_add_paid_models():
    cast = Casting(Voices.LIVE, ark=False)
    assert [cast.voice(name).api_key for name in "АБВГ"] == ["groq", "test"] * 2


@pytest.mark.parametrize("args", [["run", "my-plan"], ["observe", "А"], ["observe", "А", "--endless"],
                                  ["observe", "А", "--live", "--sonnet"]])
def test_mix_requires_explicit_live_and_excludes_claude(args):
    with pytest.raises(SystemExit) as exc:
        main([*args, "--mix"])
    assert exc.value.code == 2


@pytest.mark.parametrize("slot", ["DEEPSEEK", "GEMINI", "GPT"])
def test_mix_request_limits(slot):
    model = remote(slot, {"OPEN_ROUTER_API": "test"})
    call = {"type": "function", "function": {"name": "silence", "arguments": "{}"}}
    with patch("kenosis.llm.HTTPSConnection") as https:
        conn = https.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"choices": [{"message": {"tool_calls": [call]}}]})
        tools = [{"function": {"name": "silence"}}]
        assert asyncio.run(model.choose("роль", (), tools)) == ("silence", {})
        https.assert_called_once_with("openrouter.ai", timeout=60)
        payload = json.loads(conn.request.call_args.args[2])
        assert payload["max_tokens"] == 384 and "max_completion_tokens" not in payload
        assert payload["reasoning"]["effort"] == ("minimal" if slot == "GEMINI" else "none")
        assert payload["tool_choice"] == "required"
