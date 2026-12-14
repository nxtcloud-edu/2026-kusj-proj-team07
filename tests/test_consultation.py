import pytest

from service import reading, conversation
from service.ai.prompts import LOVE_DIALOGUE, PROMPTS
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
    for prompt in [PROMPTS["reading_love"], PROMPTS["love_followup"]]:
        assert LOVE_DIALOGUE in prompt
        assert "첫 문장" in prompt and "최신 발화" in prompt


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
    assert "피한 행동을 명시적 거절" in PROMPTS["conversation"]
