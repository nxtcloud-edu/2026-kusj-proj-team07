from copy import deepcopy

import pytest

from scripts.check_reading_quality import cases
from service import reading
from service.reading_content import comfort_style
from tests.service_helpers import use_stub


@pytest.mark.parametrize("topic", ["crush", "contact", "breakup", "couple", "new", "free"])
@pytest.mark.parametrize("personal", [False, True])
def test_explicit_no_contact_overrides_every_topic_and_profile(monkeypatch, topic, personal):
    stub = use_stub(monkeypatch)
    request = deepcopy(cases()[1 if personal else 0][3])
    request["topic_id"] = topic
    request["situation"]["contact_boundary"] = "no_contact"
    status, body = reading.handle("love", request, guest=not personal)
    assert status == 200 and body["success"] and body["ai_source"] == "rules"
    assert stub.calls == []  # AI에 경계를 재해석할 기회도 주지 않는다.
    assert body["reading"]["conversation_examples"][0].startswith("보내지 않을 메모:")
    assert "다른 계정이나 지인" in body["reading"]["actions"][0]


@pytest.mark.parametrize("bad", ["yes", True, [], 42])
def test_invalid_boundary_is_rejected_before_ai(monkeypatch, bad):
    stub = use_stub(monkeypatch)
    request = deepcopy(cases()[0][3])
    request["situation"]["contact_boundary"] = bad
    status, body = reading.handle("love", request, guest=True)
    assert status == 422 and not body["success"] and not stub.calls


def test_topic_and_profile_change_actual_default_action(monkeypatch):
    use_stub(monkeypatch)
    results = []
    for index in (0, 1):
        request = deepcopy(cases()[index][3])
        status, body = reading.handle("love", request, guest=index == 0)
        assert status == 200
        results.append(body["reading"])
    assert results[0]["actions"] != results[1]["actions"]
    assert "천천히 표현" not in results[0]["actions"][0]
    assert "초안" in results[1]["actions"][0]
    request["topic_id"] = "couple"
    _, couple = reading.handle("love", request)
    assert "구체적인 부탁" in couple["reading"]["conversation_examples"][0]
    assert couple["reading"]["actions"] != results[1]["actions"]


def test_listen_has_one_optional_action_and_no_inferred_preference(monkeypatch):
    use_stub(monkeypatch)
    _, kind, guest, request = cases()[4]
    status, body = reading.handle(kind, request, guest=guest)
    assert status == 200
    result = body["reading"]
    assert result["actions"] == [result["small_action"]]
    assert "원한다면" in result["small_action"]
    for letter in ("D", "G"):
        assert comfort_style({"user": {"axes": [{"letter": letter}]}}) == "empathy"
