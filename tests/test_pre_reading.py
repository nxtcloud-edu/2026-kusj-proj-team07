"""카드 전 대화에서 실제 리딩·후속 대화로 넘어가는 경계. 외부 호출 없음."""
import pytest

from service import conversation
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
    question = "먼저 말을 걸면 대화는 어떻게 이어지나요?"
    reply = {"reply": "먼저 말을 거는 쪽이 궁금하시군요.", "focus": "어떤 관계를 원하나요?", "clarification": question}
    ai = scripted(monkeypatch, [reply, dict(reply, clarification=None, reply="세 장으로 함께 살펴볼까요?")])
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
    assert first["turn"]["assistant"]["reply"].endswith(question)
    assert not first["turn"]["assistant"]["ready"] and second["turn"]["assistant"]["ready"]
    assert payload["user"] == ai.calls[0].payload["user"]
    assert [(c["card_id"], c["orientation"]) for c in payload["cards"]] == [
        (c["card_id"], c["orientation"]) for c in body["cards"]]
    token = result["conversation_token"]
    state = conversation._open(token)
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


@pytest.mark.parametrize("update,news", [
    ("답장도 잘해 주고 먼저 만나자고 한 적도 있어요.", "그 뒤로는 세 번 피했어요. 다시 제안할까요?"),
    ("답장은 단답이고 만나자는 제안을 세 번이나 피했어요.", "이번엔 먼저 토요일 점심을 제안했어요. 뭐라고 답할까요?"),
])
def test_gemini_receives_observations_without_reader_assumptions(monkeypatch, update, news):
    from service.ai.gemini_core import model_payload

    question = "상대는 대화를 어떻게 이어가나요?"
    assumption = "거절당해서 불안하군요."
    ai = scripted(monkeypatch, [
        dict(reply=assumption, clarification=question, focus="연락 방식은 어떤가요?"),
        dict(reply=assumption, clarification=None, focus="어떤 선택을 할까요?"),
    ])
    first = send()
    second = send(pre_token=first["pre_token"], message=update)
    assert model_payload(ai.calls[1])["history"][0]["reader_question"] == question
    assert assumption not in str(model_payload(ai.calls[1]))
    stub = use_stub(monkeypatch)
    result = client.post(LOVE, json=guest(**FIRST, pre_token=second["pre_token"])).json()
    expected = [{"user": SIT["worry"], "reader_question": question},
                {"user": update, "reader_focus": "어떤 선택을 할까요?"}]
    assert model_payload(stub.calls[0])["pre_reading"] == expected
    assert assumption in str(stub.calls[0].payload["pre_reading"])
    follow = dict(schema_version="1", conversation_token=result["conversation_token"], message=news, mode="update")
    response = client.post("/api/reading/continue", json=follow).json()
    assert response["success"]
    data = model_payload(stub.calls[-1])
    assert data["message"] == news and data["context"]["pre_reading"] == expected
    assert assumption not in str(data)
    second_follow = {**follow, "message": "그 뒤 먼저 만나자고 했어요. 뭐가 달라졌나요?",
                     "conversation_token": response["conversation_token"]}
    assert client.post("/api/reading/continue", json=second_follow).json()["success"]
    later = model_payload(stub.calls[-1])
    assert later["history"] == [{"turn": 1, "user": news}]
    assert later["reader_history"][0]["turn"] == 1
    assert "user" not in later["reader_history"][0]
    assert later["message"] == second_follow["message"]
    assert later["context"]["pre_reading"] == expected
    assert "assistant" in stub.calls[-1].payload["history"][0]


def test_last_turn_does_not_ask_an_unanswerable_question(monkeypatch):
    scripted(monkeypatch, [dict(reply="함께 살펴볼게요.", clarification="더 들려주시겠어요?", focus="무엇을 원하나요?")] * 3)
    turn = send()
    for text in ("한 가지 더 있어요.", "이제 뽑을게요."):
        turn = send(pre_token=turn["pre_token"], message=text)
    assert turn["remaining"] == 0 and turn["turn"]["assistant"]["ready"]
    assert "더 들려" not in turn["turn"]["assistant"]["reply"]
