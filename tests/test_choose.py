import asyncio
import json
from unittest.mock import patch

import pytest

from kenosis.llm import ChatModel, ModelError

VOICE = ChatModel("https://example.org/v1", "voice", "private")
TOOLS = [
    {"type": "function", "function": {"name": "speak", "parameters": {
        "type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"],
    }}},
    {"type": "function", "function": {"name": "silence", "parameters": {"type": "object"}}},
]


def call(name="silence", arguments="{}"):
    return {"type": "function", "function": {"name": name, "arguments": arguments}}


@pytest.fixture
def connection():
    with patch("kenosis.llm.HTTPSConnection") as https:
        conn = https.return_value
        conn.getresponse.return_value.status = 200
        yield conn
        conn.close.assert_called_once()


def choose(conn, calls):
    message = {"content": None, "tool_calls": calls}
    conn.getresponse.return_value.read.return_value = json.dumps({"choices": [{"message": message}]})
    return asyncio.run(VOICE.choose("Ты Альфа.", ("Бета: Привет!", "Результат: свет"), TOOLS))


def test_choice_sends_persona_and_events_separately(connection):
    assert choose(connection, [call("speak", '{"text":"Вижу!"}')]) == ("speak", {"text": "Вижу!"})
    body = json.loads(connection.request.call_args.args[2])
    assert body["tools"] == TOOLS
    assert body["tool_choice"] == "required"
    assert body["parallel_tool_calls"] is False
    system, user = body["messages"]
    assert system["role"] == "system" and "Ты Альфа." in system["content"]
    assert "Бета: Привет!" not in system["content"]
    assert user["role"] == "user"
    assert json.loads(user["content"]) == ["Бета: Привет!", "Результат: свет"]


def test_silence_is_an_explicit_call(connection):
    assert choose(connection, [call()]) == ("silence", {})


@pytest.mark.parametrize("calls", [
    None, [], [None], [call(), call()], [call("unknown")], [call("speak")],
    [call("speak", '{"text":2}')], [call("silence", '{"extra":"x"}')],
    [call("silence", "[]")], [call("speak", "private")], [call("speak", {})],
    [{"type": "other", "function": call()["function"]}],
])
def test_invalid_call_is_an_error(connection, calls):
    with pytest.raises(ModelError) as error:
        choose(connection, calls)
    assert "private" not in str(error.value)
