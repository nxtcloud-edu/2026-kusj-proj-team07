"""캐릭터 콘텐츠 필드 검증 (love-profile-phase2, Requirements 6.1, 6.2, 6.6, 6.7)."""
from pathlib import Path

import pytest

from service.characters import all_characters, character_by_id, disclaimer
from service.tendency_core import CHARACTER_ID_PREFIX

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

EXPECTED = {
    "sun": ("DTN", "태양"),
    "empress": ("DTC", "여황제"),
    "magician": ("DIN", "마법사"),
    "star": ("DIC", "별"),
    "lovers": ("GTN", "연인"),
    "high_priestess": ("GTC", "여사제"),
    "fool": ("GIN", "바보"),
    "hermit": ("GIC", "은둔자"),
}
NEW_FIELDS = [
    "card_connection", "friction_point", "comfort_environment",
    "affection_style", "conflict_watch", "date_fit", "reflection_question",
]
ALL_FIELDS = ["name_ko", "tagline", "image_url", "strength"] + NEW_FIELDS


def _char(slug):
    c = character_by_id(CHARACTER_ID_PREFIX + slug)
    assert c is not None, f"character {slug} missing"
    return c


def test_exactly_eight_characters():
    assert {c["id"] for c in all_characters()} == {CHARACTER_ID_PREFIX + s for s in EXPECTED}


@pytest.mark.parametrize("slug", list(EXPECTED))
def test_all_content_fields_non_empty(slug):
    c = _char(slug)
    for f in ALL_FIELDS:
        assert isinstance(c.get(f), str) and c[f].strip(), f"{slug}.{f} empty"


@pytest.mark.parametrize("slug", list(EXPECTED))
def test_existing_identity_fields_unchanged(slug):
    c = _char(slug)
    code, name = EXPECTED[slug]
    assert c["id"] == CHARACTER_ID_PREFIX + slug
    assert c["type_code"] == code
    assert c["name_ko"] == name


@pytest.mark.parametrize("slug", list(EXPECTED))
def test_image_file_exists(slug):
    url = _char(slug)["image_url"]
    assert url and url.startswith("/"), f"{slug} image_url not local: {url}"
    path = WEB_DIR / url.lstrip("/")
    assert path.is_file(), f"{slug} image missing: {path}"


@pytest.mark.parametrize("field", NEW_FIELDS)
def test_new_fields_distinct_across_characters(field):
    values = [c[field] for c in all_characters()]
    assert len(set(values)) == len(values), f"{field} has duplicates"


def test_disclaimer_mentions_symbolic_design():
    assert "상징" in disclaimer()
