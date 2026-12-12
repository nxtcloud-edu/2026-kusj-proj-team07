import itertools

import pytest

from service import cards
from service.ai.errors import AICallError
from service.content import compose_advice, compose_cheer, content, service_options
from tests.service_helpers import TOP_KEYS, client, profile, scripted, situation, use_stub

STAR = {"card_id": "card:major_17_the_star", "orientation": "upright"}
BANNED = ["반드시", "될 거예요", "할 거예요", "좋아하고 있어요", "싫어하고 있어요", "이루어질", "헤어지게", "100%"]


def post(body):
    return client.post("/api/service/advice", json={"schema_version": "1", **body})


def test_advice_with_card(monkeypatch):
    stub = use_stub(monkeypatch)
    r = post({"profile": profile("GTN"), "situation": situation("연애 중", "서운함", "요즘 연락이 줄었어요"), "card_reading": STAR})
    body = r.json()
    assert r.status_code == 200 and set(body) == TOP_KEYS
    assert body["service"] == "advice" and body["ai_source"] == "stub" and body["card_drawn"] is True
    assert body["base_character"] == {"id": "character:lovers", "name_ko": "연인", "type_code": "GTN",
                                      "image_url": "/img/cards/major_06_the_lovers.jpg", "image_card_id": "card:major_06_the_lovers"}
    assert body["situational_card"]["image_url"] == "/img/cards/major_17_the_star.jpg"
    card = body["situational_card"]
    assert card["id"] == STAR["card_id"] and card["name_ko"] == "별" and card["orientation_ko"] == "정방향"
    assert card["meaning"] == cards.meanings()["cards"][STAR["card_id"]]["meaning_upright_ko"]
    adv = body["advice"]
    assert 1 <= len(adv["perspectives"]) <= 3 and 1 <= len(adv["conversation_methods"]) <= 3
    assert "별" in adv["card_insight"] and card["meaning"] in adv["card_insight"]
    assert "확정하지 않아요" in adv["disclaimer"]
    assert any("연인" in p for p in adv["perspectives"])
    sent = stub.calls[0]
    assert sent.purpose == "advice_card"
    assert sent.payload["card"]["meaning"] == card["meaning"] and sent.payload["card"]["theme"] == "rest"
    assert sent.payload["worry"] == "요즘 연락이 줄었어요"


def test_advice_without_card(monkeypatch):
    stub = use_stub(monkeypatch)
    body = post({"profile": profile("DIC"), "situation": situation("짝사랑", "혼란")}).json()
    assert body["success"] and body["card_drawn"] is False and body["situational_card"] is None
    assert body["advice"]["card_insight"] is None
    assert stub.calls[0].purpose == "advice_nocard" and "card" not in stub.calls[0].payload


def test_reversed_card_uses_reversed_meaning(monkeypatch):
    use_stub(monkeypatch)
    up = post({"profile": profile(), "situation": situation(), "card_reading": STAR}).json()["situational_card"]
    down = post({"profile": profile(), "situation": situation(), "card_reading": {**STAR, "orientation": "reversed"}}).json()["situational_card"]
    assert up["meaning"] != down["meaning"] and down["orientation_ko"] == "역방향"


def test_same_worry_different_profiles_get_different_methods(monkeypatch):
    use_stub(monkeypatch)
    sit = situation("썸", "불안", "먼저 연락해도 될까요")
    a = post({"profile": profile("DTN"), "situation": sit}).json()["advice"]
    b = post({"profile": profile("GIC"), "situation": sit}).json()["advice"]
    d = content()["directions"]
    assert d["D"]["method"] in a["conversation_methods"] and d["G"]["method"] in b["conversation_methods"]
    assert d["T"]["method"] in a["conversation_methods"] and d["I"]["method"] in b["conversation_methods"]
    assert a["conversation_methods"] != b["conversation_methods"]


def test_same_profile_different_situation_changes_advice(monkeypatch):
    use_stub(monkeypatch)
    a = post({"profile": profile(), "situation": situation("썸", "불안")}).json()["advice"]
    b = post({"profile": profile(), "situation": situation("이별 후", "지침")}).json()["advice"]
    statuses = content()["relationship_statuses"]
    assert statuses["썸"]["method"] in a["conversation_methods"]
    assert statuses["이별 후"]["method"] in b["conversation_methods"]
    assert content()["emotions"]["지침"]["validation"] in " ".join(b["perspectives"])


def test_profile_is_not_changed_by_requests(monkeypatch):
    use_stub(monkeypatch)
    p = profile("GIN", prefs=["walk"])
    before = dict(p)
    body = post({"profile": p, "situation": situation(), "card_reading": STAR}).json()
    assert p == before and body["base_character"]["type_code"] == "GIN"


@pytest.mark.parametrize("err", [AICallError("TIMEOUT"), AICallError("UPSTREAM", status=503), {"perspectives": []}])
def test_advice_fallback_keeps_card(monkeypatch, err):
    scripted(monkeypatch, [err, err])
    body = post({"profile": profile("GTC"), "situation": situation("연애 중", "외로움"), "card_reading": STAR}).json()
    assert body["fallback_used"] and body["error"]["category"] == "AI_CALL"
    assert body["situational_card"]["id"] == STAR["card_id"]
    assert "여사제" in body["advice"]["message"]
    assert "외로운 마음" in " ".join(body["advice"]["perspectives"])
    assert "별" in body["advice"]["card_insight"]


def test_advice_profile_error(monkeypatch):
    stub = use_stub(monkeypatch)
    r = post({"profile": {**profile(), "character_id": "character:fool"}, "situation": situation()})
    assert r.status_code == 422 and r.json()["error"]["code"] == "PROFILE_INVALID" and stub.calls == []


def test_advice_rejects_client_card_meaning(monkeypatch):
    use_stub(monkeypatch)
    out = post({"profile": profile(), "situation": situation(), "card_reading": {**STAR, "theme": "romance"}}).json()
    assert out["error"]["code"] == "INVALID_REQUEST" and "card_reading.theme" in out["error"]["details"]["fields"]


def test_rule_based_texts_do_not_make_deterministic_claims():
    codes = ["DTN", "GIC", "DIC", "GTN"]
    ids = list(cards.id_to_name())[::7]
    for code, status, emotion, cid, orient in itertools.product(
            codes, service_options()["relationship_statuses"], service_options()["emotions"][:4], ids[:3], ["upright", "reversed"]):
        p = profile(code)
        payload = {"character_id": p["character_id"], "character_name": "x", "type_code": code, "tendency_scores": p["tendency_scores"],
                   "relationship_status": status, "emotion": emotion, "card": {**cards.card_info(cid, orient)}}
        for detail in ("full", "basic"):
            text = str(compose_advice(payload, detail)) + str(compose_cheer(payload, detail))
            assert not [b for b in BANNED if b in text], (code, status, emotion, cid)