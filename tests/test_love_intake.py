"""Phase 3-A 단일 고민 입력과 기존 구조화 요청의 호환성."""
import pytest

from service import conversation
from tests.service_helpers import client, profile, use_stub
from tests.test_guest_reading import guest


@pytest.mark.parametrize("personal", [False, True])
@pytest.mark.parametrize("story", [
    "썸 타는 사람이 저한테 마음이 있는지 모르겠어요.",
    "좋아하는 사람에게 내일 발표 잘하라고 응원 메시지를 보내고 싶어요.",
    "좋아하는 사람이 있는데 항상 저만 먼저 연락하는 것 같아요.\n답장은 잘해 주지만 상대가 먼저 연락하지는 않아요. 계속 다가가도 되는지 모르겠어요.",
    "가" * 499 + "💛",
])
def test_free_story_reaches_initial_reading(monkeypatch, personal, story):
    stub = use_stub(monkeypatch)
    body = guest(topic_id="free", situation={"worry": story})
    if personal:
        body["profile"] = profile()
    path = "/api/reading/love" if personal else "/api/reading/guest/love"
    r = client.post(path, json=body)
    assert r.status_code == 200 and len(stub.calls) == 1
    payload = stub.calls[0].payload
    assert payload["situation"] == {"worry": story}
    assert bool(payload["user"]) == personal
    assert conversation._open(r.json()["conversation_token"])["context"]["situation"] == payload["situation"]


def test_explicit_comfort_and_boundaries(monkeypatch):
    stub = use_stub(monkeypatch)
    def read(**sit):
        return client.post("/api/reading/guest/love", json=guest(topic_id="free", situation=sit)).json()

    comfort = "헤어진 지 얼마 안 됐는데 너무 힘들어요. 그냥 위로받고 싶어요."
    result = read(worry=comfort)
    assert stub.calls[0].payload["situation"] == {"worry": comfort, "help_goal": "comfort"}
    assert result["listening"] and not result["reading"]["actions"]
    assert read(worry=comfort, help_goal="message")["success"]
    assert stub.calls[1].payload["situation"]["help_goal"] == "message"
    for boundary in ({}, {"contact_boundary": "open"}):
        r = read(worry="상대가 연락하지 말라고 했는데 다시 연락하고 싶어요.", **boundary)
        assert r["ai_source"] == "rules"
        assert conversation._open(r["conversation_token"])["context"]["situation"]["contact_boundary"] == "no_contact"
    assert read(worry="마음이 복잡해요.", contact_boundary="no_contact")["ai_source"] == "rules"
    assert read(worry="요즘은 그냥 사라지고 싶어요")["ai_source"] == "safety"
    assert len(stub.calls) == 2


@pytest.mark.parametrize("sit", [{}, {"worry": "  "}, {"worry": "가"*501}, {"worry": "고민", "emotion": "없는 감정"},
                                  {"worry": "고민", "help_goal": "other"}, {"worry": "고민", "contact_boundary": 1}])
def test_invalid_story_does_not_call_ai(monkeypatch, sit):
    stub = use_stub(monkeypatch)
    assert client.post("/api/reading/guest/love", json=guest(situation=sit)).status_code == 422
    assert not stub.calls
