from pathlib import Path

import pytest

from service import card_images, cards, characters
from service.tendency_core import CHARACTER_BY_CODE
from tests.service_helpers import client, profile, situation, use_stub

IMG_DIR = Path(__file__).resolve().parent.parent / "web" / "img" / "cards"


def test_every_card_has_its_own_image_file():
    entries = card_images.manifest()["cards"]
    assert set(entries) == set(cards.id_to_name())  # 78장 모두, 다른 카드 없음
    files = [e["file"] for e in entries.values()]
    assert len(files) == len(set(files)) == 78
    for card_id, e in entries.items():
        assert e["file"] == card_id.removeprefix("card:") + ".jpg"  # 파일 이름이 카드 ID와 일치
        path = IMG_DIR / e["file"]
        assert path.exists() and path.read_bytes()[:3] == b"\xff\xd8\xff"  # JPEG
        assert e["license"].lower() == "public domain"
        assert e["source_page"].startswith("https://commons.wikimedia.org/wiki/File:")


def test_source_file_matches_card_number():
    entries = card_images.manifest()["cards"]
    assert entries["card:major_00_the_fool"]["source_file"] == "File:RWS Tarot 00 Fool.jpg"
    assert entries["card:major_19_the_sun"]["source_file"] == "File:RWS Tarot 19 Sun.jpg"
    assert entries["card:cups_03_three_of_cups"]["source_file"] == "File:Cups03.jpg"
    assert entries["card:pentacles_14_king_of_pentacles"]["source_file"] == "File:Pents14.jpg"
    for card_id, e in entries.items():
        group, nn = card_id.removeprefix("card:").split("_")[:2]
        assert nn in e["source_file"]


def test_attribution_is_recorded():
    a = card_images.attribution()
    assert "Pamela Colman Smith" in a["deck"] and a["source"] == "Wikimedia Commons" and a["license_note"]


def test_characters_use_matching_major_arcana():
    expected = {"sun": "The Sun", "empress": "The Empress", "magician": "The Magician", "star": "The Star",
                "lovers": "The Lovers", "high_priestess": "The High Priestess", "fool": "The Fool", "hermit": "The Hermit"}
    assert set(card_images.CHARACTER_CARD) == set(CHARACTER_BY_CODE.values())
    for slug, name in expected.items():
        card_id = card_images.CHARACTER_CARD[slug]
        assert cards.id_to_name()[card_id] == name
        c = characters.character_by_id("character:" + slug)
        assert c["image_url"] == "/img/cards/" + card_id.removeprefix("card:") + ".jpg"
        assert c["id"].startswith("character:") and c["image_card_id"] == card_id


def test_missing_image_is_none_not_substitute(monkeypatch):
    monkeypatch.setattr(card_images, "manifest", lambda: {"cards": {}})
    assert card_images.image_url("card:major_17_the_star") is None
    assert card_images.character_image_url("character:star") is None


def test_image_base_url_switch_for_s3(monkeypatch):
    monkeypatch.setenv("IMAGE_BASE_URL", "https://example-bucket.s3.ap-northeast-2.amazonaws.com/cards/")
    assert card_images.image_url("card:major_17_the_star") == "https://example-bucket.s3.ap-northeast-2.amazonaws.com/cards/major_17_the_star.jpg"


def test_api_exposes_images():
    body = client.get("/api/cards").json()
    assert all(c["image_url"] for c in body["cards"]) and body["image_attribution"]["source"] == "Wikimedia Commons"
    chars = client.get("/api/characters").json()["characters"]
    assert all(c["image_url"] for c in chars)
    assert client.get("/img/cards/major_17_the_star.jpg").status_code == 200


@pytest.mark.parametrize("orientation", ["upright", "reversed"])
def test_advice_returns_same_card_and_orientation(monkeypatch, orientation):
    use_stub(monkeypatch)
    cid = "card:swords_07_seven_of_swords"
    body = client.post("/api/service/advice", json={"schema_version": "1", "profile": profile(), "situation": situation(),
                                                    "card_reading": {"card_id": cid, "orientation": orientation}}).json()
    card = body["situational_card"]
    assert card["card_id"] == cid and card["orientation"] == orientation
    assert card["image_url"].endswith("swords_07_seven_of_swords.jpg") and card["symbols_ko"]