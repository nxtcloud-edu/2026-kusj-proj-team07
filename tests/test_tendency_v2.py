import collections

import pytest
from hypothesis import given, settings, strategies as st

from service import relationship_profile
from service.profile import ProfileError, create_profile_draft, validate_profile
from service.tendency_core import AXES, AXIS_ORDER, CHARACTER_BY_CODE, CURRENT_VERSION, InvalidAnswersError, analyze, questionnaire_for
from tests.helpers import answers_for_code
from tests.service_helpers import client

V2 = "tt-2.0.0"
QN = questionnaire_for(V2)
CODES = list(CHARACTER_BY_CODE)


def test_v2_structure():
    assert CURRENT_VERSION == V2 and QN.per_axis == 7 and QN.threshold == 4
    assert [q.id for q in QN.questions] == [f"q{i:02d}" for i in range(1, 22)]
    assert collections.Counter(q.axis for q in QN.questions) == {"E": 7, "R": 7, "X": 7}
    texts = [q.text_ko for q in QN.questions]
    assert len(set(texts)) == 21  # 같은 질문 반복 없음
    for axis in AXES:
        qs = [q for q in QN.questions if q.axis == axis]
        assert all(set(q.directions.values()) == set(AXES[axis]) for q in qs)
        firsts = collections.Counter(q.directions["a"] for q in qs)
        assert set(firsts) == set(AXES[axis]) and max(firsts.values()) <= 4  # 선택지 위치 균형


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("margin", [7, 4])
def test_v2_types_and_four_three_boundary(code, margin):
    r = analyze(answers_for_code(code, version=V2, margin=margin), V2)
    assert r.type_code == code and r.test_version == V2
    for axis in AXIS_ORDER:
        assert sorted(r.tendency_scores[axis].values()) == ([0, 7] if margin == 7 else [3, 4])


@settings(max_examples=200, deadline=None)
@given(st.lists(st.sampled_from("ab"), min_size=21, max_size=21))
def test_v2_majority_and_determinism(opts):
    answers = [{"question_id": q.id, "option": o} for q, o in zip(QN.questions, opts)]
    r = analyze(answers, V2)
    for i, axis in enumerate(AXIS_ORDER):
        s = r.tendency_scores[axis]
        assert sum(s.values()) == 7 and s[r.type_code[i]] >= 4
    assert analyze(list(reversed(answers)), V2) == r


def test_v2_rejects_v1_answers_and_bad_input():
    with pytest.raises(InvalidAnswersError) as e:
        analyze(answers_for_code("DTN"), V2)  # 15문항 답은 21문항 검사에서 누락으로 거절
    assert e.value.reason == "MISSING"
    with pytest.raises(InvalidAnswersError) as e:
        analyze(answers_for_code("DTN", version=V2), "tt-1.0.0")
    assert e.value.reason == "INVALID_QUESTION"


def test_profiles_of_both_versions_validate_without_conversion():
    v1 = create_profile_draft(analyze(answers_for_code("GIC"), "tt-1.0.0"))
    v2 = create_profile_draft(analyze(answers_for_code("GIC", version=V2, margin=4), V2))
    assert validate_profile(v1).test_version == "tt-1.0.0"
    assert validate_profile(v2).tendency_scores["E"] == {"D": 3, "G": 4}
    mixed = {**v2, "test_version": "tt-1.0.0"}  # 21문항 점수를 15문항 버전으로 주장
    with pytest.raises(ProfileError):
        validate_profile(mixed)
    with pytest.raises(ProfileError):
        validate_profile({**v1, "test_version": V2})


def test_relationship_profile_is_optional_and_validated():
    p = create_profile_draft(analyze(answers_for_code("DTN", version=V2), V2))
    assert validate_profile(p).relationship_profile is None
    partial = {**p, "relationship_profile": {"version": "rp-1.0.0", "answers": {"d1": "cool_down", "d3": "listen"}}}
    assert validate_profile(partial).type_code == "DTN"  # 심화 답은 캐릭터를 바꾸지 않는다
    assert validate_profile({**p, "relationship_profile": {"version": "rp-1.0.0", "answers": {}}})
    for bad in ({"version": "rp-9", "answers": {}}, {"version": "rp-1.0.0", "answers": {"d1": "shout"}},
                {"version": "rp-1.0.0", "answers": {"zz": "listen"}}, {"version": "rp-1.0.0", "answers": {}, "x": 1}, "text"):
        with pytest.raises(ProfileError):
            validate_profile({**p, "relationship_profile": bad})


def test_relationship_summary_keeps_only_answered():
    s = relationship_profile.summary({"version": "rp-1.0.0", "answers": {"d3": "solution", "d1": "depends"}})
    assert set(s) == {"conflict", "needs"}
    assert s["needs"][0]["answer_id"] == "solution" and "values" not in s
    assert relationship_profile.answer({"answers": {"d1": "depends"}}, "d1") is None


def test_deep_questions_endpoint_and_v2_questions():
    deep = client.get("/api/profile/deep-questions").json()
    assert collections.Counter(q["area"] for q in deep["questions"]) == {"conflict": 2, "needs": 2, "values": 2}
    assert all(len(q["options"]) >= 4 for q in deep["questions"])
    body = client.get("/api/tendency/questions").json()
    assert body["test_version"] == V2 and body["per_axis"] == 7 and "direction" not in str(body["questions"])
    r = client.post("/api/tendency/analyze", json={"test_version": V2, "answers": answers_for_code("GTC", version=V2)})
    assert r.status_code == 200 and r.json()["profile"]["test_version"] == V2