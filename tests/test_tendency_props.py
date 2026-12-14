# Feature: personalized-tarot-dating-service, Property 1: 성향 분류 정확성
# Feature: personalized-tarot-dating-service, Property 2: 잘못된 답변 거부
from hypothesis import given, settings, strategies as st

import pytest

from service.tendency_core import (
    AXES, AXIS_ORDER, CHARACTER_BY_CODE, InvalidAnswersError, analyze, questionnaire_for,
)

QN = questionnaire_for("tt-1.0.0")
valid_answers = st.lists(st.sampled_from(["a", "b"]), min_size=15, max_size=15).map(
    lambda opts: [{"question_id": q.id, "option": o} for q, o in zip(QN.questions, opts)]
)


@settings(max_examples=200, deadline=None)
@given(valid_answers)
def test_property_1_classification(answers):
    r = analyze(answers, "tt-1.0.0")
    by_id = QN.by_id()
    counts = {a: {d: 0 for d in AXES[a]} for a in AXIS_ORDER}
    for item in answers:
        q = by_id[item["question_id"]]
        counts[q.axis][q.directions[item["option"]]] += 1
    assert r.tendency_scores == counts
    code = ""
    for axis in AXIS_ORDER:
        first, second = AXES[axis]
        assert counts[axis][first] + counts[axis][second] == 5
        assert counts[axis][first] != counts[axis][second]  # 동점 없음
        winner = first if counts[axis][first] >= 3 else second
        assert counts[axis][winner] >= 3
        code += winner
    assert r.type_code == code
    assert r.character_id == "character:" + CHARACTER_BY_CODE[code]
    assert r.test_version == "tt-1.0.0"
    assert analyze(list(answers), "tt-1.0.0") == r  # 결정성


@settings(max_examples=200, deadline=None)
@given(valid_answers, st.data())
def test_property_2_invalid_answers_rejected(answers, data):
    kind = data.draw(st.sampled_from(["remove", "duplicate", "bad_question", "bad_option"]))
    mutated = [dict(a) for a in answers]
    idx = data.draw(st.integers(min_value=0, max_value=14))
    if kind == "remove":
        del mutated[idx]
        expected = "MISSING"
    elif kind == "duplicate":
        mutated.append(dict(mutated[idx]))
        expected = "DUPLICATE"
    elif kind == "bad_question":
        mutated[idx]["question_id"] = data.draw(st.sampled_from(["q00", "q16", "x1", "", "Q01"]))
        expected = "INVALID_QUESTION"
    else:
        mutated[idx]["option"] = data.draw(st.sampled_from(["c", "A", "", "1"]))
        expected = "INVALID_OPTION"
    with pytest.raises(InvalidAnswersError) as e:
        analyze(mutated, "tt-1.0.0")
    assert e.value.reason == expected


@pytest.mark.parametrize("bad", [None, "abc", 5, {}, [None], [1, 2, 3], [{"question_id": "q01"}], [{"option": "a"}]])
def test_malformed_inputs_raise_instead_of_crashing(bad):
    with pytest.raises(InvalidAnswersError):
        analyze(bad, "tt-1.0.0")


# Feature: love-profile-phase2, Property 1: 성향 분석의 결정성
# **Validates: Requirements 3.4**
QN2 = questionnaire_for("tt-2.0.0")


@settings(max_examples=100, deadline=None)
@given(
    st.lists(st.sampled_from(["a", "b"]), min_size=len(QN2.questions), max_size=len(QN2.questions)),
    st.randoms(use_true_random=False),
)
def test_phase2_property_1_determinism_tt_2_0_0(opts, rnd):
    assert len(QN2.questions) == 21
    answers = [{"question_id": q.id, "option": o} for q, o in zip(QN2.questions, opts)]
    first = analyze(answers, "tt-2.0.0")
    shuffled = list(answers)
    rnd.shuffle(shuffled)
    for candidate in (answers, list(answers), shuffled):
        again = analyze(candidate, "tt-2.0.0")
        assert again.type_code == first.type_code
        assert again.character_id == first.character_id
        assert again.tendency_scores == first.tendency_scores


# Feature: love-profile-phase2, Property 2: 축 점수 합계와 승자 임계값 불변식
# Validates: Requirements 3.7
@settings(max_examples=100, deadline=None)
@given(
    st.lists(st.sampled_from(["a", "b"]), min_size=len(QN2.questions), max_size=len(QN2.questions))
)
def test_phase2_property_2_axis_sum_and_winner_threshold_tt_2_0_0(opts):
    answers = [{"question_id": q.id, "option": o} for q, o in zip(QN2.questions, opts)]
    r = analyze(answers, "tt-2.0.0")
    by_id = QN2.by_id()
    expected = {a: {d: 0 for d in AXES[a]} for a in AXIS_ORDER}
    for item in answers:
        q = by_id[item["question_id"]]
        expected[q.axis][q.directions[item["option"]]] += 1
    assert r.tendency_scores == expected
    assert len(r.type_code) == len(AXIS_ORDER)
    for pos, axis in enumerate(AXIS_ORDER):
        first, second = AXES[axis]
        scores = r.tendency_scores[axis]
        assert scores[first] + scores[second] == 7
        winners = [d for d in (first, second) if scores[d] >= 4]
        assert len(winners) == 1
        assert r.type_code[pos] == winners[0]
