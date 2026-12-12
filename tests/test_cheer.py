# Feature: personalized-tarot-dating-service, Property 9: AI 입력 구성과 최소화
# Feature: personalized-tarot-dating-service, Property 11: AI 실패 시 대체 응답
# Feature: personalized-tarot-dating-service, Property 12: 프로필 접근 오류는 대체 응답을 쓰지 않는다
import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from service.ai.errors import AICallError
from service.content import content, service_options
from tests.service_helpers import TOP_KEYS, client, profile, scripted, situation, use_stub

ALLOWED_PAYLOAD = {"character_id", "character_name", "type_code", "tendency_scores", "relationship_status", "emotion", "worry", "card"}


def post(body):
    return client.post("/api/service/cheer", json={"schema_version": "1", **body})


def test_cheer_stub_success(monkeypatch):
    stub = use_stub(monkeypatch)
    r = post({"profile": profile("GIC"), "situation": situation(emotion="외로움")})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == TOP_KEYS
    assert body["success"] and body["ai_source"] == "stub" and not body["fallback_used"]
    assert "실제 AI가 생성한 결과가 아니에요" in body["source_label"]
    assert body["base_character"]["name_ko"] == "은둔자"
    assert body["situational_card"] is None and body["card_drawn"] is False
    assert body["advice"] is None and body["date"] is None and body["error"] is None
    assert "은둔자" in body["cheer"]["message"]
    assert content()["emotions"]["외로움"]["cheer"] in body["cheer"]["message"]
    assert body["cheer"]["small_action"]
    assert len(stub.calls) == 1 and stub.calls[0].purpose == "cheer"


def test_default_mode_is_stub_without_monkeypatch():
    r = post({"profile": profile(), "situation": situation()})
    assert r.json()["ai_source"] == "stub"


def test_different_profiles_change_ai_input_and_result(monkeypatch):
    stub = use_stub(monkeypatch)
    a = post({"profile": profile("DTN"), "situation": situation()}).json()["cheer"]["message"]
    b = post({"profile": profile("GIC"), "situation": situation()}).json()["cheer"]["message"]
    first, second = stub.calls[0].payload, stub.calls[1].payload
    assert first["type_code"] == "DTN" and second["type_code"] == "GIC"
    assert first["tendency_scores"] != second["tendency_scores"]
    directions = content()["directions"]
    assert directions["D"]["cheer"] in a and directions["G"]["cheer"] in b  # 성향 방향별 문장이 실제로 다르다


def test_score_margin_changes_wording(monkeypatch):
    use_stub(monkeypatch)
    strong = post({"profile": profile("DTN", margin=5), "situation": situation()}).json()["cheer"]["message"]
    weak = post({"profile": profile("DTN", margin=3), "situation": situation()}).json()["cheer"]["message"]
    assert "뚜렷하게" in strong and "살짝" in weak


@pytest.mark.parametrize("emotion", service_options()["emotions"])
def test_each_emotion_is_reflected(monkeypatch, emotion):
    stub = use_stub(monkeypatch)
    body = post({"profile": profile(), "situation": situation(emotion=emotion)}).json()
    assert content()["emotions"][emotion]["cheer"] in body["cheer"]["message"]
    assert stub.calls[0].payload["emotion"] == emotion


def test_worry_is_sent_only_when_given_and_not_echoed(monkeypatch):
    stub = use_stub(monkeypatch)
    secret = "동아리 선배에게 고백할지 고민돼요"
    body = post({"profile": profile(), "situation": situation(worry=secret)}).json()
    assert stub.calls[0].payload["worry"] == secret
    assert secret not in body["cheer"]["message"]
    post({"profile": profile(), "situation": situation(worry="   ")})
    assert "worry" not in stub.calls[1].payload


def test_card_theme_is_reflected_and_separate(monkeypatch):
    use_stub(monkeypatch)
    body = post({"profile": profile("GTN"), "situation": situation(),
                 "card_reading": {"card_id": "card:major_17_the_star", "orientation": "upright"}}).json()
    assert body["card_drawn"] is True
    assert body["base_character"]["id"] == "character:lovers"
    assert body["situational_card"]["id"] == "card:major_17_the_star" and body["situational_card"]["name_ko"] == "별"
    assert "쉼과 회복" in body["cheer"]["message"]


@pytest.mark.parametrize("err", [AICallError("TIMEOUT"), AICallError("EMPTY"), AICallError("RATE_LIMITED", status=429),
                                 {"message": ""}, {"unexpected": 1}])
def test_ai_failure_returns_fallback(monkeypatch, err):
    scripted(monkeypatch, [err, err])
    r = post({"profile": profile("DIC"), "situation": situation(emotion="지침")})
    body = r.json()
    assert r.status_code == 200 and body["success"] and body["fallback_used"]
    assert body["ai_source"] == "fallback" and "기본 결과" in body["source_label"]
    assert body["error"]["code"] == "AI_CALL_ERROR" and body["error"]["category"] == "AI_CALL"
    assert "별" in body["cheer"]["message"] and "지친 마음" in body["cheer"]["message"]


def test_blocked_mode_gives_fallback(monkeypatch):
    monkeypatch.setenv("AI_MODE", "blocked")
    body = post({"profile": profile(), "situation": situation()}).json()
    assert body["fallback_used"] and body["error"]["details"]["reason"] == "BLOCKED"


def test_gemini_mode_is_blocked_when_disabled(monkeypatch):
    monkeypatch.setenv("AI_MODE", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("DISABLE_EXTERNAL_AI", "1")
    body = post({"profile": profile(), "situation": situation()}).json()  # genai.Client가 만들어지면 conftest가 실패시킨다
    assert body["fallback_used"] and body["error"]["details"]["reason"] == "DISABLE_EXTERNAL_AI"
    assert client.get("/api/service/status").json()["ai_mode"] == "blocked"


@pytest.mark.parametrize("body,code", [
    ({"situation": situation()}, "PROFILE_NOT_FOUND"),
    ({"profile": None, "situation": situation()}, "PROFILE_NOT_FOUND"),
    ({"profile": {"type_code": "DTN"}, "situation": situation()}, "PROFILE_INVALID"),
])
def test_profile_errors_are_not_masked(monkeypatch, body, code):
    stub = use_stub(monkeypatch)
    r = post(body)
    assert r.status_code == 422
    out = r.json()
    assert set(out) == TOP_KEYS
    assert out["error"]["code"] == code and out["error"]["category"] == "PROFILE_ACCESS"
    assert out["fallback_used"] is False and out["cheer"] is None
    assert stub.calls == []


@pytest.mark.parametrize("sit,code,field", [
    ({"relationship_status": "썸"}, "MISSING_FIELD", "emotion"),
    ({"relationship_status": "  ", "emotion": "불안"}, "MISSING_FIELD", "relationship_status"),
    ({"relationship_status": "썸", "emotion": "화남"}, "INVALID_REQUEST", "emotion"),
    ({"relationship_status": "썸", "emotion": "불안", "worry": "가" * 501}, "INVALID_REQUEST", "worry"),
    ({"relationship_status": "썸", "emotion": "불안", "name": "홍길동"}, "INVALID_REQUEST", "situation.name"),
])
def test_input_validation(monkeypatch, sit, code, field):
    stub = use_stub(monkeypatch)
    out = post({"profile": profile(), "situation": sit}).json()
    assert out["error"]["code"] == code and field in out["error"]["details"]["fields"]
    assert stub.calls == []


def test_worry_500_chars_is_ok(monkeypatch):
    use_stub(monkeypatch)
    assert post({"profile": profile(), "situation": situation(worry="가" * 500)}).status_code == 200


@pytest.mark.parametrize("card", [
    {"card_id": "card:major_17_the_star", "orientation": "upright", "meaning": "조작"},
    {"card_id": "card:nope", "orientation": "upright"},
    {"card_id": "card:major_17_the_star", "orientation": "정방향"},
])
def test_card_input_validation(monkeypatch, card):
    use_stub(monkeypatch)
    out = post({"profile": profile(), "situation": situation(), "card_reading": card}).json()
    assert out["error"]["code"] == "INVALID_REQUEST"


def test_schema_version_and_unknown_top_level():
    assert client.post("/api/service/cheer", json={"profile": profile(), "situation": situation()}).json()["error"]["code"] == "INVALID_REQUEST"
    assert post({"profile": profile(), "situation": situation(), "history": []}).json()["error"]["code"] == "INVALID_REQUEST"
    assert client.post("/api/service/cheer", json=[1]).status_code == 422


codes = st.sampled_from(["DTN", "DTC", "DIN", "DIC", "GTN", "GTC", "GIN", "GIC"])
emotions = st.sampled_from(service_options()["emotions"])
statuses = st.sampled_from(service_options()["relationship_statuses"])


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(codes, emotions, statuses, st.booleans())
def test_property_9_ai_input_allow_list(monkeypatch, code, emotion, status, with_worry):
    stub = use_stub(monkeypatch)
    sit = situation(status, emotion, "고민" if with_worry else None)
    post({"profile": profile(code, prefs=["cafe"]), "situation": sit})
    assert len(stub.calls) == 1
    payload = stub.calls[0].payload
    assert set(payload) <= ALLOWED_PAYLOAD
    assert payload["type_code"] == code and payload["emotion"] == emotion and payload["relationship_status"] == status
    assert "activity_preferences" not in payload and "test_version" not in payload
    assert ("worry" in payload) == with_worry


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(codes, emotions, st.sampled_from(["TIMEOUT", "EMPTY", "RATE_LIMITED", "INVALID_RESPONSE", "UPSTREAM"]))
def test_property_11_fallback(monkeypatch, code, emotion, kind):
    scripted(monkeypatch, [AICallError(kind), AICallError(kind)])
    body = post({"profile": profile(code), "situation": situation(emotion=emotion)}).json()
    assert body["fallback_used"] and body["error"]["category"] == "AI_CALL"
    assert body["base_character"]["name_ko"] in body["cheer"]["message"]
    assert content()["emotions"][emotion]["phrase"] in body["cheer"]["message"]