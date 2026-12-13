# Feature: personalized-tarot-dating-service, Property 10: 카드 검증과 ID 왕복
from hypothesis import given, settings, strategies as st

from service import cards
from service.content import content
from tarot_cards import TAROT_CARDS, normalize_card
from tests.service_helpers import client


def test_card_ids_unique_and_round_trip():
    ids = [cards.card_id_for(n) for n in TAROT_CARDS]
    assert len(ids) == len(set(ids)) == 78
    for cid, name in cards.id_to_name().items():
        assert cid.startswith("card:") and not cid.startswith("character:")
        assert cards.card_id_for(normalize_card(name)) == cid
    assert cards.card_id_for("The Fool") == "card:major_00_the_fool"
    assert cards.card_id_for("The Sun") == "card:major_19_the_sun"
    assert cards.card_id_for("Three of Cups") == "card:cups_03_three_of_cups"
    assert cards.card_id_for("King of Pentacles") == "card:pentacles_14_king_of_pentacles"


def test_card_meanings_match_existing_card_list():
    data = cards.meanings()
    assert set(data["cards"]) == set(cards.id_to_name())
    assert set(data["themes"]) == set(content()["themes"])
    for cid, entry in data["cards"].items():
        assert entry["name_en"] == cards.id_to_name()[cid]
        assert entry["name_ko"] and entry["meaning_upright_ko"] and entry["meaning_reversed_ko"]
        assert entry["meaning_upright_ko"] != entry["meaning_reversed_ko"]
        assert entry["theme"] in data["themes"]


@settings(max_examples=100, deadline=None)
@given(st.sampled_from(TAROT_CARDS), st.sampled_from(["", " ", "  "]), st.booleans())
def test_property_10_normalized_names_map_to_same_id(name, pad, upper):
    raw = pad + (name.upper() if upper else name.lower()) + pad
    assert cards.card_id_for(raw) == cards.card_id_for(name)


def test_cards_endpoint():
    body = client.get("/api/cards").json()
    assert body["total"] == 78 and len(body["cards"]) == 78
    assert {"card_id", "name_en", "name_ko"} <= set(body["cards"][0])
    assert "확정하지 않습니다" in body["note"]