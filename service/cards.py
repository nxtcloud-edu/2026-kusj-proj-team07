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
    entries = json.loads((DATA_DIR / "card_knowledge.json").read_text(encoding="utf-8"))
    for entry in entries.values():
        for symbol in entry["symbols"]:
            if symbol.get("modern") and not symbol.get("modern_basis"):
                symbol["modern_basis"] = "근거 미분류"
    return entries


def verified_symbols(card_id):
    return [s for s in knowledge().get(card_id, {}).get("symbols", []) if s.get("verified") is True]


# 카드 지식은 도감, 체험 모드, Gemini 리딩, 대화, Live가 같은 곳에서 가져간다.
# 근거 수준: 관찰(그림에 보임) · 원전(Waite 본문) · 전통(점술 목록) · 후대(출처 확인 필요) · 응용(LOVE ARCANA 적용)
BASIS = ("관찰", "원전", "전통", "후대", "응용")
TOPIC_KEYS = {"crush": "썸", "contact": "썸", "new": "돌아보기", "breakup": "이별·회복", "couple": "연애",
              "free": "돌아보기", "comfort": "위로", "date": "데이트"}
MOTIF_KEYS = ("symbol_id", "name", "aliases", "observation", "waite", "role_in_card", "modern", "modern_basis",
              "relationship", "applies_to", "avoid_when")


def motif(symbol):
    """리딩에 쓰는 상징 정보. 좌표(bounds)는 화면만 쓰고 AI나 토큰에는 넣지 않는다."""
    return {k: symbol[k] for k in MOTIF_KEYS if symbol.get(k) not in (None, "", [])}


def topic_key(kind, topic_id=None):
    return TOPIC_KEYS.get(topic_id or "") or TOPIC_KEYS.get(kind or "")


def card_story(card_id, orientation="upright", kind=None, topic_id=None):
    """선택한 카드 한 장의 고정 지식. 지식이 없는 카드는 None(예전 요약 의미만 쓴다)."""
    entry = knowledge().get(card_id)
    if not entry:
        return None
    key = topic_key(kind, topic_id)
    view = {"source": entry.get("source"), "waite_part": entry.get("part"), "core": entry.get("core"), "story": entry.get("story") or entry.get("scene"), "scene": entry.get("scene"),
            "misread": entry.get("misread"), "waite": entry.get("waite"), "traditional": entry.get("traditional"),
            "traditional_reversed": entry.get("traditional_reversed"), "meaning_here": entry.get(orientation),
            "warning": entry.get("warning"), "topic_hint": (entry.get("topics") or {}).get(key) if key else None}
    return {k: v for k, v in view.items() if v}


def usable(symbol, boundary=None):
    """리딩에서 의미를 붙여도 되는 상징인지. 후대(출처 미확인)와 의미 없는 관찰 항목은 제외한다."""
    return symbol.get("modern_basis") not in ("후대", "관찰") and boundary not in (symbol.get("avoid_when") or [])


def reading_lens(card_id, orientation="upright", kind=None, topic_id=None):
    """선택된 카드의 지식과 상징만 제공한다. 좌표·이미지·전체 도감은 보내지 않는다."""
    symbols = verified_symbols(card_id)
    story = card_story(card_id, orientation, kind, topic_id)
    if not symbols or not story:
        return {}
    return {"traditional": story.get("traditional", ""), "knowledge": story, "motifs": [dict(motif(s), verified=True) for s in symbols]}