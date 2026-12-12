# Feature: personalized-tarot-dating-service, Property 15: 데이트 추천 제약 만족과 정렬
# Feature: personalized-tarot-dating-service, Property 16: 사용자 조건이 카드보다 우선한다
# Feature: personalized-tarot-dating-service, Property 17: 조건 불일치 시 빈 결과
# Feature: personalized-tarot-dating-service, Property 18: 데이트 추천은 AI와 독립이다
import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from service import characters
from service.catalog import JsonCatalogRepository
from service.content import service_options
from service.date_recommender import DateQuery, recommend, sort_key, violations
from service.services.date import _names
from tests.service_helpers import TOP_KEYS, client, profile

REPO = JsonCatalogRepository()
OPTS = service_options()
COMPANIONS = [c["id"] for c in OPTS["companions"]]
MOODS = [m["id"] for m in OPTS["moods"]]
ACTS = sorted(characters.allowed_activity_ids())


def post(req, prof=None, card=None):
    body = {"schema_version": "1", "profile": prof or profile(), "request": req}
    if card:
        body["card_reading"] = card
    return client.post("/api/service/date", json=body)


def test_catalog_is_consistent():
    themes = {"rest", "conversation", "adventure", "romance", "reflection"}
    for a in REPO.list_activities():
        assert a.activity_type in ACTS and a.cost_per_person_krw >= 0 and a.duration_min > 0
        assert set(a.companion_types) <= set(COMPANIONS) and set(a.mood_tags) <= set(MOODS)
        assert set(a.trait_tags) <= set("DGTINC") and set(a.theme_tags) <= themes
    for c in REPO.list_courses():
        assert len(c.travel_min) == len(c.steps) - 1 and c.companion_types
        assert c.duration_min == sum(s.duration_min for s in c.steps) + sum(c.travel_min)
    assert {a.activity_type for a in REPO.list_activities()} == set(ACTS)  # 모든 활동 선호에 해당 활동이 있다


def test_success_response_shape():
    r = post({"budget_krw": 30000, "time_min": 240})
    body = r.json()
    assert r.status_code == 200 and set(body) == TOP_KEYS
    assert body["ai_source"] == "rules" and body["fallback_used"] is False and body["error"] is None
    d = body["date"]
    assert d["cost_basis"] == "per_person" and d["estimates"] is True
    assert 1 <= len(d["courses"]) <= 3 and 1 <= len(d["activities"]) <= 5
    for c in d["courses"]:
        assert c["total_cost_per_person_krw"] <= 30000 and c["total_duration_min"] <= 240
        assert c["total_duration_min"] == sum(s["duration_min"] for s in c["steps"]) + c["travel_min_total"]
    assert "1인당" in d["notice"] and "추정치" in d["notice"]


def test_no_match_returns_empty_and_guidance():
    body = post({"budget_krw": 1000, "time_min": 30}).json()
    assert body["success"] and body["date"]["courses"] == []
    assert body["error"]["code"] == "NO_MATCH" and body["error"]["category"] == "REQUEST"
    assert "자동으로 바꾸지 않았어요" in body["date"]["notice"]
    assert body["date"]["closest"]["total_cost_per_person_krw"] > 1000 or body["date"]["closest"]["total_duration_min"] > 30


def test_companion_is_mandatory():
    body = post({"budget_krw": 100000, "time_min": 600, "companion": "crush"}).json()
    ids = {c["id"] for c in body["date"]["courses"]}
    assert "course_home" not in ids and "course_daytrip" not in ids  # 썸 상대와는 집·당일치기 코스를 제외
    assert body["date"]["applied"]["mandatory_fields"] == ["companion"]


def test_mandatory_mood_and_activity():
    body = post({"budget_krw": 100000, "time_min": 600, "mood": "lively", "preferred_activity": "food",
                 "mandatory_fields": ["mood", "preferred_activity"]}).json()
    assert body["date"]["courses"]
    for c in body["date"]["courses"]:
        steps = {s["id"] for s in c["steps"]}
        acts = {a.id: a for a in REPO.list_activities()}
        assert any(acts[s].activity_type == "food" for s in steps)
        assert any("lively" in acts[s].mood_tags for s in steps)


def test_activity_preferences_change_ranking():
    base = post({"budget_krw": 60000, "time_min": 300}, profile("GIC")).json()["date"]["courses"][0]["id"]
    home = post({"budget_krw": 60000, "time_min": 300}, profile("GIC", prefs=["home"])).json()["date"]["courses"][0]["id"]
    assert home == "course_home" and base != home


def test_tendency_changes_ranking():
    a = [c["id"] for c in post({"budget_krw": 60000, "time_min": 300}, profile("DTN")).json()["date"]["courses"]]
    b = [c["id"] for c in post({"budget_krw": 60000, "time_min": 300}, profile("GIC")).json()["date"]["courses"]]
    assert a != b


def test_card_theme_is_lowest_priority():
    req = {"budget_krw": 60000, "time_min": 300, "preferred_activity": "walk"}
    star = post(req, card={"card_id": "card:major_17_the_star", "orientation": "upright"}).json()["date"]
    assert star["applied"]["card_theme"] == "rest"
    assert all(any(s["id"] in {"act_park_walk", "act_riverside_walk", "act_night_view", "act_picnic"} for s in c["steps"])
               for c in star["courses"])  # 요청 활동이 카드보다 앞선다


@pytest.mark.parametrize("req,code,field", [
    ({"time_min": 120}, "MISSING_FIELD", "budget_krw"),
    ({"budget_krw": 10000}, "MISSING_FIELD", "time_min"),
    ({"budget_krw": -1, "time_min": 120}, "INVALID_REQUEST", "budget_krw"),
    ({"budget_krw": "만원", "time_min": 120}, "INVALID_REQUEST", "budget_krw"),
    ({"budget_krw": 10000, "time_min": 5}, "INVALID_REQUEST", "time_min"),
    ({"budget_krw": 10000, "time_min": True}, "INVALID_REQUEST", "time_min"),
    ({"budget_krw": 10000, "time_min": 120, "companion": "boss"}, "INVALID_REQUEST", "companion"),
    ({"budget_krw": 10000, "time_min": 120, "mandatory_fields": ["mood"]}, "INVALID_REQUEST", "mandatory_fields"),
    ({"budget_krw": 10000, "time_min": 120, "place": "강남"}, "INVALID_REQUEST", "request.place"),
])
def test_validation(req, code, field):
    err = post(req).json()["error"]
    assert err["code"] == code and field in err["details"]["fields"]


def test_profile_error_and_rds_not_connected(monkeypatch):
    r = client.post("/api/service/date", json={"schema_version": "1", "request": {"budget_krw": 1, "time_min": 60}})
    assert r.json()["error"]["code"] == "PROFILE_NOT_FOUND"
    monkeypatch.setenv("CATALOG_BACKEND", "rds")
    r = post({"budget_krw": 10000, "time_min": 120})
    assert r.status_code == 503 and r.json()["error"]["code"] == "INTERNAL_ERROR"


codes = st.sampled_from(["DTN", "DTC", "DIN", "DIC", "GTN", "GTC", "GIN", "GIC"])
queries = st.fixed_dictionaries({
    "budget_krw": st.integers(0, 80000), "time_min": st.integers(10, 400),
    "companion": st.sampled_from([None] + COMPANIONS), "preferred_activity": st.sampled_from([None] + ACTS),
    "mood": st.sampled_from([None] + MOODS), "card_theme": st.sampled_from([None, "rest", "adventure", "romance"]),
    "prefs": st.lists(st.sampled_from(ACTS), unique=True, max_size=3), "mand_act": st.booleans(), "mand_mood": st.booleans(),
})


def build(qd, code):
    p = profile(code)
    mandatory = set()
    if qd["mand_act"] and qd["preferred_activity"]:
        mandatory.add("preferred_activity")
    if qd["mand_mood"] and qd["mood"]:
        mandatory.add("mood")
    return DateQuery(budget_krw=qd["budget_krw"], time_min=qd["time_min"], type_code=p["type_code"], tendency_scores=p["tendency_scores"],
                     activity_preferences=tuple(qd["prefs"]), companion=qd["companion"], preferred_activity=qd["preferred_activity"],
                     mood=qd["mood"], mandatory=frozenset(mandatory), card_theme=qd["card_theme"])


@settings(max_examples=300, deadline=None)
@given(queries, codes)
def test_property_15_17_constraints_and_order(qd, code):
    q = build(qd, code)
    out = recommend(REPO, q, _names())
    feasible = [c for c in REPO.list_courses() if not violations(c, q)]
    assert len(out["courses"]) == min(3, len(feasible))  # 가능한 코스가 있으면 반드시 추천, 없으면 빈 결과
    assert len(out["activities"]) <= 5
    by_id = {c.id: c for c in REPO.list_courses()}
    chosen = [by_id[c["id"]] for c in out["courses"]]
    for c in chosen:
        assert c.cost_per_person_krw <= q.budget_krw and c.duration_min <= q.time_min
        assert not violations(c, q)
    assert [sort_key(c, q) for c in chosen] == sorted(sort_key(c, q) for c in chosen)
    if feasible:
        assert chosen[0].id == min(feasible, key=lambda c: sort_key(c, q)).id
    acts = {a.id: a for a in REPO.list_activities()}
    for a in out["activities"]:
        assert not violations(acts[a["id"]], q)


@settings(max_examples=200, deadline=None)
@given(queries, codes, st.sampled_from(["rest", "conversation", "adventure", "romance", "reflection"]))
def test_property_16_card_only_breaks_ties(qd, code, other_theme):
    q1 = build({**qd, "card_theme": None}, code)
    q2 = build({**qd, "card_theme": other_theme}, code)
    r1 = recommend(REPO, q1, _names())["candidate_course_ids"]
    r2 = recommend(REPO, q2, _names())["candidate_course_ids"]
    assert set(r1) == set(r2)  # 필수 조건을 만족하는 후보는 카드와 무관
    by_id = {c.id: c for c in REPO.list_courses()}
    upper = lambda ids, q: [sort_key(by_id[i], q)[:4] for i in ids]
    assert upper(r1, q1) == sorted(upper(r1, q1)) and upper(r2, q2) == sorted(upper(r2, q2))


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.integers(0, 80000), st.integers(10, 400), st.sampled_from(["stub", "blocked", "gemini"]))
def test_property_18_independent_of_ai_mode(monkeypatch, budget, time_min, mode):
    req = {"budget_krw": budget, "time_min": time_min}
    monkeypatch.delenv("AI_MODE", raising=False)
    base = post(req).json()
    monkeypatch.setenv("AI_MODE", mode)
    other = post(req).json()
    assert base["date"] == other["date"] and other["ai_source"] == "rules"