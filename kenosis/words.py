"""Сравнение русских слов без учёта окончаний."""

from __future__ import annotations

from os.path import commonprefix


def words(text: str) -> set[str]:
    """Значимые слова текста: от четырёх букв, без регистра и знаков."""
    plain = "".join(c if c.isalnum() else " " for c in text.lower().replace("ё", "е"))
    return {word for word in plain.split() if len(word) >= 4}


def same_word(a: str, b: str) -> bool:
    """Совпадает всё, кроме окончания: «китов» и «китах», «звёзды» и «звёзд»."""
    return len(commonprefix([a, b])) >= max(3, min(len(a), len(b)) - 2)
