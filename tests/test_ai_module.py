# Feature: personalized-tarot-dating-service, Property 13: AI 응답 구조 검증
# Feature: personalized-tarot-dating-service, Property 14: 재시도 시간 한도
import pytest
from hypothesis import given, settings, strategies as st

from service.ai import factory
from service.ai.errors import AICallError
from service.ai.module import AIConfig, AIModule, AIRequest
from service.ai.stub import ScriptedAIClient

GOOD_CHEER = {"message": "응원해요.", "small_action": "물 한 잔 마시기"}


class FakeTime:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, s):
        self.sleeps.append(s)
        self.now += s


def make(script, delays=None, config=None):
    t = FakeTime()
    delays = list(delays or [])

    def on_call(timeout):
        t.now += min(delays.pop(0), timeout) if delays else 0.1

    client = ScriptedAIClient(script, on_call=on_call)
    return AIModule(client, config or AIConfig(), clock=t.clock, sleeper=t.sleep), client, t


REQ = AIRequest(purpose="cheer", system_prompt="x", payload={"emotion": "불안"})


def test_success_first_try():
    m, client, t = make([GOOD_CHEER])
    assert m.call(REQ).message == "응원해요."
    assert m.last.attempts == 1 and t.sleeps == []


def test_timeout_then_success_retries_once_with_backoff():
    m, client, t = make([AICallError("TIMEOUT"), GOOD_CHEER], delays=[12, 1])
    assert m.call(REQ).small_action
    assert m.last.attempts == 2 and t.sleeps == [2]
    assert client.timeouts == [12, 12]  # 남은 시간 16초 중 시도 상한 12초


@pytest.mark.parametrize("status", [500, 503])
def test_retry_on_5xx(status):
    m, _, _ = make([AICallError("UPSTREAM", status=status), GOOD_CHEER])
    m.call(REQ)
    assert m.last.attempts == 2


@pytest.mark.parametrize("err", [AICallError("RATE_LIMITED", status=429), AICallError("EMPTY"), AICallError("INVALID_RESPONSE"),
                                 AICallError("UPSTREAM", status=400), AICallError("UPSTREAM", reason="BLOCKED")])
def test_not_retried(err):
    m, _, t = make([err, GOOD_CHEER])
    with pytest.raises(AICallError) as e:
        m.call(REQ)
    assert e.value.kind == err.kind and m.last.attempts == 1 and t.sleeps == []


def test_max_two_attempts():
    m, _, _ = make([AICallError("UPSTREAM", status=503)] * 5)
    with pytest.raises(AICallError):
        m.call(REQ)
    assert m.last.attempts == 2


def test_no_retry_when_not_enough_time_left():
    # 첫 시도가 21초 걸리면 남은 9초 < 백오프 2 + 최소 8 이므로 재시도하지 않는다.
    m, _, t = make([AICallError("TIMEOUT"), GOOD_CHEER], delays=[21], config=AIConfig(attempt_timeout_s=25))
    with pytest.raises(AICallError):
        m.call(REQ)
    assert m.last.attempts == 1 and t.sleeps == []


@pytest.mark.parametrize("raw,kind", [
    ({}, "EMPTY"),
    (None, "EMPTY"),
    ({"message": "x"}, "INVALID_RESPONSE"),
    ({"message": "x" * 501, "small_action": "a"}, "INVALID_RESPONSE"),
    ({"message": "  ", "small_action": "a"}, "INVALID_RESPONSE"),
])
def test_response_validation(raw, kind):
    m, _, _ = make([raw])
    with pytest.raises(AICallError) as e:
        m.call(REQ)
    assert e.value.kind == kind


def test_advice_schema_limits():
    req = AIRequest(purpose="advice_nocard", system_prompt="x", payload={})
    ok = {"perspectives": ["a"], "conversation_methods": ["b"], "message": "c"}
    m, _, _ = make([ok])
    assert m.call(req).card_insight is None
    m, _, _ = make([{**ok, "perspectives": ["a", "b", "c", "d"]}])
    with pytest.raises(AICallError):
        m.call(req)


def test_unexpected_client_exception_is_upstream():
    def boom(request, timeout):
        raise RuntimeError("x")

    m, _, _ = make([boom])
    with pytest.raises(AICallError) as e:
        m.call(REQ)
    assert e.value.kind == "UPSTREAM"


outcome = st.one_of(
    st.just("ok"), st.just("TIMEOUT"), st.just("RATE_LIMITED"), st.just("EMPTY"),
    st.sampled_from([500, 503, 400]),
)


@settings(max_examples=200, deadline=None)
@given(st.lists(outcome, min_size=1, max_size=4), st.lists(st.floats(min_value=0, max_value=40), min_size=4, max_size=4))
def test_property_14_total_wait_bound(outcomes, delays):
    script = []
    for o in outcomes:
        if o == "ok":
            script.append(GOOD_CHEER)
        elif isinstance(o, int):
            script.append(AICallError("UPSTREAM", status=o))
        else:
            script.append(AICallError(o, status=429 if o == "RATE_LIMITED" else None))
    m, client, t = make(script, delays=delays)
    try:
        m.call(REQ)
    except AICallError:
        pass
    cfg = AIConfig()
    assert m.last.attempts <= cfg.max_attempts
    assert t.now <= cfg.max_ai_wait_s + 1e-9
    assert all(timeout <= cfg.attempt_timeout_s for timeout in client.timeouts)
    if m.last.attempts == 2:
        first = script[0]
        assert isinstance(first, AICallError) and first.retryable
        assert t.sleeps == [cfg.backoff_s]


def test_modes(monkeypatch):
    assert factory.resolve_mode() == ("stub", None)
    monkeypatch.setenv("AI_MODE", "blocked")
    assert factory.resolve_mode() == ("blocked", None)
    monkeypatch.setenv("AI_MODE", "gemini")
    assert factory.resolve_mode() == ("blocked", "NO_API_KEY")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("DISABLE_EXTERNAL_AI", "1")
    assert factory.resolve_mode() == ("blocked", "DISABLE_EXTERNAL_AI")
    monkeypatch.setenv("AI_MODE", "nonsense")
    assert factory.resolve_mode() == ("blocked", "UNKNOWN_MODE")
    assert factory.status()["external_ai"] is False


def test_gemini_client_uses_single_attempt_and_ms_timeout(monkeypatch):
    """가짜 SDK로 확인한다. 실제 네트워크 호출은 없다."""
    import json

    from google import genai
    from google.genai import errors

    from service.ai.gemini_core import GeminiClient

    seen = {}

    class FakeModels:
        def __init__(self, behavior):
            self.behavior = behavior

        def generate_content(self, model, contents, config):
            seen["model"], seen["contents"], seen["config"] = model, contents, config
            return self.behavior()

    class FakeClient:
        behavior = None

        def __init__(self, api_key, http_options):
            seen["http_options"] = http_options
            self.models = FakeModels(FakeClient.behavior)

        def close(self):
            seen["closed"] = seen.get("closed", 0) + 1

    monkeypatch.setattr(genai, "Client", FakeClient)
    monkeypatch.setenv("AI_MODE","gemini")
    monkeypatch.setenv("GEMINI_API_KEY","dummy-test-only")
    client = GeminiClient("dummy")

    FakeClient.behavior = lambda: type("R", (), {"text": json.dumps(GOOD_CHEER, ensure_ascii=False)})()
    assert client.generate(REQ, 7.5) == GOOD_CHEER
    assert seen["closed"] == 1
    assert seen["http_options"].timeout == 7500
    assert seen["http_options"].retry_options.attempts == 1
    assert json.loads(seen["contents"]) == REQ.payload

    def raise_api(code):
        def f():
            raise errors.APIError(code, {"error": {"code": code, "message": "x", "status": "X"}})
        return f

    for code, kind in ((429, "RATE_LIMITED"), (503, "UPSTREAM"), (400, "UPSTREAM")):
        FakeClient.behavior = raise_api(code)
        with pytest.raises(AICallError) as e:
            client.generate(REQ, 5)
        assert e.value.kind == kind and e.value.status == code

    FakeClient.behavior = lambda: type("R", (), {"text": ""})()
    with pytest.raises(AICallError) as e:
        client.generate(REQ, 5)
    assert e.value.kind == "EMPTY"

    class ReadTimeout(Exception):
        pass

    def slow():
        raise ReadTimeout()

    FakeClient.behavior = slow
    with pytest.raises(AICallError) as e:
        client.generate(REQ, 5)
    assert e.value.kind == "TIMEOUT"