import asyncio
import json
from unittest.mock import patch

import pytest

from kenosis.llm import ChatModel, Model, ModelError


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
        https.assert_called_once_with("example.org", timeout=20)
        method, path, body, headers = conn.request.call_args.args
        assert (method, path) == ("POST", "/openai/v1/chat/completions")
        assert headers["Authorization"] == "Bearer private"
        payload = json.loads(body)
        assert payload["model"] == "voice"
        assert json.loads(payload["messages"][1]["content"]) == list(history)
        conn.close.assert_called_once()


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


def test_no_plaintext_credentials() -> None:
    with pytest.raises(ValueError):
        ChatModel("http://example.org", "test", "private")
