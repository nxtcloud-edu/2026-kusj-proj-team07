"""요청의 card_reading 검증. 클라이언트는 card_id와 orientation만 보내고 의미와 테마는 서버가 채운다."""
from __future__ import annotations

from typing import Any

from service import cards
from service.services.common import ServiceError, check_keys


def parse_card_reading(raw: Any) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ServiceError("INVALID_REQUEST", "카드 입력 형식이 올바르지 않아요.", {"fields": ["card_reading"]})
    check_keys(raw, {"card_id", "orientation"}, "card_reading")
    card_id, orientation = raw.get("card_id"), raw.get("orientation")
    if not isinstance(card_id, str) or card_id not in cards.id_to_name():
        raise ServiceError("INVALID_REQUEST", "알 수 없는 카드예요.", {"fields": ["card_reading.card_id"]})
    if orientation not in cards.ORIENTATION_KO:
        raise ServiceError("INVALID_REQUEST", "카드 방향은 정방향 또는 역방향이어야 해요.", {"fields": ["card_reading.orientation"]})
    return cards.card_info(card_id, orientation)