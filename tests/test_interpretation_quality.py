"""해석 품질의 구조적 기준. 문장의 실제 품질은 사람 평가로 확인한다(docs/TAROT_INTERPRETATION_AUDIT.md 12장)."""
import re

import pytest

from service import cards, reading
from service.reading_content import card_interpretation, focus_symbol, josa
from tests.service_helpers import use_stub

SEVEN = ["card:major_17_the_star", "card:major_18_the_moon", "card:major_06_the_lovers", "card:major_13_death",
         "card:major_15_the_devil", "card:major_16_the_tower", "card:cups_02_two_of_cups"]


def love(cards3, topic="free", **sit):
    return dict(schema_version="1", spread_id="love_three", topic_id=topic,
                situation=dict(relationship_status="썸", emotion="불안", **sit),
                cards=[dict(position=i + 1, card_id=c, orientation=o) for i, (c, o) in enumerate(cards3)])


@pytest.mark.parametrize("cid", SEVEN)
def test_representative_cards_have_story_and_basis(cid):
    e = cards.knowledge()[cid]
    assert e["core"].endswith("카드") and len(e["story"]) >= 120 and e["misread"] and e["traditional_reversed"]
    for s in e["symbols"]:
        assert s["modern_basis"] in cards.BASIS and s["role_in_card"]
        assert isinstance(s["applies_to"], list)
        if s["modern_basis"] in ("관찰", "후대"):
            assert s["applies_to"] == []  # 출처가 확인되지 않은 의미는 리딩에서 고르지 않는다


def test_legacy_meanings_follow_knowledge_symbols():
    for cid, e in cards.knowledge().items():
        info = cards.card_info(cid, "upright")
        assert info["symbols_ko"] and set(info["symbols_ko"]) <= {s["name"] for s in e["symbols"] if s["verified"] is True}
        assert not any("수트 의미" in x for x in info["symbols_ko"])


def test_lens_sends_knowledge_without_coordinates():
    lens = cards.reading_lens("card:major_13_death", "reversed", "love", "breakup")
    assert lens["knowledge"]["misread"] and lens["knowledge"]["meaning_here"] == cards.knowledge()["card:major_13_death"]["reversed"]
    assert lens["knowledge"]["topic_hint"] == cards.knowledge()["card:major_13_death"]["topics"]["이별·회복"]
    assert lens["motifs"][0]["waite"] and "bounds" not in str(lens) and cards.reading_lens("card:swords_07_seven_of_swords") == {}


@pytest.mark.parametrize("cid", SEVEN)
def test_interpretation_explains_why(cid):
    payload = {"reading_kind": "love", "topic": {"id": "couple"}, "situation": {}}
    c = {**cards.card_info(cid, "upright"), "position": 1, "position_key": "current", "position_name": "우리의 일상", "position_role": "관찰"}
    m = focus_symbol(c, payload)
    text = card_interpretation(c, payload)
    assert m["modern_basis"] not in ("관찰", "후대")
    assert m["name"] in text and m["observation"] in text and m["waite"] in text and m["role_in_card"] in text
    assert len(text) <= 600 and not text.endswith("…")


def test_reversed_card_is_explained_in_its_own_sentence():
    payload = {"reading_kind": "love", "situation": {}}
    c = {**cards.card_info("card:major_18_the_moon", "reversed"), "position": 2, "position_key": "challenge", "position_name": "어려움", "position_role": "r"}
    text = card_interpretation(c, payload)
    assert "역방향으로 나왔어요. 오해가 조금씩 풀리는 중일 수도" in text and len(text) <= 600


def test_synthesis_follows_the_cards(monkeypatch):
    use_stub(monkeypatch)
    a = reading.handle("love", love([(SEVEN[0], "upright"), (SEVEN[1], "upright"), (SEVEN[3], "upright")]), guest=True)[1]["reading"]
    b = reading.handle("love", love([(SEVEN[2], "upright"), (SEVEN[5], "upright"), (SEVEN[6], "upright")]), guest=True)[1]["reading"]
    assert a["synthesis"] != b["synthesis"] and "연인" in b["synthesis"] and "탑" in b["synthesis"]
    assert "상대의 마음이나 관계의 결과를 알려 주지는 않아요" in a["synthesis"]


def test_topic_title_does_not_name_frightening_cards(monkeypatch):
    use_stub(monkeypatch)
    r = reading.handle("love", love([(SEVEN[0], "upright"), (SEVEN[4], "upright"), (SEVEN[3], "upright")], "contact"), guest=True)[1]["reading"]
    assert not re.search("죽음|악마|탑", r["title"])


def test_korean_particles():
    assert josa("'회복'", "이에요", "예요") == "'회복'이에요" and josa("'상태'", "이에요", "예요") == "'상태'예요"
    assert josa("'불안'", "이네요", "네요") == "'불안'이네요" and josa("별(정방향)", "이", "가") == "별(정방향)이"
    assert josa("'균열'", "으로", "로") == "'균열'로" and josa("'회복'", "으로", "로") == "'회복'으로"


@pytest.mark.parametrize("kind", ["love", "comfort"])
def test_no_quote_particle_errors_in_stub_text(monkeypatch, kind):
    use_stub(monkeypatch)
    if kind == "love":
        body = love([(SEVEN[0], "upright"), (SEVEN[1], "reversed"), (SEVEN[5], "upright")])
    else:
        body = dict(schema_version="1", spread_id="comfort_one", situation=dict(emotion="불안", comfort_style="solution"),
                    cards=[dict(position=1, card_id=SEVEN[4], orientation="reversed")])
    r = reading.handle(kind, body, guest=True)[1]["reading"]
    text = str(r)
    # 받침 없는 말 뒤 '이에요/을/은', 받침 있는 말 뒤 '예요/를/는' 같은 자동 결합 오류가 없어야 한다.
    for m in re.finditer(r"([가-힣])['’](이에요|예요|을|를|은|는|이네요|네요)", text):
        final = (ord(m.group(1)) - 0xAC00) % 28 != 0
        assert m.group(2) in (("이에요", "을", "은", "이네요") if final else ("예요", "를", "는", "네요")), m.group(0)

def test_legacy_basis_and_relationships_are_available_to_both_views():
    for cid in cards.knowledge():
        for s in cards.verified_symbols(cid):
            if s.get("modern"):
                assert s["modern_basis"] in (*cards.BASIS, "근거 미분류")
    for cid in ("card:major_10_wheel_of_fortune", "card:major_03_the_empress", SEVEN[1]):
        lens = cards.reading_lens(cid, "reversed", "love")
        assert lens["knowledge"]["story"] and lens["knowledge"]["misread"]
        assert lens["knowledge"]["source"] and lens["knowledge"]["waite_part"]
        assert all(s["role_in_card"] and s["verified"] for s in lens["motifs"])


def test_only_first_interactive_reading_uses_local_images():
    from service.ai.gemini_core import model_contents
    from service.ai.module import AIRequest
    import json
    context = dict(reading_kind="love", cards=[
        {"card_id": cid, "position": i} for i,cid in enumerate(
            ("card:major_10_wheel_of_fortune", "card:major_03_the_empress", SEVEN[1]), 1)],
        pre_reading=[{"user":"고민", "assistant":{"focus":"함께 볼까요?"}}])
    parts = model_contents(AIRequest("reading_love", "", context))
    assert len(parts)==7 and json.loads(parts[0])["cards"] == context["cards"]
    for i,card in enumerate(context["cards"]):
        assert card["card_id"] in parts[2*i+1]
        assert parts[2*i+2].inline_data.mime_type == "image/jpeg"
    follow = dict(context=context, history=[], message="더 설명해 주세요.")
    assert isinstance(model_contents(AIRequest("conversation", "", follow)), str)
    assert isinstance(model_contents(AIRequest("reading_love", "", dict(context,pre_reading=[]))), str)


def test_love_provider_does_not_require_an_example_for_every_reading():
    from service.ai.schemas import GEMINI_SCHEMAS
    schema = GEMINI_SCHEMAS["reading_love"].model_json_schema()
    assert set(schema["required"]) == {"title", "summary", "cards"}
    assert {"draft", "change", "focus_position"} <= schema["properties"].keys()
