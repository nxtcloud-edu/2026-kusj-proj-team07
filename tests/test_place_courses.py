import pytest

from service import place_search
from tests.service_helpers import client, use_stub
from scripts.check_reading_quality import cases


def run_date(**changes):
    body = cases()[5][3]
    body["request"] = {"region": "서울숲", "budget_krw": 0, "time_min": 60,
                       "preferred_activity": "walk", "mandatory_fields": ["preferred_activity"], **changes}
    return client.post("/api/reading/guest/date", json=body)


@pytest.mark.parametrize("region,point", [("서울숲", "거울연못"), ("세종 호수공원", "물꽃섬")])
def test_guided_one_hour_course(monkeypatch, region, point):
    stub = use_stub(monkeypatch)
    result = run_date(region=region).json()
    course = result["date"]["course"]
    assert course["total_duration_min"] <= 60 and course["total_cost_per_person_krw"] == 0
    assert point in course["steps"][0]["place"]["name"]
    assert point not in str(stub.calls[0].payload)
    assert len(result["date"]["picks"]) == 3 and len(course["steps"]) == 1


def test_preview_has_gap_without_ai_or_map(monkeypatch):
    stub = use_stub(monkeypatch)
    monkeypatch.setattr(place_search, "_lookup", lambda *a: pytest.fail("unexpected call"))
    req = {"budget_krw": 1000, "time_min": 60, "preferred_activity": "food",
           "mandatory_fields": ["preferred_activity"], "region": "대전역", "use_map": True}
    response = client.post("/api/date/preview", json=req).json()
    assert response["count"] == 0 and "14,000원" in response["notes"][0]  # 15,000원 상한 적용
    legacy = client.post("/api/date/preview",json={**req,"use_map":False}).json()
    assert legacy["count"]==0 and "9,000원" in legacy["notes"][0]
    assert not stub.calls
    assert run_date(**req).json()["error"]["code"] == "NO_MATCH"


def test_kakao_candidate_stays_outside_ai(monkeypatch):
    stub = use_stub(monkeypatch)
    monkeypatch.setenv("KAKAO_REST_API_KEY", "fake")
    calls = []

    def lookup(params, timeout):
        calls.append(params)
        return [{"place_name": "가상역" if len(calls) == 1 else "가상공원",
                 "category_name":"공원", "address_name": "테스트주소", "id": str(len(calls)), "x": "127", "y": "36"}]

    monkeypatch.setattr(place_search, "_lookup", lookup)
    result = run_date(region="가상역", use_map=True).json()
    assert calls[1]["radius"] == 700 and len(calls) == 2
    place = result["date"]["course"]["steps"][0]["place"]
    assert place["url"] == "https://place.map.kakao.com/2"
    assert len(stub.calls) == 1 and "가상공원" not in str(stub.calls[0].payload)
    assert "테스트주소" not in str(stub.calls[0].payload)


@pytest.mark.parametrize("failure", ["timeout", "empty", "bad_id"])
def test_map_failure_preserves_course(monkeypatch, failure):
    use_stub(monkeypatch)
    monkeypatch.setenv("KAKAO_REST_API_KEY", "fake")

    def lookup(params, timeout):
        if failure == "timeout":
            raise place_search.requests.Timeout()
        if failure == "empty":
            return []
        return [{"id": "bad/link"}]

    monkeypatch.setattr(place_search, "_lookup", lookup)
    date = run_date(region="가상동", use_map=True).json()["date"]
    assert date["map_status"] in ("unavailable", "empty")
    assert date["course"]["steps"][0]["place"]["source"] == "search"
    assert not date["places_verified"]


def test_lookup_is_explicit(monkeypatch):
    use_stub(monkeypatch)
    monkeypatch.setenv("KAKAO_REST_API_KEY", "fake")
    monkeypatch.setattr(place_search, "_lookup", lambda *args: pytest.fail("unexpected call"))
    assert run_date(region="서울역").json()["date"]["map_status"] == "search_only"
    assert run_date(region="", use_map=True).status_code == 422
    assert run_date(use_map="yes").status_code == 422
