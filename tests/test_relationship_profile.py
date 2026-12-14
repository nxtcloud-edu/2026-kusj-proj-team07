"""심화 프로필(rp-1.0.0) 속성 테스트. Property 4 등은 아래에 같은 전략을 재사용해 추가한다."""
from hypothesis import given, settings, strategies as st

from service import relationship_profile as rp_mod

QUESTIONS = rp_mod.questions()["questions"]
OPTIONS = {q["id"]: [o["id"] for o in q["options"]] for q in QUESTIONS}


@st.composite
def answer_maps(draw):
    """6개 질문의 임의 부분집합과 각 질문의 유효한 선택지 하나."""
    chosen = draw(st.lists(st.sampled_from(sorted(OPTIONS)), unique=True, max_size=len(OPTIONS)))
    return {qid: draw(st.sampled_from(OPTIONS[qid])) for qid in chosen}


def _ids(result):
    return [item["question_id"] for items in result.values() for item in items]


# Feature: love-profile-phase2, Property 3: 심화 프로필 요약은 답한 문항만 포함한다
# Validates: Requirements 8.8
# summary()는 중립 답(depends/unsure)도 그대로 전달하므로 결과 ID 집합은 답한 ID 집합과 정확히 같다.
@settings(max_examples=100, deadline=None)
@given(answer_maps())
def test_summary_includes_exactly_answered_questions(answers):
    result = rp_mod.summary({"version": rp_mod.VERSION, "answers": answers})
    ids = _ids(result)
    assert len(ids) == len(set(ids))
    assert set(ids) == set(answers)
    for items in result.values():
        for item in items:
            assert item["answer_id"] == answers[item["question_id"]]


def test_summary_empty_inputs():
    assert rp_mod.summary(None) == {}
    assert rp_mod.summary({}) == {}
    assert rp_mod.summary({"version": rp_mod.VERSION, "answers": {}}) == {}


NEUTRAL_PAIRS = [(qid, oid) for qid, oids in OPTIONS.items() for oid in oids if oid in ("depends", "unsure")]


# Feature: love-profile-phase2, Property 4: 중립 응답은 특정 방향으로 해석되지 않는다
# Validates: Requirements 8.9
@settings(max_examples=100, deadline=None)
@given(st.sampled_from(NEUTRAL_PAIRS))
def test_neutral_answer_is_not_interpreted(pair):
    qid, oid = pair
    assert rp_mod.answer({"version": rp_mod.VERSION, "answers": {qid: oid}}, qid) is None


# Feature: love-profile-phase2, Property 4: 중립 응답은 특정 방향으로 해석되지 않는다
# Validates: Requirements 8.9
@settings(max_examples=100, deadline=None)
@given(answer_maps())
def test_answer_neutral_none_else_option_id_unanswered_none(answers):
    rp = {"version": rp_mod.VERSION, "answers": answers}
    for qid in OPTIONS:
        got = rp_mod.answer(rp, qid)
        if qid not in answers:
            assert got is None
        elif answers[qid] in ("depends", "unsure"):
            assert got is None
        else:
            assert got == answers[qid]
