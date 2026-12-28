"""Цвета терминала не меняют текст и разметку журнала."""

import re

from kenosis.terminal import colorize, terminal_writer

SGR = re.compile(r"\x1b\[([0-9;]*)m")


def _foreground(line: str, marker: str) -> int | None:
    """Цвет перед меткой с учётом сброса оформления временной отметки."""
    prefix, suffix = line.split(marker, 1)
    assert "\x1b[0m" in suffix
    color = None
    for codes in SGR.findall(prefix):
        for code in map(int, (codes or "0").split(";")):
            if code in (0, 39):
                color = None
            elif 30 <= code <= 37 or 90 <= code <= 97:
                color = code
    return color


def test_log_levels_have_distinct_colors_and_reset() -> None:
    info, warn = colorize(
        "+00:01.700   [INFO]   A-1 admitted\n"
        "+00:05.740   [WARN]   A-1 / Receipt unavailable"
    ).splitlines()
    info_color = _foreground(info, "[INFO]")
    warn_color = _foreground(warn, "[WARN]")
    assert warn_color in (31, 91)
    assert info_color is not None and info_color != warn_color


def test_color_preserves_journal_layout_and_markdown_fences() -> None:
    journal = (
        "```text\nQUALIA SESSION / DEMO-042\n\n"
        "ACT STATUS:               IN_DOUBT\n"
        "+00:05.740   [WARN]   A-1 / IN_DOUBT\n```\n\n"
        "Квитанций недостаточно.\n"
    )
    colored = colorize(journal)
    assert SGR.search(colored)
    assert SGR.sub("", colored) == journal
    assert colored.startswith("```text\n")
    assert "\n```\n" in colored


def test_speech_is_not_telemetry() -> None:
    speech = "  PROVIDENCE: «[WARN]»"
    assert colorize(speech) == speech


def test_color_modes(monkeypatch, capsys) -> None:
    monkeypatch.setattr("kenosis.terminal._enable_ansi", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    text = "[WARN]   Receipt unavailable"
    terminal_writer()(text)
    assert capsys.readouterr().out == text + "\n"
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    terminal_writer()(text)
    assert capsys.readouterr().out == colorize(text) + "\n"
    terminal_writer("never")(text)
    assert capsys.readouterr().out == text + "\n"
    monkeypatch.setenv("NO_COLOR", "1")
    terminal_writer()(text)
    assert capsys.readouterr().out == text + "\n"
    terminal_writer("always")(text)
    assert capsys.readouterr().out == colorize(text) + "\n"


def test_severity_and_status_highlights() -> None:
    assert "\x1b[1;97;41m[CRITICAL]" in colorize("[CRITICAL]   Integrity at risk")
    assert "\x1b[1;91m[ERROR]" in colorize("[ERROR]   Check failed")
    assert _foreground(colorize("ACT STATUS:    IN_DOUBT"), "IN_DOUBT") == 91
    assert _foreground(colorize("[WARN]   Lost receipt"), "Lost receipt") == 91
