"""Адаптеры форм мышления: как биологический и небиологический разум входит в Нулевое пространство."""

from kenosis.adapters.forms import BiologicalForm, Corpus, LatentForm, MindForm, Order
from kenosis.adapters.legacy import InvitationDeclined, NoGrounds, legacy_cognitive_adapter
from kenosis.adapters.null_space import Connection, FormAdapter, NullSpaceAdapter

__all__ = [
    "BiologicalForm",
    "Connection",
    "Corpus",
    "FormAdapter",
    "InvitationDeclined",
    "LatentForm",
    "MindForm",
    "NoGrounds",
    "NullSpaceAdapter",
    "Order",
    "legacy_cognitive_adapter",
]
