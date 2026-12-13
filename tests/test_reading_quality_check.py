import json
import sys
from pathlib import Path

import pytest

from scripts import check_reading_quality as check
from service import reading
from service.ai.gemini_core import GeminiClient
from service.reading_content import compose_reading
from tests.service_helpers import use_stub, scripted


def test_quality_cases_are_valid_and_contact_pair_is_controlled(monkeypatch):
    stub = use_stub(monkeypatch)
    cases = check.cases()
    guest, personal = cases[0][3], dict(cases[1][3])
    personal.pop("profile")
    assert guest == personal
    for name, kind, is_guest, payload in cases:
        status, body = reading.handle(kind, payload, guest=is_guest)
        assert status == 200 and body["success"]
        if name=="breakup":
            assert body["ai_source"]=="rules" and "보내지 않을 메모" in body["reading"]["conversation_examples"][0]
        else:
            assert body["ai_source"]=="stub", name
    assert len(stub.calls)==5


def test_manual_check_caps_total_and_rejects_repeated_case(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-not-a-real-key")
    for key, value in {"AI_MODE": "stub", "DISABLE_EXTERNAL_AI": "1", "AI_MAX_ATTEMPTS": "2"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(check.subprocess, "check_output", lambda *a, **kw: str(tmp_path))
    # 이별 사례의 연락 자제 요청은 AI 호출 없이 처리한다. 한도 테스트에서는 경계 없는 가상 고민으로 대체한다.
    sample = check.cases()
    sample[2][3]["situation"]["worry"]="이별 후 남은 마음을 정리하고 싶어요."
    monkeypatch.setattr(check,"cases",lambda:sample)
    calls = []

    def fake_generate(self, request, timeout_s):
        calls.append(request)
        return compose_reading(request.payload["reading_kind"], request.payload)

    monkeypatch.setattr(GeminiClient, "generate", fake_generate)
    monkeypatch.setattr(sys, "argv", ["check", "--case", "1"])
    check.main()
    assert not calls  # dry run
    for n in range(1, 7):
        monkeypatch.setattr(sys, "argv", ["check", "--case", str(n), "--execute"])
        check.main()
        assert GeminiClient.generate is fake_generate
        if n == 1:
            with pytest.raises(SystemExit):
                check.main()
            assert len(calls) == 1
    with pytest.raises(SystemExit):
        check.main()
    assert len(calls) == 6 and len(list(tmp_path.glob("*.reserved"))) == 6
    assert not (tmp_path / "running.lock").exists()
    for path in tmp_path.glob("*.json"):
        raw = path.read_text(encoding="utf-8")
        assert "dummy-not-a-real-key" not in raw
        assert json.loads(raw)["calls"] == 1


def test_captured_real_date_response_cannot_add_a_return_trip(monkeypatch):
    fixture = json.loads((Path(__file__).parent / "fixtures/gemini_date_2026_12_13.json").read_text(encoding="utf-8"))
    fake = scripted(monkeypatch, [fixture["raw_response"]])
    status, body = reading.handle("date", fixture["request"], guest=True)
    assert status == 200 and len(fake.calls) == 1
    assert body["fallback_used"] and body["error"]["details"]["reason"] == "COURSE_ORDER_MISMATCH"
    date = body["date"]
    ids = [s["id"] for s in date["course"]["steps"]]
    ordered = [ids.index(p["activity"]["id"]) for p in date["picks"]]
    assert ordered == sorted(ordered) and ordered[0] == 0 and ordered[-1] == len(ids) - 1
    assert date["course"]["total_cost_per_person_krw"] <= 40000
    assert date["course"]["total_duration_min"] <= 300
