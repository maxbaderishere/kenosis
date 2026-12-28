"""Кэш обученных весов. Изменился код обучения или версия torch — учим заново."""

from __future__ import annotations

import hashlib
import inspect
import logging
import os
from functools import partial
from pathlib import Path

import torch
from torch import nn

CACHE_DIR = Path(__file__).resolve().parents[2] / ".cache"
log = logging.getLogger(__name__)


def trained(name: str, model: nn.Module, train: partial[None]) -> None:
    """Загрузить веса ``model`` или обучить её и сохранить результат."""
    source = Path(inspect.getfile(train.func)).read_bytes() + torch.__version__.encode()
    path = CACHE_DIR / f"{name}-{hashlib.sha256(source).hexdigest()[:12]}.pt"
    if path.exists():
        model.load_state_dict(torch.load(path, weights_only=True))
        return
    log.info("обучаю %s", name)
    train()
    CACHE_DIR.mkdir(exist_ok=True)
    # Запись через временный файл: рядом может учиться другой процесс.
    draft = path.with_suffix(f".{os.getpid()}.tmp")
    torch.save(model.state_dict(), draft)
    draft.replace(path)
