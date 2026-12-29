"""Системный промпт английский, а язык ответов выбирает ведущий."""

import asyncio
import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from kenosis.cli import main
from kenosis.language import Language, reminder, reply_rules
from kenosis.llm import ChatModel, null_space_rules, voice_messages
from kenosis.observe.casting import Casting, Voices
from kenosis.observe.depth import content
from kenosis.observe.orders import parse
from kenosis.qualia.terms import QLevel

ROOT = Path(__file__).parents[1]
CYRILLIC = re.compile("[а-яё]", re.IGNORECASE)


@pytest.mark.parametrize("language", list(Language))
def test_prompt_asks_for_the_chosen_language_first_and_last(language):
    history = ("Ты Альфа.", "Среда: Туман.")
    system, user = voice_messages(history, language)
    assert system["content"].startswith("You are the voice") and null_space_rules() in system["content"]
    assert system["content"].endswith(reply_rules(language))
    events, _, last = user["content"].partition("\n\n")
    assert json.loads(events) == list(history)  # события не переведены и не изменены
    assert last == reminder(language)


@pytest.mark.parametrize("language", list(Language))
def test_examples_answer_in_that_language(language):
    replies = re.findall(r"^  Reply: (.+)$", reply_rules(language), re.MULTILINE)
    assert len(replies) == 3
    assert all(bool(CYRILLIC.search(reply)) is (language is Language.RUSSIAN) for reply in replies)


def test_translated_rules_name_the_same_commands_and_sections():
    """Правила ведут на двух языках. Команда, забытая в переводе, для голосов не существует."""
    original = (ROOT / "NULL-SPACE-RULES.md").read_text(encoding="utf-8")
    original = original[original.index("## "):]

    def commands(text):
        return set(re.findall(r"`(/\w+)", text))

    assert commands(null_space_rules()) == commands(original)
    assert null_space_rules().count("\n## ") == original.count("\n## ")
    assert null_space_rules().startswith("## Where you are")


@pytest.mark.parametrize(("reply", "expected"), [
    ("/leave Farewell", ("/уйти", "Farewell")),
    ("/Propose Q-2", ("/предложить", "Q-2")),
    ("/share cold", ("/разделить", "cold")),
    ("/уйти Прощайте", ("/уйти", "Прощайте")),
    ("Leave me", ("leave", "me")),  # слово без знака / остаётся речью
])  # fmt: skip
def test_english_command_is_the_same_command(reply, expected):
    assert parse(reply) == expected


def test_quality_can_be_named_in_english():
    assert content(QLevel.SENSORY, "the cold") == content(QLevel.SENSORY, "холод")
    assert content(QLevel.AFFECTIVE, "joy") == content(QLevel.AFFECTIVE, "радость")


def test_every_kind_of_model_gets_the_language(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with patch.dict("os.environ", {"OPEN_ROUTER_API": "test", "GROQ_API_KEY": "test"}, clear=True):
        for voices in set(Voices) - {Voices.LOCAL}:
            assert Casting(voices, ark=False).voice("А").language is Language.RUSSIAN
            assert Casting(voices, ark=False, language=Language.ENGLISH).voice("А").language is Language.ENGLISH
        chosen = Casting(Voices.OLLAMA, ark=False, model="mine:1b", language=Language.ENGLISH)
        assert chosen.voice("А").language is Language.ENGLISH


def test_remote_model_sends_the_same_request():
    with patch("kenosis.llm.HTTPSConnection") as https:
        response = https.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"choices":[{"message":{"content":"ok"}}]}'
        asyncio.run(ChatModel("https://example.org/v1", "voice", "key", Language.ENGLISH).respond(("Я",)))
        payload = json.loads(https.return_value.request.call_args.args[2])
    assert payload["messages"] == voice_messages(("Я",), Language.ENGLISH)


def test_language_from_the_command_line():
    with patch("kenosis.observe.launch.Observation", autospec=True) as session, \
            patch("kenosis.observe.launch.learned_sensorium"):
        assert main(["observe", "А", "--ollama", "--rounds", "1", "--language", "en"]) == 0
    assert session.call_args.args[1][0].language is Language.ENGLISH
