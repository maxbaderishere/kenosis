"""Русские имена качеств. Отдельно от сетей: правка имён не должна переобучать их."""

from __future__ import annotations

from collections.abc import Mapping

SENSATIONS: Mapping[str, str] = {
    "холод": "thermal.cold.right_hand",
    "тепло": "thermal.warm.right_hand",
    "касание": "tactile.pressure",
    "боль": "pain.sharp",
    "прибой": "auditory.surf",
    "соль": "smell.salt",
}
FEELINGS: Mapping[str, str] = {
    "печаль": "affect.sadness",
    "радость": "affect.joy",
    "страх": "affect.fear",
    "тревога": "affect.anxiety",
    "тоска": "affect.longing",
}
