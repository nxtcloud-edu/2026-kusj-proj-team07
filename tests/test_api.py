import pytest
from fastapi.testclient import TestClient

import tarot_api
from service.main import app
from tests.helpers import answers_for_code

client = TestClient(app)


def test_home_serves_web_page():
    r = client.get("/")
    assert r.status_code == 200
    assert "<html" in r.text.lower()


def test_questions_endpoint_hides_directions():
    r = client.get("/api/tendency/questions")
    body = r.json()
    assert r.status_code == 200 and body["total"] == 21 and body["test_version"] == "tt-2.0.0"
    for q in body["questions"]:
        assert set(q["options"]) == {"a", "b"}
        assert all(isinstance(t, str) for t in q["options"].values())
        assert "direction" not in str(q)


def test_characters_endpoint_has_eight():
    body = client.get("/api/characters").json()
    assert len(body["characters"]) == 8
    assert {c["name_ko"] for c in body["characters"]} == {"태양", "여황제", "마법사", "별", "연인", "여사제", "바보", "은둔자"}


@pytest.mark.parametrize("code", ["DTN", "DTC", "DIN", "DIC", "GTN", "GTC", "GIN", "GIC"])
def test_analyze_all_eight(code):
    r = client.post("/api/tendency/analyze", json={"test_version": "tt-1.0.0", "answers": answers_for_code(code)})
    assert r.status_code == 200
    body = r.json()
    assert body["type_code"] == code
    assert body["profile"]["type_code"] == code and body["profile"]["activity_preferences"] == []
    assert body["character"]["type_code"] == code
    assert "검증된 진단이 아닙니다" in body["disclaimer"]
    # 분석 결과의 프로필 초안은 검증을 통과해야 한다.
    v = client.post("/api/profile/validate", json={"profile": body["profile"]})
    assert v.status_code == 200 and v.json()["valid"] is True


def test_analyze_same_input_same_output():
    payload = {"test_version": "tt-1.0.0", "answers": answers_for_code("GTN")}
    assert client.post("/api/tendency/analyze", json=payload).json() == client.post("/api/tendency/analyze", json=payload).json()


@pytest.mark.parametrize("mutate,reason", [
    (lambda a: a[:-1], "MISSING"),
    (lambda a: a + [a[0]], "DUPLICATE"),
    (lambda a: [{**a[0], "question_id": "q99"}] + a[1:], "INVALID_QUESTION"),
    (lambda a: [{**a[0], "option": "z"}] + a[1:], "INVALID_OPTION"),
])
def test_analyze_rejects_bad_answers(mutate, reason):
    r = client.post("/api/tendency/analyze", json={"test_version": "tt-1.0.0", "answers": mutate(answers_for_code("DTN"))})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "INVALID_ANSWERS" and err["category"] == "REQUEST" and err["details"]["reason"] == reason
    assert "type_code" not in r.json()


def test_analyze_bad_request_shape():
    r = client.post("/api/tendency/analyze", json={"answers": []})
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_REQUEST"
    r = client.post("/api/tendency/analyze", json={"test_version": "tt-0.0.1", "answers": answers_for_code("DTN")})
    assert r.status_code == 422 and r.json()["error"]["details"]["reason"] == "UNSUPPORTED_VERSION"


def test_profile_validate_errors_are_profile_access_category():
    r = client.post("/api/profile/validate", json={})
    assert r.status_code == 422 and r.json()["error"]["code"] == "PROFILE_NOT_FOUND"
    assert r.json()["error"]["category"] == "PROFILE_ACCESS"
    r = client.post("/api/profile/validate", json={"profile": {"type_code": "DTN"}})
    assert r.json()["error"]["code"] == "PROFILE_INVALID"


# ---- 기존 타로 API 하위 호환 (실제 Gemini 호출 없음) ----
FAKE_RESULT = {
    "title": "t", "keywords": ["a", "b", "c"], "card_meaning": "m",
    "interpretation": "i", "message": "msg", "advice": "adv",
}


def test_legacy_routes_preserved():
    assert client.get("/health").json() == {"status": "ok"}
    cards = client.get("/api/tarot/cards").json()
    assert cards["total"] == 78 and "The Fool" in cards["cards"]


def test_legacy_reading_schema_and_validation(monkeypatch):
    monkeypatch.setattr(tarot_api, "generate_tarot_reading", lambda **kw: dict(FAKE_RESULT))
    ok = client.post("/api/tarot/reading", json={
        "cards": [{"name": "the star", "direction": "정방향"}], "category": "연애운", "question": "q"})
    assert ok.status_code == 200 and ok.json() == FAKE_RESULT
    dup = client.post("/api/tarot/reading", json={
        "cards": [{"name": "The Star", "direction": "정방향"}, {"name": "the star", "direction": "역방향"}]})
    assert dup.status_code == 422
    bad_card = client.post("/api/tarot/reading", json={"cards": [{"name": "Nope", "direction": "정방향"}]})
    assert bad_card.status_code == 422
    bad_dir = client.post("/api/tarot/reading", json={"cards": [{"name": "The Star", "direction": "up"}]})
    assert bad_dir.status_code == 422
    too_many_chars = client.post("/api/tarot/reading", json={
        "cards": [{"name": "The Star", "direction": "정방향"}], "question": "x" * 1001})
    assert too_many_chars.status_code == 422


def test_offline_mode_blocks_ai_before_generator(monkeypatch):
    monkeypatch.setenv("DISABLE_EXTERNAL_AI", "1")
    def forbidden(**kwargs):
        pytest.fail("실제 생성 경로가 실행되면 안 됨")
    monkeypatch.setattr(tarot_api, "generate_tarot_reading", forbidden)
    r = client.post("/api/tarot/reading", json={"cards": [{"name": "The Star", "direction": "정방향"}]})
    assert r.status_code == 503 and "detail" in r.json()


def test_legacy_defaults_limits_and_upstream_errors(monkeypatch):
    from google.genai import errors
    def fake(**kwargs):
        assert kwargs["category"] == "종합운"
        assert kwargs["question"] == "x" * 1000
        assert kwargs["cards"][0]["name"] == "The Star"
        return dict(FAKE_RESULT)
    monkeypatch.setattr(tarot_api, "generate_tarot_reading", fake)
    payload = {"cards": [{"name": " the star ", "direction": "정방향"}], "question": "x" * 1000}
    assert client.post("/api/tarot/reading", json=payload).json() == FAKE_RESULT
    for code, expected in [(429, 503), (500, 503), (503, 503), (400, 502)]:
        def fail(**kwargs):
            raise errors.APIError(code, {"error": {"message": "stub"}})
        monkeypatch.setattr(tarot_api, "generate_tarot_reading", fail)
        r = client.post("/api/tarot/reading", json=payload)
        assert r.status_code == expected and "detail" in r.json()
