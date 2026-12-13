"""상황별 타로 카드. 기존 tarot_cards.py의 78장 목록과 검증을 그대로 재사용한다.

카드 ID 규칙(design.md): 메이저는 목록 순서 card:major_<nn>_<slug>,
마이너는 card:<suit>_<nn>_<slug> (Ace=01 ... King=14). 기본 캐릭터 ID(character:...)와 겹치지 않는다.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from tarot_cards import MAJOR_ARCANA, RANKS, SUITS, TAROT_CARDS, normalize_card
from service.card_images import image_url
from service.tendency_core import DATA_DIR

CARD_PREFIX = "card:"
ORIENTATION_KO = {"upright": "정방향", "reversed": "역방향"}


def slug(name: str) -> str:
    return name.lower().replace(" ", "_")


def card_id_for(name: str) -> str:
    canonical = normalize_card(name)
    if canonical in MAJOR_ARCANA:
        return f"{CARD_PREFIX}major_{MAJOR_ARCANA.index(canonical):02d}_{slug(canonical)}"
    rank, _, suit = canonical.partition(" of ")
    return f"{CARD_PREFIX}{suit.lower()}_{RANKS.index(rank) + 1:02d}_{slug(canonical)}"


@lru_cache(maxsize=1)
def id_to_name() -> dict[str, str]:
    return {card_id_for(name): name for name in TAROT_CARDS}


@lru_cache(maxsize=1)
def meanings() -> dict[str, Any]:
    return json.loads((DATA_DIR / "card_meanings.json").read_text(encoding="utf-8"))


def theme_label(theme: str) -> str:
    return meanings()["themes"].get(theme, theme)


def card_info(card_id: str, orientation: str) -> dict[str, Any]:
    name = id_to_name()[card_id]
    entry = meanings()["cards"].get(card_id, {})
    theme = entry.get("theme", "reflection")
    meaning = entry.get("meaning_upright_ko" if orientation == "upright" else "meaning_reversed_ko")
    return {
        "id": card_id,
        "card_id": card_id,
        "name_en": name,
        "name_ko": entry.get("name_ko", name),
        "orientation": orientation,
        "orientation_ko": ORIENTATION_KO[orientation],
        "meaning": meaning or "카드의 기본 의미 정보가 아직 없어요.",
        "theme": theme,
        "theme_label": theme_label(theme),
        "symbols_ko": list(entry.get("symbols_ko", [])),
        "image_url": image_url(card_id),
    }


def card_list() -> list[dict[str, str]]:
    cards = meanings()["cards"]
    return [{"card_id": cid, "name_en": name, "name_ko": cards.get(cid, {}).get("name_ko", name), "image_url": image_url(cid)}
            for cid, name in id_to_name().items()]


assert len(TAROT_CARDS) == 78 and len(SUITS) == 4

@lru_cache(maxsize=1)
def knowledge():
    return json.loads((DATA_DIR / "card_knowledge.json").read_text(encoding="utf-8"))


def verified_symbols(card_id):
    return [s for s in knowledge().get(card_id, {}).get("symbols", []) if s.get("verified") is True]


def reading_lens(card_id):
    """선택된 카드의 도상 단서만 제공한다. 좌표·이미지·전체 도감은 보내지 않는다."""
    symbols = verified_symbols(card_id)
    if not symbols:
        return {}
    return {"traditional": knowledge()[card_id]["traditional"],
            "motifs": [{"symbol_id": s["symbol_id"], "name": s["name"], "scene": s["observation"]}
                       for s in symbols]}
