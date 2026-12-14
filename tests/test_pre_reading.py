"""카드 전 대화에서 실제 리딩·후속 대화로 넘어가는 경계. 외부 호출 없음."""
import pytest

from service import conversation
from service.routers import live
from tests.service_helpers import client, profile, scripted, use_stub
from tests.test_guest_reading import guest

PRE = "/api/reading/prepare"
LOVE = "/api/reading/guest/love"
SIT = {"worry": "먼저 연락하는 건 항상 저예요."}
FIRST = {"schema_version": "1", "situation": SIT, "topic_id": "free"}


def send(**extra):
    r = client.post(PRE, json={**FIRST, **extra})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    return r.json()


@pytest.mark.parametrize("personal", [False, True])
def test_pre_to_reading_and_continue(monkeypatch, personal):
    opts = {"profile": profile()} if personal else {}
    reply = {"reply": "먼저 말을 걸면 대화는 어떻게 이어지나요?", "focus": "어떤 관계를 원하나요?", "ready": False}
    ai = scripted(monkeypatch, [reply, dict(reply, ready=True, reply="세 장으로 함께 살펴볼까요?")])
    first = send(**opts)
    assert ai.calls[0].purpose == "prepare" and "cards" not in ai.calls[0].payload
    assert bool(ai.calls[0].payload["user"]) == personal
    update = "답장은 잘하지만 먼저 약속을 잡지 않아요."
    second = send(**opts, pre_token=first["pre_token"], message=update)
    assert ai.calls[1].payload["history"] == [first["turn"]]
    stub = use_stub(monkeypatch)
    body = guest(**FIRST, **opts, pre_token=second["pre_token"])
    url = "/api/reading/love" if personal else LOVE
    result = client.post(url, json=body).json()
    assert result["success"]
    payload = stub.calls[0].payload
    assert payload["situation"] == SIT
    assert payload["pre_reading"] == [first["turn"], second["turn"]]
    assert payload["pre_reading"][1]["user"] == update
    assert payload["pre_reading"][0]["assistant"] == reply
    assert payload["user"] == ai.calls[0].payload["user"]
    assert [(c["card_id"], c["orientation"]) for c in payload["cards"]] == [
        (c["card_id"], c["orientation"]) for c in body["cards"]]
    token = result["conversation_token"]
    state = conversation._open(token)
    state["initial_source"] = "gemini"  # Live 문맥 변환만 확인
    assert live.context_for(state, {"position": 1, "symbol_id": None})["pre_reading"] == payload["pre_reading"]
    follow = dict(schema_version="1", conversation_token=token, message="어떤 말을 할까요?", mode="question")
    assert client.post("/api/reading/continue", json=follow).json()["success"]
    assert stub.calls[-1].payload["context"]["pre_reading"] == payload["pre_reading"]
    assert client.post(url, json=body).status_code == 422


def test_phase_binding_and_replay(monkeypatch):
    ai = use_stub(monkeypatch)
    token = send()["pre_token"]
    more = dict(**FIRST, pre_token=token, message="조금 더 이야기할게요")
    for change in ({"profile": profile()}, {"topic_id": "contact"}, {"situation": {"worry": "다른 질문"}},
                   {"pre_token": token+"x"}, {"message": " "}, {"history": []}):
        assert client.post(PRE, json={**more, **change}).status_code == 422
    with pytest.raises(conversation.ServiceError):
        conversation._open(token)
    body = guest(**FIRST, pre_token=token)
    assert client.post(LOVE, json={**body, "cards": []}).status_code == 422
    assert len(ai.calls) == 1
    second = send(**more)
    assert client.post(PRE, json=more).status_code == 422
    third = send(**{**more, "pre_token": second["pre_token"]})
    assert third["remaining"] == 0
    body["pre_token"] = third["pre_token"]
    assert client.post(PRE, json={**more, "pre_token": third["pre_token"]}).status_code == 422
    assert client.post(LOVE, json=body).json()["success"]


def test_expiration(monkeypatch):
    use_stub(monkeypatch)
    token = send()["pre_token"]
    monkeypatch.setattr(conversation, "TTL_SECONDS", -1)
    assert client.post(LOVE, json=guest(**FIRST, pre_token=token)).status_code == 422


def test_safety_updates_and_fallback(monkeypatch):
    ai = use_stub(monkeypatch)
    assert send(pre_token=send()["pre_token"], message="죽고 싶어요")["safety"]
    assert len(ai.calls) == 1
    stop = send(pre_token=send()["pre_token"], message="상대가 연락하지 말라고 했어요.")
    assert stop["turn"]["source"] == "rules"
    more = send(pre_token=stop["pre_token"], message="그래도 연락할까요?")
    result = client.post(LOVE, json=guest(**FIRST, pre_token=more["pre_token"])).json()
    assert result["ai_source"] == "rules" and len(ai.calls) == 2
    scripted(monkeypatch, [{"reply": " "}])
    failed = send()
    assert failed["turn"]["source"] == "fallback"
    use_stub(monkeypatch)
    next_turn = send(pre_token=failed["pre_token"], message="그냥 위로받고 싶어요.")
    assert client.post(LOVE, json=guest(**FIRST, pre_token=next_turn["pre_token"])).json()["listening"]
