import copy

import pytest

from service.ai.errors import AICallError
from service.ai.schemas import ReadingAIResult
from service import reading
from tests.service_helpers import client, use_stub
from tests.test_reading import STAR, THREE, SPREAD


def guest(kind="love", **extra):
    body = dict(schema_version="1", spread_id=SPREAD[kind],
                cards=copy.deepcopy([STAR] if kind == "comfort" else THREE),
                situation={"relationship_status": "연애 중", "emotion": "불안"})
    if kind == "date":
        body["request"] = {"budget_krw": 40000, "time_min": 300}
    body.update(extra)
    return body


@pytest.mark.parametrize("kind", ["love", "comfort", "date"])
def test_explicit_guest_has_no_invented_profile(monkeypatch, kind):
    stub = use_stub(monkeypatch)
    response = client.post(f"/api/reading/guest/{kind}", json=guest(kind))
    assert response.status_code == 200
    b = response.json()
    assert b["success"] and b["base_character"] is None
    assert stub.calls[0].payload["user"] == {}
    assert stub.calls[0].payload["relationship_profile"] == {}
    assert "캐릭터인 당신" not in str(b["reading"])
    assert "문항 중" not in str(b["reading"])
    if kind == "date":
        d = b["date"]
        assert d["course"]["total_cost_per_person_krw"] <= 40000
        assert d["course"]["total_duration_min"] <= 300
        assert len(d["picks"]) == 3
        assert {p["activity"]["id"] for p in d["picks"]} <= {s["id"] for s in d["course"]["steps"]}


def test_guest_does_not_silently_accept_broken_profile(monkeypatch):
    stub = use_stub(monkeypatch)
    for profile in (None, {}, {"type_code": "BAD"}):
        assert client.post("/api/reading/guest/love", json=guest(profile=profile)).status_code == 422
    assert client.post("/api/reading/love", json=guest()).json()["error"]["code"] == "PROFILE_NOT_FOUND"
    assert client.post("/api/reading/love", json=guest(profile={})).json()["error"]["code"] == "PROFILE_INVALID"
    assert not stub.calls


def test_six_topics_use_authoritative_positions_and_context(monkeypatch):
    stub = use_stub(monkeypatch)
    topics = client.get("/api/reading/topics").json()["topics"]
    assert {t["id"] for t in topics} == {"crush", "new", "contact", "breakup", "couple", "free"}
    summaries = set()
    for t in topics:
        b = client.post("/api/reading/guest/love", json=guest(topic_id=t["id"])).json()
        assert b["success"]
        assert b["spread"]["positions"] == t["positions"]
        assert [c["position_role"] for c in stub.calls[-1].payload["cards"]] == [p["role"] for p in t["positions"]]
        assert stub.calls[-1].payload["topic"] == {key: t[key] for key in ("id", "name_ko", "guide")}
        summaries.add(b["reading"]["summary"])
    assert len(summaries) == 6
    for value in (None, [], {}, "unknown"):
        assert client.post("/api/reading/guest/love", json=guest(topic_id=value)).status_code == 422


@pytest.mark.parametrize("field,value", [("position", []), ("position", {}), ("position", True), ("position", 1.0), ("orientation", []), ("orientation", {})])
def test_malformed_cards_return_422_not_server_error(monkeypatch, field, value):
    stub = use_stub(monkeypatch)
    b = guest()
    b["cards"][0][field] = value
    assert client.post("/api/reading/guest/love", json=b).status_code == 422
    assert not stub.calls


@pytest.mark.parametrize("value", [[], False, 0, ""])
def test_non_object_situation_is_rejected(monkeypatch, value):
    stub = use_stub(monkeypatch)
    assert client.post("/api/reading/guest/date", json=guest("date", situation=value)).status_code == 422
    assert not stub.calls


def test_ai_cannot_add_activity_outside_chosen_timeline(monkeypatch):
    stub = use_stub(monkeypatch)
    client.post("/api/reading/guest/date", json=guest("date"))
    p = stub.calls[0].payload
    from service.reading_content import compose_reading
    result = compose_reading("date", p)
    chosen = next(c for c in p["date_candidates"]["courses"] if c["id"] == result["course_id"])
    outside = next(a for a in p["date_candidates"]["activities"] if a["id"] not in {s["id"] for s in chosen["steps"]})
    result["activity_picks"][0]["activity_id"] = outside["id"]
    with pytest.raises(AICallError):
        reading.validate_ai("date", ReadingAIResult.model_validate(result), p["cards"], p["date_candidates"])


def test_daily_uses_one_card_engine_without_ai_for_all_78_cards(monkeypatch):
    from service import cards
    stub = use_stub(monkeypatch)
    for cid in cards.id_to_name():
        for orientation in ("upright", "reversed"):
            request = dict(schema_version="1", spread_id="comfort_one", cards=[dict(position=1, card_id=cid, orientation=orientation)])
            response = client.post("/api/reading/guest/daily", json=request)
            assert response.status_code == 200
            b = response.json()
            assert b["daily"] and b["ai_source"] == "rules" and b["base_character"] is None
            assert b["cards"][0]["card_id"] == cid and b["cards"][0]["orientation"] == orientation
            assert b["reading"]["small_action"] and b["reading"]["connection"] is None
            assert len(b["reading"]["reflection_questions"]) == 1
            if entry := cards.knowledge().get(cid):
                assert b["reading"]["summary"] == entry[orientation]
                assert entry["topics"]["돌아보기"] in b["reading"]["small_action"]
    assert not stub.calls
    request["situation"] = {"worry": "수집하지 않는 고민"}
    assert client.post("/api/reading/guest/daily", json=request).status_code == 422


@pytest.mark.parametrize("kind", ["love", "comfort", "date"])
def test_real_sdk_shapes_with_fake_transport_only(monkeypatch, kind):
    import json
    from google import genai
    from service.ai.gemini_core import GeminiClient
    from service.ai.schemas import GEMINI_SCHEMAS
    from service.ai.module import AIModule
    from service.reading_content import compose_reading
    stub = use_stub(monkeypatch)
    client.post(f"/api/reading/guest/{kind}", json=guest(kind, **({"topic_id": "breakup"} if kind == "love" else {})))
    request = stub.calls[0]
    observed = {}

    class FakeClient:
        def __init__(self, api_key, http_options):
            observed["options"] = http_options
            self.models = self

        def generate_content(self, *, model, contents, config):
            observed["model"] = model
            assert config.response_schema is GEMINI_SCHEMAS[request.purpose]
            assert config.system_instruction == request.system_prompt
            assert json.loads(contents) == request.payload
            return type("Response", (), {"text": json.dumps(compose_reading(kind, request.payload), ensure_ascii=False)})()

        def close(self):
            observed["closed"] = True

    monkeypatch.setattr(genai, "Client", FakeClient)
    monkeypatch.setenv("AI_MODE","gemini")
    monkeypatch.setenv("GEMINI_API_KEY","dummy-test-only")
    result = AIModule(GeminiClient("dummy-test-only")).call(request)
    assert result.cards[0].card_id == STAR["card_id"]
    assert observed["options"].retry_options.attempts == 1 and observed["options"].timeout == 12000
    assert observed["closed"] and observed["model"]


def test_resume_reading_passes_old_note_and_new_fact_separately(monkeypatch):
    from service.conversation import _open

    stub = use_stub(monkeypatch)
    note = {"summary": "항상 제가 먼저 연락했어요.", "question": "함께 약속을 정할 수 있을까요?"}
    update = "이번에는 상대가 먼저 만나자고 했어요."
    request = guest(situation={"worry": update}, return_note=note)
    response = client.post("/api/reading/guest/love", json=request)
    assert response.status_code == 200
    payload = stub.calls[0].payload
    assert payload["return_note"] == note
    assert payload["situation"]["worry"] == update
    state = _open(response.json()["conversation_token"])
    assert state["context"]["return_note"] == note
    assert [c["card_id"] for c in response.json()["cards"]] == [c["card_id"] for c in THREE]

    response = client.post("/api/reading/guest/love", json={**request, "return_note": {**note, "summary": "x" * 241}})
    assert response.status_code == 422

    request["situation"]["contact_boundary"] = "no_contact"
    response = client.post("/api/reading/guest/love", json=request)
    assert response.status_code == 200
    assert response.json()["ai_source"] == "rules"
    assert len(stub.calls) == 1
