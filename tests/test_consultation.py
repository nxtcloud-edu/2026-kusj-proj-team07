import pytest

from service import reading, conversation
from service.ai.prompts import CONSULTATION, PROMPTS
from service.routers import live
from scripts.consultation_cases import A, B1, B2, C, D, CHANGE, request
from tests.service_helpers import use_stub


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    return use_stub(monkeypatch)


def start(*args, **kwargs):
    status, body = reading.handle("love", request(*args, **kwargs), guest=True)
    assert status == 200 and body["ai_source"] == "stub"
    return body


def test_a_same_facts_different_perspective():
    x, y = (b["reading"] for b in [start(A), start(A, CHANGE)])
    assert x["summary"] == y["summary"]
    for key in ["actions", "synthesis", "reflection_questions"]:
        assert x[key] != y[key]


def test_b_different_facts_same_cards():
    x, y = [start(t)["reading"] for t in (B1, B2)]
    assert "발표" in x["conversation_examples"][0]
    assert "세 번" in y["summary"] and "제안하지" in y["summary"]
    assert y["conversation_examples"][0].startswith("나에게")
    assert x["actions"] != y["actions"]


def test_c_paraphrase():
    assert start(A)["reading"]["summary"] == start(C)["reading"]["summary"]


def test_d_followup_and_updated_facts(offline):
    token = start(A)["conversation_token"]
    replies = []
    for message in (*D, D[1]):
        status, body = conversation.handle(dict(schema_version="1", mode="question", message=message,
                                                 conversation_token=token, guide=dict(position=1, symbol_id="jugs")))
        assert status == 200
        token = body["conversation_token"]
        replies.append(body["reply"]["answer"])
    assert replies[0] != offline.calls[-1].payload["initial_reading"]["summary"]
    assert "의무" in replies[0] and "“" in replies[1]
    assert "병" not in replies[0]+replies[1] and "비유" in replies[2]
    assert all("제안하지" in t for t in replies[-2:])
    assert offline.calls[-1].payload["history"][-1]["user"] == D[-1]


def test_goal_and_common_prompt(offline):
    result = start(A, help_goal="comfort")
    assert result["listening"] and not result["reading"]["actions"] and not result["reading"]["reflection_questions"]
    assert reading.handle("love", request(A, help_goal="bogus"), guest=True)[0] == 422
    assert "발표" in start(B1, help_goal="message")["reading"]["summary"]
    assert offline.calls[-1].payload["situation"]["help_goal"] == "message"
    for prompt in [live.PROMPT, PROMPTS["reading_love"], PROMPTS["conversation"]]:
        assert CONSULTATION in prompt
    assert "함수 호출 없이" in live.PROMPT


def test_current_card_only():
    from types import SimpleNamespace
    state = conversation._open(start(A)["conversation_token"])
    call = SimpleNamespace(name="highlight_symbol", args={"position": 1, "symbol_id": "jugs"})
    assert live.check_focus(state, call, 1)
    assert not live.check_focus(state, call, 2)


def test_topic_suggestions_are_not_user_facts(offline):
    first = start(A)
    payload = offline.calls[0].payload
    assert set(payload["topic"]) == {"id", "name_ko", "guide"}
    assert payload["situation"]["worry"] == A
    assert "응답 속도" not in payload["cards"][1]["position_role"]
    state = conversation._open(first["conversation_token"])
    assert state["context"]["topic"] == payload["topic"]
    assert "action" not in state["context"]["topic"]
    assert "answer 첫 줄" in PROMPTS["conversation"]
    assert "피한 행동을 명시적 거절" in live.PROMPT


def test_live_context_keeps_user_update_separate_from_prior_interpretation():
    source = conversation._open(start(A)["conversation_token"])
    source["initial_source"] = "fallback"
    source["history"] = [{"user": D[3], "assistant": {"answer": "이전 해석"}}]
    ctx = live.context_for(source, {"position": 1, "symbol_id": "jugs"})
    assert ctx["situation"]["worry"] == A
    assert ctx["history"] == [{"user": D[3], "answer": "이전 해석"}]
    assert ctx["card"]["name_ko"] != "jugs"
    assert ctx["focus"] == "jugs"
    assert len(ctx["revealed"]) == 1
