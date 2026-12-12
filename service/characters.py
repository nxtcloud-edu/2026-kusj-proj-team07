"""캐릭터와 활동 선호 데이터 로더 (data/*.json)."""
import json
from functools import lru_cache
from typing import Any

from service.card_images import character_card_id, character_image_url
from service.tendency_core import CHARACTER_BY_CODE, CHARACTER_ID_PREFIX, DATA_DIR


@lru_cache(maxsize=1)
def _raw() -> dict[str, Any]:
    return json.loads((DATA_DIR / "characters.json").read_text(encoding="utf-8"))


def all_characters() -> list[dict[str, Any]]:
    out = []
    for slug, c in _raw()["characters"].items():
        out.append(_with_image({"id": CHARACTER_ID_PREFIX + slug, **c}))
    return out


def character_by_id(character_id: str) -> dict[str, Any] | None:
    slug = character_id.removeprefix(CHARACTER_ID_PREFIX)
    c = _raw()["characters"].get(slug)
    return None if c is None else _with_image({"id": CHARACTER_ID_PREFIX + slug, **c})


def _with_image(c: dict[str, Any]) -> dict[str, Any]:
    return {**c, "image_card_id": character_card_id(c["id"]), "image_url": character_image_url(c["id"])}


def disclaimer() -> str:
    return _raw()["disclaimer"]


@lru_cache(maxsize=1)
def activity_options() -> dict[str, Any]:
    return json.loads((DATA_DIR / "activity_options.json").read_text(encoding="utf-8"))


def allowed_activity_ids() -> set[str]:
    return {o["id"] for o in activity_options()["options"]}


def max_activity_selections() -> int:
    return int(activity_options()["max_selections"])


assert set(CHARACTER_BY_CODE.values()) == set(_raw()["characters"].keys())