"""팀 코드 연결 계약. 외부 AI 없이 실제 FastAPI 경로로 검사한다."""
import json
import runpy
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

import tarot_api
from scripts.check_reading_quality import cases
from service.catalog import JsonCatalogRepository
from tests.service_helpers import client, profile, use_stub


@pytest.mark.parametrize("url", ["/course", "/course/", "/course/index.html"])
def test_course_links_enter_integrated_app(url):
    result = client.get(url)
    assert result.status_code == 200 and result.url.query == b"reading=date"
    assert "/js/app.js" in result.text
    assert "tarotReadingContext" not in client.get("/demo").text


@pytest.mark.parametrize("api", [client, TestClient(tarot_api.app)])
def test_legacy_mode_with_key_stays_offline(monkeypatch, api):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    req = {"cards": [{"name": "The Star", "direction": "역방향"}]}
    monkeypatch.setenv("AI_MODE", "stub")
    r = api.post("/api/tarot/reading", json=req)
    assert r.status_code == 200 and "체험" in r.json()["title"]
    assert set(r.json()) == {"title", "card_meaning", "interpretation", "message", "advice", "keywords"}
    for mode in ("blocked", "invalid", "gemini"):
        monkeypatch.setenv("AI_MODE", mode)
        if mode == "gemini":
            monkeypatch.setenv("DISABLE_EXTERNAL_AI", "1")
        assert api.post("/api/tarot/reading", json=req).status_code == 503


def request_for(kind, **values):
    body = cases()[5][3]
    body["request"] = {"budget_krw": 40000, "time_min": 300, **values}
    if kind == "rules":
        return client.post("/api/service/date", json={"schema_version": "1", "profile": profile(), "request": body["request"]})
    if kind == "personal":
        body["profile"] = profile()
    return client.post("/api/reading/" + ("guest/" if kind == "guest" else "") + "date", json=body)


@pytest.mark.parametrize("kind", ["guest", "personal", "rules"])
def test_search_links_keep_budget_and_required_activity(monkeypatch, kind):
    stub = use_stub(monkeypatch)
    region = "서울 성수동 & 2가"
    r = request_for(kind, region=region, food="한식", preferred_activity="walk", mandatory_fields=["preferred_activity"])
    assert r.status_code == 200
    d = r.json()["date"]
    assert d["places_verified"] is False
    for key, word in [("google_maps", "산책로"), ("place_search", "한식")]:
        url = urlsplit(d["links"][key])
        assert url.scheme == "https" and url.netloc == "www.google.com"
        assert parse_qs(url.query)["query"][0].startswith(region + " " + word)
    assert len(stub.calls) == (0 if kind == "rules" else 1)
    if stub.calls:
        assert region not in json.dumps(stub.calls[0].payload, ensure_ascii=False)
    catalog = {a.id: a.activity_type for a in JsonCatalogRepository().list_activities()}
    for c in d.get("courses") or [d["course"], *d["alternatives"]]:
        assert c["total_cost_per_person_krw"] <= 40000 and c["total_duration_min"] <= 300
        assert "walk" in {catalog[s["id"]] for s in c["steps"]}


def test_meal_preference_and_no_match(monkeypatch):
    stub = use_stub(monkeypatch)
    d = request_for("guest", food="일식").json()["date"]
    assert not d["links"]
    foods = {a.id for a in JsonCatalogRepository().list_activities() if a.activity_type == "food"}
    assert any(step["id"] in foods for step in d["course"]["steps"])
    r = request_for("guest", region="부산", food="양식", budget_krw=0, time_min=10).json()
    assert r["error"]["code"] == "NO_MATCH" and r["date"]["course"] is None
    assert len(stub.calls) == 1


@pytest.mark.parametrize("bad", [{"region": []}, {"region": "a"*51}, {"food": "피자"}, {"food": {}},
                                  {"mandatory_fields": False}, {"budget_krw": "3~5만원"}, {"personality": "내향형"}])
def test_invalid_preferences_before_ai(monkeypatch, bad):
    stub = use_stub(monkeypatch)
    response = request_for("guest", **bad)
    assert response.status_code == 422 and not stub.calls


def test_team_lambda_envelope_and_error_mapping_without_external_calls(monkeypatch):
    # 원본 함수를 로컬에서만 검증한다. 네트워크 어댑터는 실행 전 교체한다.
    path = Path(__file__).resolve().parents[1] / "course-recommendation/backend/lambda_function.py"
    handler = runpy.run_path(str(path))["lambda_handler"]
    monkeypatch.setitem(handler.__globals__, "generate_course", lambda p: "가상 코스")
    prefs = {"region": "서울 성수동", "personality": "내향형", "mood": "조용하고 아늑한",
             "food": "한식", "budget": "3만원 이하", "activities": ["산책"]}
    event = {"httpMethod": "POST", "body": json.dumps(prefs)}
    result = handler(event, None)
    body = json.loads(result["body"])
    assert result["statusCode"] == 200 and body["success"] and body["recommendation"] == "가상 코스"
    integrated = request_for("rules", region=prefs["region"], food=prefs["food"], preferred_activity="walk").json()
    assert set(integrated["date"]["links"]) <= set(body["links"])
    invalid = handler({"body": {**prefs, "activities": []}}, None)
    assert invalid["statusCode"] == 400 and json.loads(invalid["body"])["error"]

    def offline_failure(_):
        raise HTTPError("https://example.invalid", 503, "offline", {}, None)

    monkeypatch.setitem(handler.__globals__, "generate_course", offline_failure)
    failed = handler(event, None)
    assert failed["statusCode"] == 502 and json.loads(failed["body"])["error"]
