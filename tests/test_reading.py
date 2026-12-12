import copy

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from service import cards as card_data
from service import reading
from service.ai.errors import AICallError
from service.catalog import JsonCatalogRepository
from service.date_recommender import DateQuery, violations
from service.profile import create_profile_draft
from service.reading_content import compose_reading
from service.tendency_core import analyze
from tests.helpers import answers_for_code
from tests.service_helpers import client, scripted, use_stub

V2 = "tt-2.0.0"
STAR = {"position": 1, "card_id": "card:major_17_the_star", "orientation": "upright"}
THREE = [STAR, {"position": 2, "card_id": "card:swords_05_five_of_swords", "orientation": "reversed"},
         {"position": 3, "card_id": "card:cups_02_two_of_cups", "orientation": "upright"}]
SPREAD = {"love": "love_three", "comfort": "comfort_one", "date": "date_three"}


def prof(code="GIC", margin=None, rp=None, prefs=None):
    p = create_profile_draft(analyze(answers_for_code(code, version=V2, margin=margin), V2), prefs)
    if rp is not None:
        p["relationship_profile"] = {"version": "rp-1.0.0", "answers": rp}
    return p


def post(kind, cards=None, situation=None, profile=None, **extra):
    body = {"schema_version": "1", "profile": profile or prof(), "spread_id": SPREAD[kind],
            "cards": cards if cards is not None else (THREE if kind != "comfort" else [STAR]), **extra}
    if situation is not None:
        body["situation"] = situation
    elif kind == "love":
        body["situation"] = {"relationship_status": "연애 중", "emotion": "서운함", "worry": "요즘 연락이 줄었어요"}
    elif kind == "comfort":
        body["situation"] = {"emotion": "불안"}
    if kind == "date" and "request" not in extra:
        body["request"] = {"budget_krw": 40000, "time_min": 300}
    return client.post(f"/api/reading/{kind}", json=body)


def test_spreads_are_fixed_data():
    s = client.get("/api/spreads").json()["spreads"]
    assert [p["name_ko"] for p in s["love"]["positions"]] == ["현재 관계와 나의 마음", "마주하고 있는 어려움", "앞으로 나아갈 방향"]
    assert [p["name_ko"] for p in s["comfort"]["positions"]] == ["지금 나에게 필요한 메시지"]
    assert [p["name_ko"] for p in s["date"]["positions"]] == ["오늘의 분위기", "함께 경험하면 좋을 활동", "하루를 마무리하는 방법"]


@pytest.mark.parametrize("kind", ["love", "comfort", "date"])
def test_reading_keeps_drawn_cards_exactly(monkeypatch, kind):
    stub = use_stub(monkeypatch)
    r = post(kind)
    body = r.json()
    assert r.status_code == 200 and body["success"] and body["ai_source"] == "stub"
    sent = THREE if kind != "comfort" else [STAR]
    assert [(c["position"], c["card_id"], c["orientation"]) for c in body["cards"]] == [(c["position"], c["card_id"], c["orientation"]) for c in sent]
    assert [(c["position"], c["card_id"]) for c in body["reading"]["cards"]] == [(c["position"], c["card_id"]) for c in sent]
    for c in body["cards"]:
        info = card_data.card_info(c["card_id"], c["orientation"])
        assert c["meaning"] == info["meaning"] and c["image_url"] == info["image_url"] and c["position_name"]
    assert len(stub.calls) == 1 and stub.calls[0].purpose == f"reading_{kind}"  # 리딩 하나당 AI 요청 한 번
    if kind == "comfort":
        assert body["reading"]["connection"] is None and body["reading"]["message"] and body["reading"]["small_action"]
    else:
        assert body["reading"]["connection"]
    assert "정하지 않으며" in body["disclaimer"]


def test_ai_input_is_structured_and_minimal(monkeypatch):
    stub = use_stub(monkeypatch)
    post("love", profile=prof("DTN", margin=4, rp={"d1": "cool_down", "d3": "depends"}, prefs=["cafe"]))
    p = stub.calls[0].payload
    assert set(p) == {"reading_kind", "spread", "cards", "user", "relationship_profile", "situation"}
    assert p["user"]["test_version"] == V2 and [a["count"] for a in p["user"]["axes"]] == [4, 4, 4] and p["user"]["axes"][0]["of"] == 7
    assert "activity_preferences" not in p["user"]  # 사랑과 관계에는 필요 없는 정보는 보내지 않는다
    assert {i["question_id"] for items in p["relationship_profile"].values() for i in items} == {"d1", "d3"}  # 답한 것만
    assert p["cards"][1]["position_role"] and p["cards"][1]["meaning"] == card_data.card_info(THREE[1]["card_id"], "reversed")["meaning"]
    assert p["situation"]["worry"] == "요즘 연락이 줄었어요"


@pytest.mark.parametrize("cards,field", [
    (THREE[:2], "cards"),
    ([STAR, {**THREE[1], "card_id": STAR["card_id"]}, THREE[2]], "cards.card_id"),
    ([STAR, {**THREE[1], "position": 1}, THREE[2]], "cards.position"),
    ([STAR, {**THREE[1], "card_id": "card:nope"}, THREE[2]], "cards.card_id"),
    ([STAR, {**THREE[1], "orientation": "sideways"}, THREE[2]], "cards.orientation"),
    ([{**STAR, "meaning": "조작된 의미"}, THREE[1], THREE[2]], "cards[].meaning"),
])
def test_invalid_card_inputs_are_rejected(monkeypatch, cards, field):
    stub = use_stub(monkeypatch)
    r = post("love", cards=cards)
    assert r.status_code == 422 and field in r.json()["error"]["details"]["fields"] and stub.calls == []


def test_other_request_errors(monkeypatch):
    use_stub(monkeypatch)
    assert client.post("/api/reading/fortune", json={}).status_code == 404
    bad_spread = client.post("/api/reading/love", json={"schema_version": "1", "profile": prof(), "spread_id": "comfort_one", "cards": THREE,
                                                        "situation": {"relationship_status": "썸", "emotion": "불안"}})
    assert bad_spread.json()["error"]["details"]["fields"] == ["spread_id"]
    assert post("love", situation={"relationship_status": "썸"}).json()["error"]["code"] == "MISSING_FIELD"
    assert post("comfort", situation={"emotion": "불안", "comfort_style": "shout"}).json()["error"]["code"] == "INVALID_REQUEST"
    r = post("love", profile={"type_code": "DTN"})
    assert r.json()["error"]["category"] == "PROFILE_ACCESS" and r.json()["fallback_used"] is False

def _stub_reading(kind, mutate):
    def gen(request, timeout):
        out = compose_reading(kind, request.payload, "full")
        mutate(out)
        return out
    return gen


def test_ai_that_changes_cards_is_rejected(monkeypatch):
    def swap(out):
        out["cards"][0]["card_id"] = "card:major_00_the_fool"
    client_ = scripted(monkeypatch, [_stub_reading("love", swap)])
    body = post("love").json()
    assert body["fallback_used"] and body["error"]["details"]["reason"] == "CARD_MISMATCH"
    assert body["reading"]["cards"][0]["card_id"] == STAR["card_id"] and len(client_.calls) == 1


def test_ai_that_invents_a_course_falls_back_to_rules(monkeypatch):
    def invent(out):
        out["course_id"] = "course_luxury_cruise"
    scripted(monkeypatch, [_stub_reading("date", invent)])
    body = post("date").json()
    assert body["fallback_used"] and body["error"]["details"]["reason"] == "UNKNOWN_COURSE"
    assert body["date"]["course"]["id"] in {c.id for c in JsonCatalogRepository().list_courses()}


def test_ai_that_invents_an_activity_falls_back(monkeypatch):
    def invent(out):
        out["activity_picks"][0]["activity_id"] = "act_helicopter"
    scripted(monkeypatch, [_stub_reading("date", invent)])
    assert post("date").json()["error"]["details"]["reason"] == "UNKNOWN_ACTIVITY"


@pytest.mark.parametrize("kind", ["love", "comfort", "date"])
def test_ai_errors_give_labelled_fallback(monkeypatch, kind):
    scripted(monkeypatch, [AICallError("TIMEOUT"), AICallError("TIMEOUT")])
    body = post(kind).json()
    assert body["success"] and body["fallback_used"] and body["ai_source"] == "fallback" and "기본 결과" in body["source_label"]
    assert body["error"]["category"] == "AI_CALL" and body["reading"]["synthesis"]


def test_blocked_mode_never_calls_external_ai(monkeypatch):
    monkeypatch.setenv("AI_MODE", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("DISABLE_EXTERNAL_AI", "1")
    body = post("love").json()  # genai.Client가 만들어지면 conftest가 실패시킨다
    assert body["fallback_used"] and body["error"]["details"]["reason"] == "DISABLE_EXTERNAL_AI"


def test_crisis_message_gets_safety_help_without_ai(monkeypatch):
    stub = use_stub(monkeypatch)
    body = post("comfort", situation={"emotion": "지침", "worry": "요즘은 그냥 사라지고 싶어요"}).json()
    assert body["ai_source"] == "safety" and body["reading"] is None
    assert {r["contact"] for r in body["safety"]["resources"]} >= {"109", "1577-0199"}
    assert stub.calls == []


def test_no_matching_course_does_not_call_ai(monkeypatch):
    client_ = scripted(monkeypatch, [AICallError("TIMEOUT")])
    body = post("date", request={"budget_krw": 1000, "time_min": 30}).json()
    assert body["error"]["code"] == "NO_MATCH" and body["date"]["courses"] == [] and body["reading"] is None
    assert client_.calls == [] and body["cards"]


def test_comfort_style_request_overrides_saved_preference(monkeypatch):
    from service import reading_texts as T

    use_stub(monkeypatch)
    p = prof(rp={"d3": "solution"})
    saved = post("comfort", profile=p).json()["reading"]
    now = post("comfort", profile=p, situation={"emotion": "불안", "comfort_style": "space"}).json()["reading"]
    assert T.COMFORT["solution"]["action"] == saved["small_action"]
    assert T.COMFORT["space"]["action"] == now["small_action"]

def test_case_a_same_cards_different_conflict_style(monkeypatch):
    from service import reading_texts as T

    use_stub(monkeypatch)
    a = post("love", profile=prof("GTC", rp={"d1": "talk_now"})).json()["reading"]
    b = post("love", profile=prof("GTC", rp={"d1": "cool_down"})).json()["reading"]
    assert T.CONFLICT["talk_now"]["method"] in a["actions"] and T.CONFLICT["cool_down"]["method"] in b["actions"]
    assert T.CONFLICT["talk_now"]["example"] in a["conversation_examples"] and a["conversation_examples"] != b["conversation_examples"]


def test_case_b_same_emotion_different_cards(monkeypatch):
    use_stub(monkeypatch)
    moon = {"position": 1, "card_id": "card:major_18_the_moon", "orientation": "upright"}
    a = post("comfort", cards=[STAR]).json()["reading"]
    b = post("comfort", cards=[moon]).json()["reading"]
    assert card_data.card_info(STAR["card_id"], "upright")["meaning"] in a["message"]
    assert card_data.card_info(moon["card_id"], "upright")["meaning"] in b["message"]
    assert a["cards"][0]["interpretation"] != b["cards"][0]["interpretation"]


def test_case_c_same_budget_different_preferences_and_cards(monkeypatch):
    use_stub(monkeypatch)
    rest_cards = [{"position": 1, "card_id": "card:major_17_the_star", "orientation": "upright"},
                  {"position": 2, "card_id": "card:pentacles_04_four_of_pentacles", "orientation": "upright"},
                  {"position": 3, "card_id": "card:major_14_temperance", "orientation": "upright"}]
    adv_cards = [{"position": 1, "card_id": "card:major_00_the_fool", "orientation": "upright"},
                 {"position": 2, "card_id": "card:wands_08_eight_of_wands", "orientation": "upright"},
                 {"position": 3, "card_id": "card:major_07_the_chariot", "orientation": "upright"}]
    a = post("date", cards=rest_cards, profile=prof("GIC", prefs=["home"])).json()["date"]
    b = post("date", cards=adv_cards, profile=prof("GIC", prefs=["activity"])).json()["date"]
    assert a["course"]["id"] != b["course"]["id"]
    for d in (a, b):
        assert d["course"]["total_cost_per_person_krw"] <= 40000 and d["course"]["total_duration_min"] <= 300


def test_case_d_same_character_different_distribution_and_profile(monkeypatch):
    use_stub(monkeypatch)
    strong = post("love", profile=prof("DTN", margin=7)).json()["reading"]
    weak = post("love", profile=prof("DTN", margin=4, rp={"d5": "freedom"})).json()["reading"]
    assert "7번 선택" in strong["synthesis"] and "4번 선택" in weak["synthesis"]
    assert strong["perspective"] != weak["perspective"]


ALL_IDS = list(card_data.id_to_name())


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.lists(st.sampled_from(ALL_IDS), min_size=3, max_size=3, unique=True), st.lists(st.booleans(), min_size=3, max_size=3),
       st.integers(0, 60000), st.sampled_from([60, 90, 120, 180, 240, 360]), st.sampled_from([None, "lover", "crush", "friend"]))
def test_date_reading_always_respects_conditions(monkeypatch, ids, rev, budget, time_min, companion):
    use_stub(monkeypatch)
    cards = [{"position": i + 1, "card_id": cid, "orientation": "reversed" if r else "upright"} for i, (cid, r) in enumerate(zip(ids, rev))]
    req = {"budget_krw": budget, "time_min": time_min}
    if companion:
        req["companion"] = companion
    body = post("date", cards=cards, request=req).json()
    assert [c["card_id"] for c in body["cards"]] == ids
    if body["error"] and body["error"]["code"] == "NO_MATCH":
        assert body["date"]["courses"] == []
        return
    repo = JsonCatalogRepository()
    course = next(c for c in repo.list_courses() if c.id == body["date"]["course"]["id"])
    q = DateQuery(budget_krw=budget, time_min=time_min, type_code="GIC", tendency_scores={}, companion=companion)
    assert not violations(course, q)
    assert body["date"]["course"]["total_cost_per_person_krw"] == course.cost_per_person_krw
    assert {p["position"] for p in body["date"]["picks"]} <= {1, 2, 3}