from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Sequence


@dataclass(slots=True)
class LocalizedText:
    en: str
    zh: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def localized_text(en: str, zh: str) -> LocalizedText:
    return LocalizedText(en=en, zh=zh)


def localized_text_list(en_items: Sequence[str], zh_items: Sequence[str]) -> list[LocalizedText]:
    if len(en_items) != len(zh_items):
        raise ValueError("localized text lists must have the same length")
    return [localized_text(en, zh) for en, zh in zip(en_items, zh_items)]
