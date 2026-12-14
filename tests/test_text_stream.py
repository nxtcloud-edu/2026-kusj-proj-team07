import json
from types import SimpleNamespace

import pytest

from service import conversation
from service.ai import factory
from service.services import ai_flow
from tests.service_helpers import client
from tests.test_conversation import initial


def simulate(monkeypatch, chunks):
    from google import genai
    calls = []

    class Client:
        def __init__(self, **kwargs):
            self.models = self

        def generate_content_stream(self, **kwargs):
            calls.append(kwargs)
            for text in chunks:
                yield SimpleNamespace(text=text)

        def close(self):
            pass

    monkeypatch.setattr(genai, "Client", Client)
    monkeypatch.setenv("AI_MODE", "gemini")
    monkeypatch.setenv("DISABLE_EXTERNAL_AI", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test")
    monkeypatch.setattr(ai_flow, "ai_module_factory", factory.build_ai_module)
    return calls


def stream(path, **body):
    r = client.post("/api/reading/" + path, json=dict(schema_version="1", **body),
                    headers={"accept": "application/x-ndjson"})
    assert r.headers["cache-control"] == "no-store"
    return [json.loads(line) for line in r.text.splitlines()]


def test_prepare_stream_and_safety(monkeypatch):
    calls = simulate(monkeypatch, ['{"clarification":null,"reply":"함께 ', '볼까요?",', '"focus":"어떤 선택인가요?"}'])
    packets = stream("prepare", situation={"worry": "어떻게 할까요?"})
    assert [p["delta"] for p in packets[:-1]] == ["함께 ", "볼까요?"]
    assert packets[-1]["body"]["turn"]["source"] == "gemini"
    assert stream("prepare", situation={"worry": "죽고 싶어요"})[0]["body"]["safety"]
    assert len(calls) == 1


def test_only_validate_controls_at_end(monkeypatch):
    _, result = initial(monkeypatch)
    token = result["conversation_token"]
    card = result["cards"][0]["card_id"]
    focus = dict(position=1, card_id=card)
    simulate(monkeypatch, ['{"answer":"새로운 ', '관점입니다.", "focus":', json.dumps(focus), '}'])
    body = dict(conversation_token=token, mode="question", guide=focus, message="설명해 주세요.")
    packets = stream("continue", **body)
    assert [p["delta"] for p in packets[:-1]] == ["새로운 ", "관점입니다."]
    assert packets[-1]["body"]["focus"]["card_id"] == card
    assert stream("continue", **body)[0]["status"] == 422


@pytest.mark.parametrize("change", [{"card_id":"unknown"}, {"position":True}, {"symbol_id":"unknown"},
                                     {"bounds":[0,1]}, {"revealed":3}])
def test_unknown_focus_is_ignored(monkeypatch, change):
    _, result = initial(monkeypatch)
    state = conversation._open(result["conversation_token"])
    actual = dict(position=1, card_id=result["cards"][0]["card_id"])
    assert conversation.checked_focus({**actual, **change}, state, {"revealed": 1}, "설명") is None


def test_incomplete_json_rolls_back_to_labeled_fallback(monkeypatch):
    calls = simulate(monkeypatch, ['{"reply":"부분 응답'])
    events = stream("prepare", situation={"worry": "도와주세요."})
    assert events[-1]["body"]["turn"]["source"] == "fallback"
    assert len(calls) == 1


def test_focus_needs_matching_text_even_when_ids_are_valid():
    cards = [{"card_id": "card:major_03_the_empress", "name_ko": "여황제"},
             {"card_id": "card:major_18_the_moon", "name_ko": "달"}]
    state = {"context": {"cards": cards}}
    guide = {"position": 1, "revealed": 2}
    focus = dict(position=2, card_id=cards[1]["card_id"], symbol_id="face")
    assert conversation.checked_focus(focus, state, guide, "세 번 만남이 성사되지 않았군요.") is None
    assert conversation.checked_focus(focus, state, guide, "달 카드의 가재를 볼까요?") is None
    assert conversation.checked_focus(focus, state, guide, "달 카드의 달의 얼굴을 볼까요?") == focus


def test_checked_alias_is_scoped_to_one_symbol():
    card = {"card_id": "card:major_03_the_empress", "name_ko": "여황제"}
    state = {"context": {"cards": [card]}}
    guide = {"position": 1, "revealed": 1}
    ref = dict(position=1, card_id=card["card_id"], symbol_id="grain")
    assert conversation.checked_focus(ref, state, guide, "여황제 앞의 밀밭") == ref
    assert not conversation.checked_focus(dict(ref, symbol_id="shield"), state, guide, "여황제 앞의 밀밭")
