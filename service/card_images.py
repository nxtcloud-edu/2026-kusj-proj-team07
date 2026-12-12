"""카드 이미지 경로 관리.

이미지 파일과 출처는 data/card_images.json에 기록한다. 주소의 앞부분은 IMAGE_BASE_URL로 바꾼다.
- 기본(로컬): /img/cards  -> web/img/cards/<파일>
- S3 전환 시: IMAGE_BASE_URL=https://<bucket>.s3.<region>.amazonaws.com/cards 처럼 설정만 바꾼다.
이미지가 없는 카드는 None을 돌려준다. 다른 카드 그림으로 대신하지 않는다.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Any

from service.tendency_core import CHARACTER_ID_PREFIX, DATA_DIR

LOCAL_BASE = "/img/cards"

# 8종 기본 캐릭터는 이름이 같은 메이저 아르카나 그림을 쓴다(캐릭터와 상황 카드는 ID로 구분된다).
CHARACTER_CARD = {
    "sun": "card:major_19_the_sun",
    "empress": "card:major_03_the_empress",
    "magician": "card:major_01_the_magician",
    "star": "card:major_17_the_star",
    "lovers": "card:major_06_the_lovers",
    "high_priestess": "card:major_02_the_high_priestess",
    "fool": "card:major_00_the_fool",
    "hermit": "card:major_09_the_hermit",
}


@lru_cache(maxsize=1)
def manifest() -> dict[str, Any]:
    path = DATA_DIR / "card_images.json"
    if not path.exists():
        return {"cards": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def base_url() -> str:
    value = (os.getenv("IMAGE_BASE_URL") or "").strip()
    return value.rstrip("/") if value else LOCAL_BASE


def image_url(card_id: str) -> str | None:
    entry = manifest()["cards"].get(card_id)
    return f"{base_url()}/{entry['file']}" if entry else None


def character_card_id(character_id: str) -> str | None:
    return CHARACTER_CARD.get(character_id.removeprefix(CHARACTER_ID_PREFIX))


def character_image_url(character_id: str) -> str | None:
    card_id = character_card_id(character_id)
    return image_url(card_id) if card_id else None


def attribution() -> dict[str, str]:
    m = manifest()
    return {"deck": m.get("deck", ""), "source": m.get("source", ""), "license_note": m.get("license_note", "")}