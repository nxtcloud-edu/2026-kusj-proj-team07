"""상황별 타로 해석과 관계 조언. 카드 없이도 성향과 현재 상황만으로 조언한다."""
from __future__ import annotations

from typing import Any

from service.content import compose_advice
from service.services import ai_flow
from service.services.cards_input import parse_card_reading
from service.services.cheer import public_card
from service.services.common import (
    SOURCE_LABELS, ServiceError, ai_payload, base_character, check_keys, empty_result, error_result,
    load_profile, parse_situation, require_object,
)

SERVICE = "advice"
DISCLAIMER = ("재미와 자기 탐색을 위한 해석이에요. 카드와 성향은 미래, 상대의 속마음, "
              "관계의 결과를 확정하지 않아요. 결정은 언제나 나의 바람과 대화를 우선해 주세요.")


def handle(payload: Any) -> tuple[int, dict]:
    try:
        payload = require_object(payload)
        check_keys(payload, {"schema_version", "profile", "situation", "card_reading"}, "request")
        profile, character = load_profile(payload)
        situation = parse_situation(payload.get("situation"))
        card = parse_card_reading(payload.get("card_reading"))
    except ServiceError as e:
        return error_result(SERVICE, e)

    purpose = "advice_card" if card else "advice_nocard"
    body, source, error = ai_flow.generate(purpose, ai_payload(profile, character, situation, card), compose_advice)
    if not card:
        body["card_insight"] = None  # 카드가 없으면 카드 해석을 보여 주지 않는다
    result = empty_result(SERVICE)
    result.update(
        success=True,
        fallback_used=source == "fallback",
        ai_source=source,
        source_label=SOURCE_LABELS[source],
        base_character=base_character(character),
        situational_card=public_card(card) if card else None,
        card_drawn=card is not None,
        advice={**body, "disclaimer": DISCLAIMER},
        error=error,
    )
    return 200, result