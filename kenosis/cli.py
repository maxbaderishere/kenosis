"""Командная строка. Без аргументов открывается приложение, где есть всё сразу.

Каждая команда импортирует своё сама: словарю не нужно ждать загрузки PyTorch.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence

from kenosis.stage import Stage
from kenosis.stories import STORIES
from kenosis.terminal import terminal_writer

Run = Callable[[argparse.Namespace, Stage], int]  # возвращает код выхода


class UsageError(Exception):
    """Команда не может начаться с такими аргументами."""


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # консоль Windows по умолчанию не UTF-8
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            parser.error("приложению нужен терминал, для скриптов выберите команду")
        from kenosis.app import KenosisApp
        KenosisApp().run()
        return 0
    run: Run = args.run
    try:
        return run(args, Stage(terminal_writer(getattr(args, "color", "auto")), print))
    except UsageError as error:
        parser.error(str(error))


def _parser() -> argparse.ArgumentParser:
    colors = argparse.ArgumentParser(add_help=False)
    colors.add_argument("--color", choices=("auto", "always", "never"),
                        default=argparse.SUPPRESS, help="цвет вывода (по умолчанию auto)")
    parser = argparse.ArgumentParser(prog="kenosis", parents=[colors],
                                     description="Провиденс, QUALIA, Нулевые пространства",
                                     epilog="Без команды открывается приложение с меню.")
    commands = parser.add_subparsers(dest="command")

    def command(name: str, run: Run, about: str) -> argparse.ArgumentParser:
        added = commands.add_parser(name, parents=[colors], help=about)
        added.set_defaults(run=run)
        return added

    command("list", _list, "показать сценарии")
    _play_options(command("play", _play, "разыграть сюжет с персонажами"))
    command("run", _run, "разыграть сценарии").add_argument("names", nargs="+", metavar="имя|all")
    command("console", _console, "войти в Белый океан Габриэлом")
    _observe_options(command("observe", _observe, "запустить Нулевое пространство и управлять им извне"))
    command("lexicon", _lexicon, "словарь Плеромы").add_argument(
        "term", nargs="?", default="", help="часть имени, например tehom")
    return parser


def _play_options(play: argparse.ArgumentParser) -> None:
    play.add_argument("story", choices=STORIES)
    play.add_argument("--live", action="store_true", help="подключить API моделей с инструментами")
    play.add_argument("--mix", action="store_true",
                      help="с --live чередовать DeepSeek, Gemini и GPT через OpenRouter (платно, по умолчанию в council)")
    play.add_argument("--brain", action="append", default=[], metavar="ИМЯ=СЛОТ",
                      help="с --live назначить A, B, DEEPSEEK, GEMINI или GPT")
    play.add_argument("--rounds", type=int, choices=range(1, 11), metavar="N",
                      help="предел раундов от 1 до 10, по умолчанию 1 в council, 2 в shore")


def _observe_options(observe: argparse.ArgumentParser) -> None:
    observe.add_argument("names", nargs="*", metavar="ИМЯ", help="состав, по умолчанию Альфа и Бета")
    observe.add_argument("--brain", action="append", default=[], metavar="ИМЯ=СЛОТ",
                         help="с --live назначить A, B, DEEPSEEK, GEMINI, GPT или LOCAL без запросов")
    observe.add_argument("--ark", action="store_true", help="сценарий «У Завесы»")
    observe.add_argument("--live", action="store_true", help="отправлять события в API вместо локальной демонстрации")
    observe.add_argument("--mix", action="store_true",
                         help="с --live чередовать DeepSeek, Gemini и GPT через OpenRouter (платно)")
    observe.add_argument("--sonnet", action="store_true",
                         help="с --live использовать платный Claude Sonnet 5.6 для всех голосов")
    observe.add_argument("--endless", action="store_true",
                         help="бесконечный диалог Claude Sonnet 5.6 без предела запросов, платно")
    observe.add_argument("--level", type=int, choices=range(5), default=1, metavar="N",
                         help="потолок глубины связи Q-0…Q-4, по умолчанию 1")
    observe.add_argument("--rounds", type=int, choices=range(1, 11), metavar="N",
                         help="без ввода с клавиатуры, по N запросов на голос (1–10)")


# --- команды ---


def _list(_: argparse.Namespace, stage: Stage) -> int:
    from kenosis.scenarios import SCENARIOS

    stage.rows((s.name, s.title) for s in SCENARIOS.values())
    stage.rows((f"play {key}", story.title) for key, story in STORIES.items())
    return 0


def _play(args: argparse.Namespace, stage: Stage) -> int:
    from kenosis.llm import ModelError
    from kenosis.play import play_session

    if args.mix and not args.live:
        raise UsageError("Для платного режима --mix нужен --live")
    council = args.story == "council"
    rounds = args.rounds or (1 if council else 2)
    try:
        asyncio.run(play_session(STORIES[args.story](), stage, rounds, args.live, args.brain,
                                 mix=council or args.mix))
    except ValueError as error:
        raise UsageError(str(error)) from error
    except ModelError as error:
        stage.log("ERROR", str(error))
        return 1
    return 0


def _run(args: argparse.Namespace, stage: Stage) -> int:
    from kenosis.scenarios import SCENARIOS

    if unknown := [name for name in args.names if name not in (*SCENARIOS, "all")]:
        raise UsageError(f"нет сценария {', '.join(unknown)}, доступны: {', '.join(SCENARIOS)}, all")
    for name in SCENARIOS if "all" in args.names else args.names:
        stage.banner(SCENARIOS[name].title)
        SCENARIOS[name].run(stage)
    return 0


def _console(_: argparse.Namespace, stage: Stage) -> int:
    from kenosis.console import converse

    asyncio.run(converse(stage=stage))
    return 0


def _observe(args: argparse.Namespace, stage: Stage) -> int:
    from kenosis.observe.casting import Voices
    from kenosis.observe.launch import observe_session
    from kenosis.observe.names import NAMES
    from kenosis.qualia.terms import QLevel

    if args.mix and (args.sonnet or args.endless):
        raise UsageError("--mix несовместим с --sonnet и --endless")
    if args.mix and not args.live:
        raise UsageError("Для платного режима --mix нужен --live")
    if args.sonnet and not args.live:
        raise UsageError("Для платного режима --sonnet нужен --live")
    voices = (Voices.ENDLESS if args.endless else Voices.SONNET if args.sonnet
              else Voices.MIX if args.mix else Voices.LIVE if args.live else Voices.LOCAL)
    try:
        done = asyncio.run(observe_session(
            stage, voices, ark=args.ark, rounds=args.rounds, names=args.names or NAMES,
            brains=args.brain, ceiling=QLevel(args.level),
        ))  # fmt: skip
    except ValueError as error:
        raise UsageError(str(error)) from error
    return 0 if done else 1


def _lexicon(args: argparse.Namespace, stage: Stage) -> int:
    from kenosis.lexicon import look_up

    found = look_up(args.term)
    for term in found:
        stage.line(str(term))
    if not found:
        stage.line(f"В словаре нет имени «{args.term}».")
    return 0 if found else 1
