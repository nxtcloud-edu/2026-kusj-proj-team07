from copy import deepcopy

import pytest

from scripts.check_reading_quality import cases
from service import conversation, reading, cards
from service.ai.errors import AICallError
from tests.service_helpers import client, use_stub, scripted


def initial(monkeypatch, index=0):
    stub = use_stub(monkeypatch)
    _, kind, guest, request = deepcopy(cases()[index])
    status, body = reading.handle(kind, request, guest=guest)
    assert status == 200 and body["conversation_token"]
    return stub, body


def follow(token, **kwargs):
    return client.post("/api/reading/continue", json={"schema_version": "1", "conversation_token": token, "mode": "question", "message": "어떤 말을 하면 좋을까요?", **kwargs})


@pytest.mark.parametrize("index", [0, 1, 4, 5])
def test_history_keeps_verified_original_and_new_facts_separate(monkeypatch, index):
    stub, first = initial(monkeypatch, index)
    response = follow(first["conversation_token"])
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    second = response.json()
    assert second["remaining_turns"] == 7
    response = follow(second["conversation_token"], mode="update", message="말해 보니 다음 주에 이야기하자고 했어요.")
    assert response.status_code == 200
    payload = stub.calls[-1].payload
    assert stub.calls[-1].purpose == "conversation"
    assert payload["history"][0]["user"] == "어떤 말을 하면 좋을까요?"
    assert payload["history"][0]["source"] == "stub"
    assert payload["initial_reading"]["cards"][0]["card_id"] == first["cards"][0]["card_id"]
    assert payload["message"] == "말해 보니 다음 주에 이야기하자고 했어요."
    assert payload["context"]["user"] == ({} if index != 1 else stub.calls[0].payload["user"])


@pytest.mark.parametrize("bad", [None, "broken", "a.b", "a.한글", [], 3, "x" * 160001])
def test_invalid_tokens_never_call_ai(monkeypatch, bad):
    stub = use_stub(monkeypatch)
    assert follow(bad).status_code == 422
    assert not stub.calls


def test_tamper_expiry_and_extra_profile_rejected(monkeypatch):
    stub, first = initial(monkeypatch)
    token = first["conversation_token"]
    encoded, signature = token.split(".")
    assert follow("A" + encoded[1:] + "." + signature).status_code == 422
    assert follow(token, profile={"type_code": "DTN"}).status_code == 422
    state = conversation._open(token)
    monkeypatch.setattr(conversation.time, "time", lambda: state["created"] + conversation.TTL_SECONDS + 1)
    assert follow(token).status_code == 422
    assert len(stub.calls) == 1


def test_extra_cards_unique_limited_and_server_meanings(monkeypatch):
    stub, first = initial(monkeypatch)
    token = first["conversation_token"]
    taken = {c["card_id"] for c in first["cards"]}
    available = [c for c in cards.card_list() if c["card_id"] not in taken]
    limit = first["conversation_card_limit"]
    assert limit == 4
    for i in range(limit):
        card = {"position": 1, "card_id": available[i]["card_id"], "orientation": "reversed"}
        response = follow(token, mode="card", card=card)
        assert response.status_code == 200
        body = response.json()
        token = body["conversation_token"]
        assert body["remaining_cards"] == limit - i - 1
        assert body["card"]["meaning"] == cards.card_info(card["card_id"], "reversed")["meaning"]
        assert body["reply"]["card_insight"]
        assert follow(token, mode="card", card=card).status_code == 422
    assert len(stub.calls) == 1 + limit
    extra = {"position": 1, "card_id": available[limit]["card_id"], "orientation": "upright"}
    assert follow(token, mode="card", card=extra).status_code == 422
    assert follow(token, reference_card_id=available[limit]["card_id"]).status_code == 422
    response = follow(token, reference_card_id=available[0]["card_id"])
    assert response.status_code == 200
    assert stub.calls[-1].payload["reference_card"]["card_id"] == available[0]["card_id"]


def test_no_contact_persists_and_crisis_stops_without_ai(monkeypatch):
    stub, first = initial(monkeypatch)
    response = follow(first["conversation_token"], contact_boundary="no_contact").json()
    assert response["ai_source"] == "rules"
    next_reply = follow(response["conversation_token"], contact_boundary="open").json()
    assert next_reply["ai_source"] == "rules" and "연락" in next_reply["reply"]["answer"]
    safety = follow(next_reply["conversation_token"], message="죽고 싶어요").json()
    assert safety["ai_source"] == "safety" and safety["conversation_token"] is None
    assert len(stub.calls) == 1


def test_failure_keeps_context_and_turn_limit(monkeypatch):
    _, first = initial(monkeypatch)
    scripted(monkeypatch, [AICallError("RATE_LIMITED")])
    response = follow(first["conversation_token"]).json()
    assert response["fallback_used"] and response["conversation_token"]
    assert conversation._open(response["conversation_token"])["history"][0]["source"] == "fallback"
    stub = use_stub(monkeypatch)
    token = response["conversation_token"]
    for _ in range(7):
        response = follow(token).json()
        if response["remaining_turns"]:
            token = response["conversation_token"]
    assert response["remaining_turns"] == 0 and response["conversation_token"] is None
    assert len(stub.calls) == 7


@pytest.mark.parametrize("change", [{"message": " "}, {"message": "x" * 501}, {"mode": []}, {"contact_boundary": []}, {"mode": "card"}, {"card": {}}])
def test_bad_requests_do_not_consume_ai(monkeypatch, change):
    stub, first = initial(monkeypatch)
    assert follow(first["conversation_token"], **change).status_code == 422
    assert len(stub.calls) == 1


def test_guided_card_scoped_context_and_next_note(monkeypatch):
    stub, first = initial(monkeypatch)
    token = first["conversation_token"]
    for guide in ({"position": True}, {"position": 4}, {"position": 1, "symbol_id": "chain"},
                  {"position": 1, "bounds": []}, {"position": 1, "card_id": "spoof"}):
        assert follow(token, guide=guide).status_code == 422
    assert len(stub.calls) == 1
    focus = {"position": 1, "symbol_id": "jugs"}
    answer = follow(token, guide=focus, message="답장이 늦으면 불안해요.").json()
    assert answer["success"] and answer["remaining_turns"] == 7
    assert not answer["reply"]["card_insight"]
    assert answer["next_card_note"]["card_id"] == first["cards"][1]["card_id"]
    assert "불안" in answer["next_card_note"]["text"]
    assert stub.calls[-1].payload["guide"]["card_id"] == first["cards"][0]["card_id"]
    assert follow(token, guide=focus).status_code == 422
    last = follow(answer["conversation_token"], guide={"position": 3}).json()
    assert "next_card_note" not in last
    assert stub.calls[-1].payload["history"][0]["guide"]["symbol_id"] == "jugs"


def test_guided_boundary_overrides_card(monkeypatch):
    stub, first = initial(monkeypatch)
    reply = follow(first["conversation_token"], guide={"position": 1}, contact_boundary="no_contact").json()
    assert reply["ai_source"] == "rules" and "next_card_note" not in reply
    assert len(stub.calls) == 1


def test_retry_after_network_loss_replays_same_reply_without_second_ai_call(monkeypatch):
    stub, first = initial(monkeypatch)
    token = first["conversation_token"]
    request_id = "abcd" * 8
    first_reply = follow(token, request_id=request_id)
    retry = follow(token, request_id=request_id)
    assert first_reply.status_code == retry.status_code == 200
    assert first_reply.json() == retry.json()
    assert len(stub.calls) == 2
    assert follow(token, request_id=request_id, message="다른 질문입니다.").status_code == 422
    assert len(stub.calls) == 2


def test_expired_retry_receipt_does_not_repeat_ai_call(monkeypatch):
    stub, first = initial(monkeypatch)
    token = first["conversation_token"]
    request_id = "ef01" * 8
    clock = [42.0]
    monkeypatch.setattr(conversation, "_receipts", {})
    monkeypatch.setattr(conversation.time, "monotonic", lambda: clock[0])
    assert follow(token, request_id=request_id).status_code == 200
    clock[0] += conversation._RECEIPT_TTL + 1
    assert follow(token, request_id=request_id).status_code == 422
    assert len(stub.calls) == 2
