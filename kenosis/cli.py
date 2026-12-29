"""Командная строка. Без аргументов открывается приложение, где есть всё сразу.

Каждая команда импортирует своё сама: словарю не нужно ждать загрузки PyTorch.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from kenosis.stage import Stage
from kenosis.terminal import terminal_writer

Run = Callable[[argparse.Namespace, Stage], int]  # возвращает код выхода


class UsageError(Exception):
    """Команда не может начаться с такими аргументами."""


def main(argv: Sequence[str] | None = None) -> int:
    """Разобрать аргументы и запустить выбранный режим. Вернуть код завершения процесса."""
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

    command("list", _list, "показать пользовательские сценарии из simulations")
    run = command("run", _observe, "открыть сценарий по имени из списка или пути к JSON")
    run.add_argument("plan", metavar="СЦЕНАРИЙ")
    run.set_defaults(names=[], level=None, ark=False)
    _voice_options(run)
    observe = command("observe", _observe, "задать состав участников или открыть свой JSON")
    observe.add_argument("names", nargs="*", metavar="ИМЯ", help="имена участников")
    observe.add_argument("--plan", metavar="ФАЙЛ", help="сценарий из конструктора")
    observe.add_argument("--level", type=int, choices=range(5), metavar="N",
                         help="потолок глубины связи Q-0…Q-4, по умолчанию 1")
    observe.add_argument("--ark", action="store_true",
                         help="путь к Ковчегу: вдвоём на Q-4 его можно вскрыть, и это завершит симуляцию")
    _voice_options(observe)
    city = command("city", _city, "город и два мира: три фракции, Метатрон и ночи в Нулевом пространстве")
    city.add_argument("--days", type=int, default=10, metavar="N", help="сколько дней прожить, по умолчанию 10")
    city.add_argument("--seed", type=int, default=1, metavar="N",
                      help="начальное число: с одним числом по простым правилам выходит одна история")
    city.add_argument("--ollama", action="store_true",
                      help="персонажами управляет модель на этом компьютере, бесплатно. Без флага — простые правила")
    city.add_argument("--model", default="", metavar="МОДЕЛЬ", help="с --ollama: какая из скачанных моделей")
    command("lexicon", _lexicon, "словарь Плеромы").add_argument(
        "term", nargs="?", default="", help="часть имени, например tehom")
    return parser


def _voice_options(observe: argparse.ArgumentParser) -> None:
    observe.add_argument("--brain", action="append", default=[], metavar="ИМЯ=СЛОТ",
                         help="с --live назначить A, B, DEEPSEEK, GEMINI, GPT, с --ollama QWEN или GEMMA, "
                              "LOCAL — без запросов")
    observe.add_argument("--ollama", action="store_true",
                         help="модели на этом компьютере через Ollama, бесплатно и без предела запросов")
    observe.add_argument("--model", default="", metavar="МОДЕЛЬ",
                         help="с --ollama: какая скачанная модель говорит за всех, имена покажет ollama list")
    observe.add_argument("--live", action="store_true", help="отправлять события в API вместо локальной демонстрации")
    observe.add_argument("--mix", action="store_true",
                         help="с --live чередовать DeepSeek, Gemini и GPT через OpenRouter (платно)")
    observe.add_argument("--sonnet", action="store_true",
                         help="с --live использовать платный Claude Sonnet 5.6 для всех голосов")
    observe.add_argument("--endless", action="store_true",
                         help="бесконечный диалог Claude Sonnet 5.6 без предела запросов, платно")
    observe.add_argument("--language", choices=("ru", "en"), default="ru",
                         help="на каком языке отвечают модели, по умолчанию ru")
    observe.add_argument("--rounds", type=int, metavar="N",
                         help="без ввода с клавиатуры, по N запросов на голос (1–10, с --ollama сколько угодно)")


# --- команды ---


def _list(_: argparse.Namespace, stage: Stage) -> int:
    from kenosis.observe.plan import PlanError, PlanStore

    store = PlanStore(Path("simulations"))
    files = store.titles()
    if not files:
        stage.line("Пока нет сценариев. Запустите kenosis без аргументов и создайте свой.")
        return 0
    rows = []
    for name, path in files.items():
        try:
            title = store.load(path).title
        except PlanError as error:
            title = f"Ошибка: {error}"
        rows.append((name, title))
    stage.rows(rows)
    return 0


def _observe(args: argparse.Namespace, stage: Stage) -> int:
    from kenosis.language import Language
    from kenosis.observe.casting import Voices
    from kenosis.observe.launch import simulate
    from kenosis.observe.names import distinct
    from kenosis.observe.plan import Part, Plan, PlanStore

    if args.plan is not None and (args.names or args.level is not None or args.ark):
        raise UsageError("Состав, --level и --ark задаёт сам сценарий, уберите их")
    if args.ollama and (args.live or args.mix or args.sonnet or args.endless):
        raise UsageError("--ollama несовместим с --live, --mix, --sonnet и --endless")
    if args.model and not args.ollama:
        raise UsageError("Для --model нужен --ollama")
    if args.mix and (args.sonnet or args.endless):
        raise UsageError("--mix несовместим с --sonnet и --endless")
    if args.mix and not args.live:
        raise UsageError("Для платного режима --mix нужен --live")
    if args.sonnet and not args.live:
        raise UsageError("Для платного режима --sonnet нужен --live")
    voices = (Voices.OLLAMA if args.ollama else Voices.ENDLESS if args.endless else Voices.SONNET if args.sonnet
              else Voices.MIX if args.mix else Voices.LIVE if args.live else Voices.LOCAL)
    try:
        if args.plan is not None:
            store = PlanStore(Path("simulations"))
            path = Path(args.plan)
            if args.command == "run":
                path = store.titles().get(args.plan, path)
            plan = store.load(path)
        else:
            if not args.names:
                raise UsageError("Укажите имена участников или --plan ФАЙЛ")
            plan = Plan(parts=tuple(Part(name) for name in distinct(args.names)),
                        ceiling=1 if args.level is None else args.level, ark=args.ark)
        done = asyncio.run(simulate(stage, plan, voices, rounds=args.rounds, brains=args.brain,
                                    model=args.model, language=Language(args.language)))
    except ValueError as error:
        raise UsageError(str(error)) from error
    return 0 if done else 1


def _city(args: argparse.Namespace, stage: Stage) -> int:
    from kenosis.city.factions import FACTIONS
    from kenosis.city.life import live
    from kenosis.city.minds import Mind, ModelMind
    from kenosis.llm import ModelError
    from kenosis.ollama import OLLAMA_MODELS, OllamaModel, ollama
    from kenosis.providers import configuration

    if args.model and not args.ollama:
        raise UsageError("Для --model нужен --ollama")
    minds: dict[str, Mind] | None = None
    try:
        if args.ollama:
            model = OllamaModel(args.model) if args.model else ollama(next(iter(OLLAMA_MODELS)), configuration())
            minds = {who: ModelMind(who, model) for who in FACTIONS}
            stage.note(f"За всех четверых решает {model.model} на этом компьютере.")
        asyncio.run(live(stage, seed=args.seed, days=args.days, minds=minds))
    except ValueError as error:
        raise UsageError(str(error)) from error
    except ModelError as error:
        stage.log("ERROR", str(error))
        return 1
    return 0


def _lexicon(args: argparse.Namespace, stage: Stage) -> int:
    from kenosis.lexicon import look_up

    found = look_up(args.term)
    for term in found:
        stage.line(str(term))
    if not found:
        stage.line(f"В словаре нет имени «{args.term}».")
    return 0 if found else 1
