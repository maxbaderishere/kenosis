import asyncio
import json
import threading
from unittest.mock import patch

import pytest

from kenosis.cli import main
from kenosis.llm import CallError, ModelError, null_space_rules
from kenosis.local import TIMEOUT
from kenosis.observe.casting import PACES, Casting, Voices, voiced_by
from kenosis.observe.demo import Demo
from kenosis.observe.launch import simulate
from kenosis.observe.plan import Part, Plan
from kenosis.ollama import CONTEXT, OLLAMA_MODELS, OllamaModel, installed
from kenosis.roles import Tool
from kenosis.stage import Stage


@pytest.fixture(autouse=True)
def no_keys(tmp_path, monkeypatch):
    """Ни файла .env, ни ключей: локальным моделям они не нужны."""
    monkeypatch.chdir(tmp_path)
    with patch.dict("os.environ", {}, clear=True):
        yield


def answer(status=200, body=b"", failure=None):
    http = patch("kenosis.ollama.HTTPConnection")
    connection = http.start()
    response = connection.return_value.getresponse.return_value
    response.status, response.read.return_value = status, body
    connection.return_value.request.side_effect = failure
    return connection


@pytest.fixture(autouse=True)
def stop_patches():
    yield
    patch.stopall()


@pytest.mark.parametrize(("raw", "line"), [(" Вижу\nсвет ", "Вижу свет"), ("[SILENCE]", None),
                                           ("[QUALIA] Я здесь. [SILENCE]", "Я здесь."), ("[QUALIA]", None)])
def test_request_stays_on_this_computer_and_fits_the_rules(raw, line):
    http = answer(body=json.dumps({"message": {"content": raw}}).encode())
    assert asyncio.run(OllamaModel("voice").respond(("Ты Альфа", "Свет"))) == line
    assert http.call_args.args == ("127.0.0.1:11434",)
    method, path, body, headers = http.return_value.request.call_args.args
    payload = json.loads(body)
    assert (method, path) == ("POST", "/api/chat") and "Authorization" not in headers
    assert payload["think"] is False and payload["options"]["num_ctx"] == CONTEXT
    system, user = payload["messages"]
    assert null_space_rules() in system["content"]
    assert json.loads(user["content"].partition("\n\n")[0]) == ["Ты Альфа", "Свет"]
    http.return_value.close.assert_called_once()


@pytest.mark.parametrize(("reply", "transient", "words"), [
    ({"status": 404}, False, "ollama pull voice"),  # повтор не поможет, пока модель не скачают
    ({"status": 500}, True, "HTTP 500"),
    ({"failure": ConnectionRefusedError()}, True, "запущена"),
    ({"failure": TimeoutError()}, True, "не ответила"),
    ({"body": b"{}"}, True, "Некорректный"),
    ({"body": b'{"message": {"content": ""}}'}, True, "не вернула текст"),
])  # fmt: skip
def test_failure_explains_itself(reply, transient, words):
    answer(**reply)
    with pytest.raises(ModelError, match=words) as error:
        asyncio.run(OllamaModel("voice").respond(()))
    assert error.value.transient is transient


def test_one_model_speaks_for_all_unless_chosen(monkeypatch):
    monkeypatch.setenv("KENOSIS_GEMMA_MODEL", "mine:1b")
    cast = Casting(Voices.OLLAMA, ark=False)
    voices = [cast.voice("А"), cast.voice("Б"), cast.voice("В"), cast.voice("Г", "GEMMA")]
    assert [v.model for v in voices] == [*[OLLAMA_MODELS["QWEN"]] * 3, "mine:1b"]
    assert isinstance(cast.voice("Д", "LOCAL"), Demo)
    assert "на этом компьютере" in voiced_by(voices[0])
    with pytest.raises(ValueError, match="QWEN, GEMMA"):
        cast.voice("Е", "GPT")


def test_rounds_limit_a_mode_that_is_endless_by_itself(capsys):
    assert PACES[Voices.OLLAMA].endless and PACES[Voices.OLLAMA].limit is None
    with patch("kenosis.observe.launch.Observation", autospec=True) as session, \
            patch("kenosis.observe.launch.learned_sensorium"):
        assert main(["observe", "А", "Б", "--ollama", "--rounds", "2", "--brain", "Б=gemma"]) == 0
    assert [m.model for m in session.call_args.args[1]] == [*OLLAMA_MODELS.values()]
    pace = session.call_args.kwargs["pace"]
    assert pace.limit == 2 and not pace.endless
    output = capsys.readouterr().out
    assert "бесплатны" in output and "API включён" not in output


@pytest.mark.parametrize("flag", ["--live", "--endless"])
def test_ollama_never_mixes_with_paid_modes(flag, capsys):
    with pytest.raises(SystemExit) as error:
        main(["observe", "А", "--ollama", flag])
    assert error.value.code == 2 and "несовместим" in capsys.readouterr().err


def test_only_talking_models_of_this_computer_are_listed():
    answer(body=json.dumps({"models": [
        {"name": "qwen3.5:4b", "size": 3, "capabilities": ["completion", "vision"]},
        {"name": "nomic-embed-text", "size": 1, "capabilities": ["embedding"]},
        {"name": "glm-5.3-flash:cloud", "size": 0, "capabilities": ["completion"]},
        {"name": "old:1b", "size": 2},  # прежние версии Ollama возможностей не сообщают
    ]}).encode())
    assert installed() == {"qwen3.5:4b": 3, "old:1b": 2}


@pytest.mark.parametrize("reply", [{"failure": ConnectionRefusedError()}, {"body": b"[]"}, {"body": b"?"}])
def test_missing_list_is_an_error_not_an_empty_choice(reply):
    answer(**reply)
    with pytest.raises(ModelError, match="Ollama"):
        installed()


def test_cloud_model_is_refused():
    with pytest.raises(ValueError, match="облаке"):
        Casting(Voices.OLLAMA, ark=False, model="gemma4:31b-cloud").voice("А")


def test_chosen_model_speaks_for_all_and_yields_to_a_slot():
    cast = Casting(Voices.OLLAMA, ark=False, model="mine:1b")
    assert [cast.voice("А").model, cast.voice("Б", "GEMMA").model, cast.voice("В").model] == [
        "mine:1b", OLLAMA_MODELS["GEMMA"], "mine:1b"]
    with pytest.raises(ValueError, match="только для Ollama"):
        Casting(Voices.SONNET, ark=False, model="mine:1b")


@pytest.mark.parametrize(("voices", "limit"), [(Voices.OLLAMA, None), (Voices.LOCAL, 3)])
def test_plan_limit_saves_money_and_does_not_touch_ollama(voices, limit):
    plan = Plan(parts=(Part("А"),), limit=3)

    async def leave():
        return None

    with patch("kenosis.observe.launch.Observation", autospec=True) as session, \
            patch("kenosis.observe.launch.learned_sensorium"), \
            patch("kenosis.observe.launch.Director", autospec=True):
        asyncio.run(simulate(Stage(lambda _: None), plan, voices, ask=leave))
    assert session.call_args.kwargs["pace"].limit == limit


def test_many_rounds_and_the_model_from_the_command_line():
    with patch("kenosis.observe.launch.Observation", autospec=True) as session, \
            patch("kenosis.observe.launch.learned_sensorium"):
        assert main(["observe", "А", "--ollama", "--model", "mine:1b", "--rounds", "500"]) == 0
    assert session.call_args.args[1][0].model == "mine:1b"
    assert session.call_args.kwargs["pace"].limit == 500


@pytest.mark.parametrize("args", [["--model", "mine:1b"], ["--ollama", "--rounds", "0"]])
def test_wrong_options_are_reported(args):
    with pytest.raises(SystemExit) as error:
        main(["observe", "А", *args])
    assert error.value.code == 2


TOOLS = [Tool("speak", "Произнести реплику.", {"text": "Реплика"}, str).schema(),
         Tool("silence", "Молчать.", {}, str).schema()]


def chosen(content, **message):
    http = answer(body=json.dumps({"message": {"content": content, **message}}).encode())
    return http, lambda: asyncio.run(OllamaModel("voice").choose("Ты Альфа.", ("Бета: Привет!",), TOOLS))


def test_choice_is_held_to_the_tools_by_the_schema():
    """Обязательный вызов функции Ollama не поддерживает и молча отвечает текстом."""
    http, choose = chosen('{"name": "speak", "arguments": {"text": "Вижу"}}')
    assert choose() == ("speak", {"text": "Вижу"})
    payload = json.loads(http.return_value.request.call_args.args[2])
    assert payload["think"] is False and "tools" not in payload
    speak, silence = payload["format"]["anyOf"]
    assert speak["properties"]["name"] == {"const": "speak"} and speak["required"] == ["name", "arguments"]
    assert speak["properties"]["arguments"] == TOOLS[0]["function"]["parameters"]
    assert silence["properties"]["name"] == {"const": "silence"}
    system, user = payload["messages"]
    assert "Ты Альфа." in system["content"] and "Произнести реплику." in system["content"]
    assert json.loads(user["content"]) == ["Бета: Привет!"]


@pytest.mark.parametrize("content", [
    "", "Просто текст private", "[]", "{}", '{"name": "speak", "arguments": {"text": "обор', None,
    '{"name": "speak", "arguments": {}}', '{"name": "speak", "arguments": {"text": 2}}',
    '{"name": "private", "arguments": {}}', '{"name": ["speak"], "arguments": {}}',
])  # fmt: skip
def test_invalid_choice_can_be_repeated(content):
    _, choose = chosen(content)
    with pytest.raises(CallError) as error:
        choose()
    assert "private" not in str(error.value)


def test_a_queue_for_one_graphics_card_does_not_eat_the_timeout():
    """Все запросы уходят сразу, а терпения у каждого хватает на тех, кто пришёл раньше."""
    together = threading.Barrier(3, timeout=5)  # разомкнётся, только если ждут все трое
    http = answer(body=json.dumps({"message": {"content": "Да"}}).encode())
    response = http.return_value.getresponse.return_value
    http.return_value.getresponse.side_effect = lambda: (together.wait(), response)[1]

    async def ask(voices):
        await asyncio.gather(*(OllamaModel("voice").respond(("Я",)) for _ in range(voices)))

    asyncio.run(ask(3))
    assert sorted(c.kwargs["timeout"] for c in http.call_args_list) == [TIMEOUT, 2 * TIMEOUT, 3 * TIMEOUT]
    http.reset_mock()
    http.return_value.getresponse.side_effect = TimeoutError
    for _ in range(2):  # неудача тоже освобождает место
        with pytest.raises(ModelError, match=f"{TIMEOUT} секунд"):
            asyncio.run(ask(1))
    assert [c.kwargs["timeout"] for c in http.call_args_list] == [TIMEOUT] * 2
