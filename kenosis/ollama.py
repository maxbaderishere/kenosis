"""Модели на этом компьютере через Ollama: без ключей, оплаты и отправки событий в сеть."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException

from kenosis.language import Language
from kenosis.llm import CallError, ModelError, allowed_call, choice_rules, spoken, voice_messages
from kenosis.local import GRAPHICS_CARD

HOST = "127.0.0.1:11434"
# Каждая модель целиком помещается в видеопамять на 6 ГБ, но обе сразу — нет: смена модели
# занимает 11–15 секунд. Поэтому без явного выбора всех озвучивает первая.
OLLAMA_MODELS = {"QWEN": "qwen3.5:4b", "GEMMA": "gemma4:e2b-it-qat"}
CONTEXT = 8192  # своё окно Ollama меньше: начало правил мира она отбросила бы молча
# Без штрафа за повтор маленькая модель зацикливается на одной фразе, а при большом штрафе и высокой
# температуре путает русские окончания.
OPTIONS: dict[str, float] = {"num_ctx": CONTEXT, "num_predict": 384, "temperature": 0.6,
                             "repeat_penalty": 1.05, "repeat_last_n": 256}
_LABEL = re.compile(r"\[[A-ZА-ЯЁ][A-ZА-ЯЁ0-9 _-]*\]")  # [QUALIA], [SILENCE] посреди речи
LIST_TIMEOUT = 5
# Обязательный вызов функции (tool_choice) Ollama не поддерживает: модель может ответить текстом.
# Поэтому действия перечислены в инструкции, а форму ответа держит схема в поле format.
_CALL = ('Вызов инструмента — это один объект JSON {"name": имя, "arguments": аргументы} без другого текста.'
         " Доступные инструменты:")
_NO_CONNECTION = "Нет связи с Ollama, проверьте, что она запущена"


@dataclass(frozen=True, slots=True)
class OllamaModel:
    """Родной API Ollama: в отличие от совместимого с OpenAI, он принимает размер окна."""

    model: str
    language: Language = Language.RUSSIAN

    def __post_init__(self) -> None:
        if not self.model.strip():
            raise ValueError("Задайте имя модели Ollama")
        if _in_cloud(self.model):
            raise ValueError(f"{self.model} работает в облаке Ollama, а не на этом компьютере")

    async def respond(self, history: tuple[str, ...]) -> str | None:
        """Спросить модель в отдельном потоке, чтобы остальные голоса не ждали."""
        return await asyncio.to_thread(self._request, history)

    def _request(self, history: tuple[str, ...]) -> str | None:
        line = spoken(self._chat(voice_messages(history, self.language)), self.model)
        return " ".join(_LABEL.sub(" ", line).split()) or None if line else None

    async def choose(self, persona: str, history: tuple[str, ...],
                     tools: list[dict[str, object]]) -> tuple[str, dict[str, str]]:
        """Выбрать один разрешённый вызов с именованными строковыми аргументами."""
        functions = [tool["function"] for tool in tools]
        messages = [
            {"role": "system", "content": f"{choice_rules(persona)}\n\n{_CALL}\n"
                                          f"{json.dumps(functions, ensure_ascii=False)}"},
            {"role": "user", "content": json.dumps(history, ensure_ascii=False)},
        ]
        content = await asyncio.to_thread(self._chat, messages, _one_of(tools))
        try:
            call = json.loads(content) if isinstance(content, str) else None
        except (ValueError, RecursionError):
            call = None
        action = allowed_call(call.get("name"), call.get("arguments"), tools) if isinstance(call, dict) else None
        if action is None:
            raise CallError(self.model)
        return action

    def _chat(self, messages: list[dict[str, str]], schema: dict[str, object] | None = None) -> object:
        """Текст ответа. ``schema`` не даёт модели отступить от заданной формы JSON."""
        payload: dict[str, object] = {"model": self.model, "messages": messages, "stream": False,
                                      "think": False, "options": OPTIONS}
        if schema is not None:
            payload["format"] = schema
        with GRAPHICS_CARD.patience() as timeout:
            return self._send(json.dumps(payload).encode(), timeout)

    def _send(self, body: bytes, timeout: float) -> object:
        try:
            with closing(HTTPConnection(HOST, timeout=timeout)) as conn:
                conn.request("POST", "/api/chat", body, {"Content-Type": "application/json"})
                response = conn.getresponse()
                if response.status == 404:
                    raise ModelError(f"Модель не скачана, выполните: ollama pull {self.model}",
                                     code="MODEL NOT FOUND")
                if response.status != 200:
                    raise ModelError(f"Ollama не запустила {self.model}: HTTP {response.status}",
                                     transient=response.status >= 500, code=f"HTTP {response.status}")
                content: object = json.loads(response.read())["message"]["content"]
                return content
        except TimeoutError as exc:
            raise ModelError(f"Модель {self.model} не ответила за {timeout:.0f} секунд", transient=True,
                             code="TIMEOUT") from exc
        except (OSError, HTTPException) as exc:
            raise ModelError(_NO_CONNECTION, transient=True, code="NO CONNECTION") from exc
        except (ValueError, TypeError, KeyError, RecursionError):
            raise ModelError(f"Некорректный ответ модели {self.model}", transient=True,
                             code="INVALID RESPONSE") from None


def _one_of(tools: list[dict[str, object]]) -> dict[str, object]:
    """Схема ответа: имя одного из инструментов и аргументы именно к нему."""
    calls = []
    for tool in tools:
        function = tool["function"]
        assert isinstance(function, dict)
        calls.append({"type": "object", "additionalProperties": False, "required": ["name", "arguments"],
                      "properties": {"name": {"const": function["name"]},
                                     "arguments": function.get("parameters", {"type": "object"})}})
    return {"anyOf": calls}


def installed() -> dict[str, int]:
    """Скачанные модели, которые умеют говорить, и их размер в байтах."""
    try:
        with closing(HTTPConnection(HOST, timeout=LIST_TIMEOUT)) as conn:
            conn.request("GET", "/api/tags")
            models = json.loads(conn.getresponse().read())["models"]
            return {m["name"]: m["size"] for m in models
                    if "completion" in m.get("capabilities", ("completion",)) and not _in_cloud(m["name"])}
    except (OSError, HTTPException) as exc:
        raise ModelError(_NO_CONNECTION, transient=True, code="NO CONNECTION") from exc
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ModelError("Ollama вернула непонятный список моделей", code="INVALID RESPONSE") from None


def _in_cloud(model: str) -> bool:
    """Облачные модели Ollama отправляют события в сеть, хотя запрос идёт на этот же адрес."""
    return model.strip().casefold().endswith(("-cloud", ":cloud"))


def ollama(slot: str, config: Mapping[str, str],
           language: Language = Language.RUSSIAN) -> OllamaModel:
    """Модель слота. Другую задаёт, например, ``KENOSIS_QWEN_MODEL``."""
    return OllamaModel(config.get(f"KENOSIS_{slot}_MODEL", OLLAMA_MODELS[slot]).strip(), language)
