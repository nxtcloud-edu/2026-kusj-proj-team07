"""The comparison runner uses the real app handlers with a replaceable client."""
from service.ai.errors import AICallError
from service.ai.stub import StubAIClient

from scripts.compare_consultation import NEW_FACT, evaluate


def test_comparison_chains_only_the_original_card_reading(tmp_path):
    client = StubAIClient()
    results = evaluate(client, tmp_path)
    assert [case["source"] for case in results] == ["stub"] * 4
    assert len(list(tmp_path.glob("*.reserved"))) == 4
    first, alternate, following = client.calls[1:]
    assert first.payload["situation"] == alternate.payload["situation"]
    assert first.payload["cards"] != alternate.payload["cards"]
    assert following.payload["context"]["cards"] == first.payload["cards"]
    assert following.payload["message"] == NEW_FACT
    assert "conversation_token" not in (tmp_path / "followup_update.json").read_text(encoding="utf-8")


def test_comparison_skips_followup_after_failed_original():
    class FailingClient(StubAIClient):
        source = "gemini"

        def generate(self, request, timeout_s):
            if len(self.calls) == 1:
                self.calls.append(request)
                raise AICallError("UPSTREAM", status=503)
            return super().generate(request, timeout_s)

    client = FailingClient()
    results = evaluate(client)
    assert len(client.calls) == 3
    assert results[1]["source"] == "fallback"
    assert "skipped" in results[3]


def test_extended_suite_preserves_corrections_after_updates(tmp_path):
    client = StubAIClient()
    results = evaluate(client, tmp_path, suite="extended")
    assert len(results) == len(list(tmp_path.glob("*.reserved"))) == 6
    followup = client.calls[-1].payload
    assert "정정할게요" in followup["message"]
    assert followup["history"][-1]["user"] == NEW_FACT


def test_transient_retry_counts_toward_the_same_limit(monkeypatch, tmp_path):
    monkeypatch.setattr("scripts.compare_consultation.time.sleep", lambda seconds: None)

    class OnceUnavailable(StubAIClient):
        def generate(self, request, timeout_s):
            if not self.calls:
                self.calls.append(request)
                raise AICallError("UPSTREAM", status=503)
            return super().generate(request, timeout_s)

    model = OnceUnavailable()
    results = evaluate(model, tmp_path, suite="extended", retry=True)
    assert len(model.calls) == len(list(tmp_path.glob("*.reserved"))) == 6
    assert results[0]["attempt"]["calls"] == 2
    assert "skipped" in results[-1]
