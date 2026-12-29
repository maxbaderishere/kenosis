import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from kenosis.llm import ChatModel, Model, ModelError, null_space_rules
from kenosis.cli import main
from kenosis.observe.casting import Voices
from kenosis.observe.launch import observe_session
from kenosis.observe.pace import Pace
from kenosis.observe.session import Observation
from kenosis.providers import remote
from kenosis.stage import Stage


def test_live_credentials(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("GROQ_API_KEY=file\nOPEN_ROUTER_API=router\n", encoding="utf-8-sig")
    with patch.dict("os.environ", {"GROQ_API_KEY": "process"}, clear=True), \
            patch("kenosis.observe.launch.Observation", autospec=True) as session:
        asyncio.run(observe_session(Stage(lambda _: None), Voices.LIVE, rounds=1))
        a, b = session.call_args.args[1]
        assert (a.base_url, a.api_key) == ("https://api.groq.com/openai/v1", "process")
        assert (b.base_url, b.api_key) == ("https://openrouter.ai/api/v1", "router")


def test_sonnet_requires_live_and_uses_only_router(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    stage = Stage(lambda _: None)
    with pytest.raises(SystemExit) as error:
        main(["observe", "Альфа", "Бета", "--sonnet"])
    assert error.value.code == 2 and "нужен --live" in capsys.readouterr().err
    with patch.dict("os.environ", {"OPEN_ROUTER_API": "test"}, clear=True), \
            patch("kenosis.observe.launch.Observation", autospec=True) as session:
        asyncio.run(observe_session(stage, Voices.SONNET, ark=True, rounds=2))
        a, b = session.call_args.args[1]
        assert a is not b
        assert a == b == ChatModel("https://openrouter.ai/api/v1", "anthropic/claude-sonnet-5.6", "test")
        assert session.call_args.kwargs["pace"].limit == 2


def test_custom_endpoint_requires_its_own_key():
    config = {"GROQ_API_KEY": "private", "KENOSIS_A_URL": "https://example.org/v1",
              "KENOSIS_A_MODEL": "custom"}
    with pytest.raises(ValueError, match="KENOSIS_A_KEY"):
        remote("A", config)
    config["KENOSIS_A_KEY"] = "other"
    assert remote("A", config) == ChatModel("https://example.org/v1", "custom", "other")


@pytest.mark.parametrize(("raw", "line"), [(" Вижу\nсвет ", "Вижу свет"), ("[SILENCE]", None)])
def test_model_only_receives_supplied_view(raw: str, line: str | None) -> None:
    voice: Model = ChatModel("https://example.org/openai/v1/", "voice", "private")
    assert "private" not in repr(voice)
    history = ("Ты Провиденс", "На воде свет")
    with patch("kenosis.llm.HTTPSConnection") as https:
        conn = https.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"choices": [{"message": {"content": raw}}]})
        assert asyncio.run(voice.respond(history)) == line
        https.assert_called_once_with("example.org", timeout=60)
        method, path, body, headers = conn.request.call_args.args
        assert (method, path) == ("POST", "/openai/v1/chat/completions")
        assert headers["Authorization"] == "Bearer private"
        payload = json.loads(body)
        assert "reasoning" not in payload
        assert payload["model"] == "voice"
        assert json.loads(payload["messages"][1]["content"]) == list(history)
        conn.close.assert_called_once()


def test_free_router_requests_direct_response():
    voice = remote("B", {"OPEN_ROUTER_API": "test"})
    with patch("kenosis.llm.HTTPSConnection") as https:
        conn = https.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"choices":[{"message":{"content":"ok"}}]}'
        assert asyncio.run(voice.respond(("Я",))) == "ok"
        assert json.loads(conn.request.call_args.args[2])["reasoning"] == {"enabled": False}


@pytest.mark.parametrize("status", [200, 429, 503])
def test_api_failure_is_not_silence(status: int) -> None:
    voice = ChatModel("https://example.org/v1", "test", "private")
    with patch("kenosis.llm.HTTPSConnection") as https:
        response = https.return_value.getresponse.return_value
        response.status = status
        response.read.return_value = b'{"error":"private"}'
        with pytest.raises(ModelError) as error:
            asyncio.run(voice.respond(("Я",)))
        assert "private" not in str(error.value)
        https.return_value.close.assert_called_once()


def test_packaged_rules_match_the_document():
    document = (Path(__file__).parents[1] / "NULL-SPACE-RULES.md").read_text(encoding="utf-8")
    assert document.endswith(null_space_rules() + "\n") or document.endswith(null_space_rules())
    assert null_space_rules().startswith("## Где ты находишься")
    assert "TODO" not in null_space_rules()


def test_both_models_get_rules_and_only_their_own_events(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # правила читаются из пакета, а не из текущего каталога
    models = tuple(ChatModel(f"https://{n}.example.org/v1", "voice", "private") for n in "ab")
    requests: dict[str, list[dict[str, str]]] = {}

    async def respond(self, history):
        with patch("kenosis.llm.HTTPSConnection") as https:
            response = https.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"choices":[{"message":{"content":"[SILENCE]"}}]}'
            reply = self._request(history)
            body = json.loads(https.return_value.request.call_args.args[2])
        requests[self.base_url] = body["messages"]
        return reply

    async def play():
        session = Observation(Stage(lambda _: None), models, pace=Pace(0, 2))
        for number in range(40):  # окно в 24 события давно переполнено
            session.space.inject(f"Волна {number}")
        session.world.supervisor.telemetry_lost(session.space.ref)
        await session.run_rounds()

    with patch.object(ChatModel, "respond", respond):
        asyncio.run(play())
    assert len(requests) == 2
    for (system, user), name in zip(requests.values(), ("Альфа", "Бета"), strict=True):
        assert null_space_rules() in system["content"]
        intro, *events = json.loads(user["content"])
        assert intro.startswith(f"Ты {name}.")
        assert len(events) == 24 and events[-1] == "Среда: Волна 39"
        assert "Telemetry" not in user["content"]


def test_no_plaintext_credentials() -> None:
    with pytest.raises(ValueError):
        ChatModel("http://example.org", "test", "private")
