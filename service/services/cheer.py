"""개인화 응원 메시지 (카드 선택은 선택 사항)."""
from __future__ import annotations

from typing import Any

from service.content import compose_cheer
from service.services import ai_flow
from service.services.common import (
    SOURCE_LABELS, ServiceError, ai_payload, base_character, check_keys, empty_result, error_result,
    load_profile, parse_situation, require_object,
)
from service.services.cards_input import parse_card_reading

SERVICE = "cheer"


def handle(payload: Any) -> tuple[int, dict]:
    try:
        payload = require_object(payload)
        check_keys(payload, {"schema_version", "profile", "situation", "card_reading"}, "request")
        profile, character = load_profile(payload)
        situation = parse_situation(payload.get("situation"))
        card = parse_card_reading(payload.get("card_reading"))
    except ServiceError as e:
        return error_result(SERVICE, e)

    body, source, error = ai_flow.generate("cheer", ai_payload(profile, character, situation, card), compose_cheer)
    result = empty_result(SERVICE)
    result.update(
        success=True,
        fallback_used=source == "fallback",
        ai_source=source,
        source_label=SOURCE_LABELS[source],
        base_character=base_character(character),
        situational_card=card and public_card(card),
        card_drawn=card is not None,
        cheer={"message": body["message"], "small_action": body["small_action"]},
        error=error,
    )
    return 200, result


def public_card(card: dict) -> dict:
    return {k: card[k] for k in ("id", "card_id", "name_ko", "name_en", "orientation", "orientation_ko", "meaning", "theme", "theme_label", "symbols_ko", "image_url")}