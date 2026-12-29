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
from kenosis.llm import ModelError, spoken, voice_messages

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
TIMEOUT = 180  # запрос ждёт и загрузки модели, и очереди за другим голосом
LIST_TIMEOUT = 5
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
        body = json.dumps({
            "model": self.model,
            "messages": voice_messages(history, self.language),
            "stream": False,
            "think": False,
            "options": OPTIONS,
        }).encode()
        try:
            with closing(HTTPConnection(HOST, timeout=TIMEOUT)) as conn:
                conn.request("POST", "/api/chat", body, {"Content-Type": "application/json"})
                response = conn.getresponse()
                if response.status == 404:
                    raise ModelError(f"Модель не скачана, выполните: ollama pull {self.model}",
                                     code="MODEL NOT FOUND")
                if response.status != 200:
                    raise ModelError(f"Ollama не запустила {self.model}: HTTP {response.status}",
                                     transient=response.status >= 500, code=f"HTTP {response.status}")
                content = json.loads(response.read())["message"]["content"]
        except TimeoutError as exc:
            raise ModelError(f"Модель {self.model} не ответила за {TIMEOUT} секунд", transient=True,
                             code="TIMEOUT") from exc
        except (OSError, HTTPException) as exc:
            raise ModelError(_NO_CONNECTION, transient=True, code="NO CONNECTION") from exc
        except (ValueError, TypeError, KeyError, RecursionError):
            raise ModelError(f"Некорректный ответ модели {self.model}", transient=True,
                             code="INVALID RESPONSE") from None
        line = spoken(content, self.model)
        return " ".join(_LABEL.sub(" ", line).split()) or None if line else None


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
