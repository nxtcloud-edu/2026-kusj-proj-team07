# Feature: personalized-tarot-dating-service, Property 21: 로그에 민감 데이터 없음
import logging

from hypothesis import HealthCheck, given, settings, strategies as st

from tests.service_helpers import client, profile, situation, use_stub


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.text(alphabet="가나다라마바사아자차카타파하 고민연락", min_size=5, max_size=60))
def test_property_21_worry_not_logged(caplog, monkeypatch, worry):
    use_stub(monkeypatch)
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        for path in ("/api/service/cheer", "/api/service/advice"):
            r = client.post(path, json={"schema_version": "1", "profile": profile(), "situation": situation(worry=worry)})
            assert r.status_code == 200
    assert worry.strip() not in caplog.text