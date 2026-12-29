import asyncio
import json
from unittest.mock import Mock, patch

import pytest

from kenosis.llm import ChatModel, Model, ModelError, null_space_rules
from kenosis.cli import main
from kenosis.observe.casting import Voices, voiced_by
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
        assert json.loads(payload["messages"][1]["content"].partition("\n\n")[0]) == list(history)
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
        intro, *events = json.loads(user["content"].partition("\n\n")[0])
        assert intro.startswith(f"Ты {name}.")
        assert len(events) == 24 and events[-1] == "Среда: Волна 39"
        assert "Telemetry" not in user["content"]


@pytest.mark.parametrize("url", [
    "http://example.org", "http://localhost.example.org/v1", "http://127.0.0.1.example.org/v1",
    "http://localhost@example.org/v1", "http://192.168.0.5:8080/v1", "http://127.0.0.2/v1", "ftp://localhost/v1",
])  # fmt: skip
def test_no_plaintext_credentials(url: str) -> None:
    with pytest.raises(ValueError):
        ChatModel(url, "test", "private")


def test_only_a_local_server_works_without_a_key():
    with pytest.raises(ValueError, match="ключ"):
        ChatModel("https://example.org/v1", "test")
    config = {"GROQ_API_KEY": "private", "KENOSIS_A_URL": "http://localhost:8080/v1"}
    with pytest.raises(ValueError, match="KENOSIS_A_MODEL"):
        remote("A", config)
    voice = remote("A", config | {"KENOSIS_A_MODEL": "mine"})
    assert voice == ChatModel("http://localhost:8080/v1", "mine")  # чужой ключ сюда не попадает
    assert "на этом компьютере" in voiced_by(voice)


@pytest.fixture
def local_server():
    """Сервер на этом компьютере. Соединение по HTTPS здесь было бы ошибкой."""
    with patch("kenosis.llm.HTTPConnection") as http, patch("kenosis.llm.HTTPSConnection") as https:
        http.return_value.getresponse.return_value.status = 200
        http.return_value.getresponse.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":"ok"}}]}')
        yield http
        https.assert_not_called()


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1:8080", "[::1]:8080"])
def test_local_server_gets_no_key_and_does_not_reason(local_server, host):
    assert asyncio.run(ChatModel(f"http://{host}/v1", "mine").respond(("Я",))) == "ok"
    assert local_server.call_args.args == (host,)
    _, path, body, headers = local_server.return_value.request.call_args.args
    assert path == "/v1/chat/completions" and "Authorization" not in headers
    payload = json.loads(body)
    assert payload["reasoning_effort"] == "none"
    assert payload["chat_template_kwargs"] == {"enable_thinking": False}


def test_local_server_that_cannot_stop_reasoning_is_asked_plainly(local_server):
    connection = local_server.return_value
    good = connection.getresponse.return_value
    connection.getresponse.side_effect = [Mock(status=400), good]
    assert asyncio.run(ChatModel("http://localhost/v1", "mine").respond(("Я",))) == "ok"
    first, second = (json.loads(c.args[2]) for c in connection.request.call_args_list)
    assert first.keys() - second.keys() == {"reasoning_effort", "chat_template_kwargs"}
    connection.getresponse.side_effect = [Mock(status=400), Mock(status=400)]  # дело не в рассуждениях
    with pytest.raises(ModelError, match="HTTP 400"):
        asyncio.run(ChatModel("http://localhost/v1", "mine").respond(("Я",)))
