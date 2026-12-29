"""Шкала глубины: что означает каждый уровень и чем на нём можно поделиться."""

from __future__ import annotations

import re
from collections.abc import Mapping

from kenosis.errors import TermsError
from kenosis.learning.sensations import FEELINGS, SENSATIONS
from kenosis.qualia.coordinator import EDEN, Runtime
from kenosis.qualia.terms import QLevel

MEANING: Mapping[QLevel, str] = {
    QLevel.SEMANTIC: "только слова",
    QLevel.SENSORY: "ощущение",
    QLevel.AFFECTIVE: "чувство",
    QLevel.MNEMONIC: "эпизод памяти",
    QLevel.EMPATHIC: "общая мысль",
    QLevel.UNITY: "авторство неразличимо",
}
# Боль требует отдельного разрешения (референс, §4.1), поэтому в общий договор не входит.
QUALITIES: Mapping[QLevel, Mapping[str, str]] = {
    QLevel.SENSORY: {n: c for n, c in SENSATIONS.items() if not c.startswith("pain")},
    QLevel.AFFECTIVE: FEELINGS,
    QLevel.MNEMONIC: {"эпизод": "memory.episode"},
    QLevel.EMPATHIC: {"мысль": "attention.thought"},
}
_ENGLISH = {
    "cold": "холод", "warmth": "тепло", "warm": "тепло", "touch": "касание", "surf": "прибой", "salt": "соль",
    "sadness": "печаль", "joy": "радость", "fear": "страх", "anxiety": "тревога", "longing": "тоска",
}  # fmt: skip
_NAMES = {channel: name for named in QUALITIES.values() for name, channel in named.items()}
MAX_TEXT = 500


def parse_level(raw: str) -> QLevel:
    """Прочитать глубину: «Q-2», «q2» или просто «2»."""
    found = re.fullmatch(r"(?:q[-–—‑]?)?([0-5])", raw.strip().strip(".,!:;»«").lower())
    if found is None:
        raise TermsError("назовите глубину от Q-0 до Q-5, например Q-2")
    return QLevel(int(found[1]))


def bench(level: QLevel) -> Runtime:
    """Сборка с пределом, который выбрал ведущий. По умолчанию действует EDEN."""
    if level is QLevel.UNITY:
        raise TermsError("Q-5 — диагноз, а не предел. Предел не бывает выше Q-4")
    return EDEN if level is EDEN.max_level else Runtime("DIRECTOR BENCH", level)


def quality_name(channel: str) -> str:
    """Русское имя качества. У незнакомого остаётся имя канала."""
    return _NAMES.get(channel, channel)


def plain(text: str) -> str:
    """Одна строка без управляющих символов."""
    return "".join(c for c in " ".join(text.split()) if c.isprintable()).strip()


def fragment(what: str) -> str:
    """Слова голоса, которые станут эпизодом или мыслью."""
    return plain(what)[:MAX_TEXT].strip("«»\"' ")


def content(level: QLevel, what: str) -> tuple[str, str]:
    """Канал и то, чем делится голос. Ощущения и чувства названы заранее, остальное — его слова."""
    text = fragment(what)
    if not text:
        raise TermsError(f"не сказано, чем делиться. {how_to_share(level)}")
    named = QUALITIES[level]
    if level in (QLevel.MNEMONIC, QLevel.EMPATHIC):
        return next(iter(named.values())), text
    for word in re.findall(r"\w+", text.lower()):
        word = _ENGLISH.get(word, word)
        for name, channel in named.items():
            if word.startswith(name[:4]):
                return channel, name
    raise TermsError(f"на {level} можно разделить только: {', '.join(named)}")


def how_to_share(level: QLevel) -> str:
    """Подсказка голосу, чем и как делятся на этой глубине."""
    if level is QLevel.MNEMONIC:
        return "/разделить <короткий эпизод из твоей истории> — остальные проживут его от первого лица"
    if level is QLevel.EMPATHIC:
        return ("/разделить <продолжение мысли> — продолжить общую мысль вслед за остальными."
                " Сближает то, что вы прожили вместе")
    return f"/разделить <одно из: {', '.join(QUALITIES[level])}> — остальные почувствуют это сами"
