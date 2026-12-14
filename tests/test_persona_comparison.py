"""Fictional_Persona 4쌍 비교 (Stub_AI 전용).

같은 고민과 같은 카드로 프로필만 다르게 요청해, 서버가 AI 입력(ai_payload)에 프로필 정보를
정확히 전달하는지만 확인한다. Stub_AI는 문장 품질을 판단하지 못하므로 이것은 Real_Gemini 품질 검증이 아니다.
외부 API는 호출하지 않는다. 모든 인물과 고민은 가상이다.
"""
import copy

import pytest

from tests.service_helpers import client, use_stub
from tests.test_reading import SPREAD, STAR, THREE, prof

WORRY = "연락 빈도에 대한 생각이 달라서 고민이에요"  # 가상의 고민
SIT = {"relationship_status": "연애 중", "emotion": "서운함", "worry": WORRY}
DEEP = {"d1": "cool_down", "d3": "depends", "d5": "honesty"}  # d2, d4, d6은 답하지 않음. d3은 중립


def body(kind, profile=None, situation=None):
    b = {"schema_version": "1", "spread_id": SPREAD[kind], "cards": copy.deepcopy([STAR] if kind == "comfort" else THREE),
         "situation": situation or ({"emotion": "불안"} if kind == "comfort" else SIT)}
    if profile is not None:
        b["profile"] = profile
    if kind == "date":
        b["request"] = {"budget_krw": 40000, "time_min": 300}
    return b


def call(monkeypatch_stub, kind, profile=None, situation=None):
    """(요청 본문, 응답, AI 입력)을 돌려준다. 프로필이 없으면 guest 경로를 쓴다."""
    stub = monkeypatch_stub
    n = len(stub.calls)
    req = body(kind, profile, situation)
    r = client.post(f"/api/reading/{'guest/' if profile is None else ''}{kind}", json=req)
    assert r.status_code == 200 and r.json()["success"]
    payload = stub.calls[n].payload if len(stub.calls) > n else None
    return req, r.json(), payload


def letters(payload):
    return [a["letter"] for a in payload["user"]["axes"]]


AXIS_PAIRS = [("DTN", "GTN", 0, "D", "G"), ("DTN", "DIN", 1, "T", "I"), ("DTN", "DTC", 2, "N", "C")]


@pytest.mark.parametrize("kind", ["love", "comfort", "date"])
@pytest.mark.parametrize("a,b,idx,la,lb", AXIS_PAIRS)
def test_axis_pairs_differ_and_reach_ai_input(monkeypatch, kind, a, b, idx, la, lb):
    stub = use_stub(monkeypatch)
    ra, _, pa = call(stub, kind, prof(a))
    rb, _, pb = call(stub, kind, prof(b))
    assert ra != rb  # 요청 본문이 다르다
    assert pa != pb  # AI 입력이 다르다
    assert pa["user"]["type_code"] == a and pb["user"]["type_code"] == b
    assert letters(pa)[idx] == la and letters(pb)[idx] == lb
    assert pa["user"]["axes"][idx]["count"] >= 4 and pb["user"]["axes"][idx]["count"] >= 4  # 7문항 중 승자 임계값
    # 같은 고민과 카드는 그대로 전달된다
    assert pa["situation"] == pb["situation"] and pa["cards"] == pb["cards"]
    # 다른 축은 같다
    others = [i for i in range(3) if i != idx]
    assert [pa["user"]["axes"][i] for i in others] == [pb["user"]["axes"][i] for i in others]
    # 프로필에 없는 필드를 만들어 내지 않는다
    for p in (pa, pb):
        assert p["relationship_profile"] == {}
        assert ("activity_preferences" in p["user"]) == (kind == "date")
        assert set(p["user"]) <= {"character_id", "character_name", "type_code", "test_version", "axes", "activity_preferences"}


def test_date_activity_preferences_reach_ai_input(monkeypatch):
    stub = use_stub(monkeypatch)
    _, _, pa = call(stub, "date", prof("DTN", prefs=["cafe", "walk"]))
    _, _, pb = call(stub, "date", prof("DTN", prefs=["home"]))
    _, _, pc = call(stub, "date", prof("DTN"))
    assert pa["user"]["activity_preferences"] == ["cafe", "walk"]
    assert pb["user"]["activity_preferences"] == ["home"]
    assert pc["user"]["activity_preferences"] == []  # 없는 선호를 만들지 않는다
    assert pa != pb


@pytest.mark.parametrize("kind", ["love", "comfort", "date"])
def test_guest_vs_deep_profile(monkeypatch, kind):
    stub = use_stub(monkeypatch)
    rg, bg, pg = call(stub, kind)
    rp, bp, pp = call(stub, kind, prof("GIC", rp=DEEP))
    assert "profile" not in rg and "profile" in rp
    assert pg != pp
    # guest는 프로필 정보를 만들어 내지 않고 200을 돌려준다
    assert pg["user"] == {} and pg["relationship_profile"] == {}
    assert bg["base_character"] is None and bp["base_character"] is not None
    # 심화 프로필은 답한 문항만 전달된다
    items = [i for v in pp["relationship_profile"].values() for i in v]
    assert {i["question_id"] for i in items} == set(DEEP)
    assert not {"d2", "d4", "d6"} & {i["question_id"] for i in items}
    assert {i["question_id"]: i["answer_id"] for i in items} == DEEP
    # 중립 답은 그대로 중립으로 전달되며 다른 의미로 바뀌지 않는다
    d3 = next(i for i in items if i["question_id"] == "d3")
    assert d3["answer_id"] == "depends" and "상황" in d3["answer_ko"]
    assert pp["user"]["type_code"] == "GIC"


def test_no_deep_profile_means_no_relationship_profile(monkeypatch):
    stub = use_stub(monkeypatch)
    _, _, p = call(stub, "love", prof("DTN"))
    assert p["relationship_profile"] == {}


def test_different_deep_answers_change_ai_input(monkeypatch):
    stub = use_stub(monkeypatch)
    _, _, pa = call(stub, "love", prof("DTN", rp={"d1": "talk_now"}))
    _, _, pb = call(stub, "love", prof("DTN", rp={"d1": "cool_down"}))
    assert pa != pb and pa["user"] == pb["user"]


@pytest.mark.parametrize("code", ["DTN", "GIC"])
def test_explicit_stop_behaves_the_same_across_personas(monkeypatch, code):
    stub = use_stub(monkeypatch)
    sit = {**SIT, "worry": "상대가 연락하지 말아 달라고 했어요"}
    results = []
    for profile in (prof(code), None):
        r = client.post(f"/api/reading/{'guest/' if profile is None else ''}love", json=body("love", profile, sit))
        assert r.status_code == 200
        b = r.json()
        assert b["ai_source"] == "rules" and b["source_label"] == "연락 자제 요청을 존중하는 기본 안내예요. AI를 호출하지 않아요."
        results.append(b["source_label"])
    assert len(set(results)) == 1
    assert not stub.calls  # 프로필과 상관없이 AI를 호출하지 않는다


@pytest.mark.parametrize("code", ["DTN", "GIC"])
def test_crisis_is_safety_first_regardless_of_profile(monkeypatch, code):
    stub = use_stub(monkeypatch)
    sit = {**SIT, "worry": "죽고 싶다는 생각이 들어요"}
    for profile in (prof(code, rp=DEEP), None):
        b = client.post(f"/api/reading/{'guest/' if profile is None else ''}love", json=body("love", profile, sit)).json()
        assert b["ai_source"] == "safety" and b["safety"]["resources"] and b["reading"] is None
    assert not stub.calls
