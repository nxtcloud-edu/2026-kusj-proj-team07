"""관계 상담 형식과 근거의 회귀 검사. 실제 모델을 호출하지 않는다."""
import pytest

from service import conversation, reading
from service.ai.schemas import GeminiLoveSchema
from tests.service_helpers import scripted
from tests.test_guest_reading import guest


def using_mock_gemini(monkeypatch, replies):
    model = scripted(monkeypatch, replies)
    model.source = "gemini"
    return model


def compact_reply(request, timeout):
    return {
        "title": "관계 상담",
        "summary": "발표를 앞둔 상대에게 짧게 응원을 전할 수 있어요.",
        "cards": [
            {"position": c["position"], "card_id": c["card_id"],
             "symbol": "임의의 이름", "symbol_id": (c.get("motifs") or [{}])[0].get("symbol_id"),
             "interpretation": c["meaning"]}
            for c in request.payload["cards"]
        ],
    }


def run_love(worry, **fields):
    return reading.handle("love", guest(situation={"worry": worry, **fields}), guest=True)[1]


def test_message_draft_and_symbol_name_are_separate(monkeypatch):
    def render(request, timeout):
        return {**compact_reply(request, timeout),
                "draft": {"audience": "recipient", "text": "내일 발표 잘하고 와! 응원할게."}}
    model = using_mock_gemini(monkeypatch, [render])
    result = run_love("내일 발표하는 사람에게 보낼 응원 문장을 써 주세요.")
    assert result["ai_source"] == "gemini"
    response = result["reading"]
    assert response["draft"]["text"] == "내일 발표 잘하고 와! 응원할게."
    assert response["actions"] == [] and response["synthesis"] is None
    source_cards = model.calls[0].payload["cards"]
    for sent, received in zip(source_cards, response["cards"]):
        if sent.get("motifs"):
            assert received["symbol"] == sent["motifs"][0]["name"]
    assert "synthesis" not in GeminiLoveSchema.model_fields


@pytest.mark.parametrize("draft", [None, {"audience": "recipient", "text": "[상대 이름], 발표 잘해!"}])
def test_missing_or_unfilled_requested_message_is_not_labelled_as_ai_success(monkeypatch, draft):
    model = using_mock_gemini(monkeypatch, [lambda req, t: {**compact_reply(req, t), "draft": draft}])
    result = run_love("내일 발표하는 사람에게 응원 문장을 써 주세요.")
    assert result["ai_source"] == "fallback"
    assert result["fallback_used"] and len(model.calls) == 1


@pytest.mark.parametrize("quote,expected", [
    ("상대가 먼저 토요일에 보자고 했어요", True),
    ("상대가 지난주에 이미 시간을 정했어요", False),
])
def test_followup_change_requires_quote_from_current_user_message(monkeypatch, quote, expected):
    def answer(request, timeout):
        assert request.payload["context"]["situation"]["worry"] == "항상 제가 먼저 연락했어요."
        assert request.payload["message"] == "이번에는 상대가 먼저 토요일에 보자고 했어요. 시간은 아직 못 정했어요."
        assert "새 사실" in request.system_prompt
        return {
            "answer": "이번에 상대가 먼저 제안한 것은 전과 다른 행동이에요.",
            "change": {"quote": quote, "effect": "새 제안은 받아들일 수 있어요. 시간은 함께 정할 수 있는지 보세요."},
        }
    using_mock_gemini(monkeypatch, [compact_reply, answer])
    first = run_love("항상 제가 먼저 연락했어요.")
    status, result = conversation.handle({
        "schema_version": "1", "conversation_token": first["conversation_token"], "mode": "question",
        "message": "이번에는 상대가 먼저 토요일에 보자고 했어요. 시간은 아직 못 정했어요.",
    })
    assert status == 200 and result["ai_source"] == "gemini"
    assert bool(result["reply"]["change"]) is expected


def test_no_contact_still_overrides_draft(monkeypatch):
    model = using_mock_gemini(monkeypatch, [])
    result = run_love("상대가 연락하지 말아 달라고 했어요. 보낼 문장을 써 주세요.", contact_boundary="no_contact")
    assert result["ai_source"] == "rules"
    assert not result["reading"].get("draft") and not model.calls
