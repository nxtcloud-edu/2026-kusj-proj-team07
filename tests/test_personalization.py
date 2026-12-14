from hypothesis import given, settings, strategies as st

from service.characters import allowed_activity_ids, character_by_id
from service.profile import create_profile_draft, validate_profile
from service.reading import user_payload
from service.tendency_core import AXIS_ORDER, analyze, questionnaire_for

VERSION = "tt-2.0.0"
QUESTION_IDS = [q.id for q in questionnaire_for(VERSION).questions]
ACTIVITIES = sorted(allowed_activity_ids())


@st.composite
def profiles(draw):
    options = draw(st.lists(st.sampled_from(["a", "b"]), min_size=len(QUESTION_IDS), max_size=len(QUESTION_IDS)))
    answers = [{"question_id": q, "option": o} for q, o in zip(QUESTION_IDS, options)]
    prefs = draw(st.lists(st.sampled_from(ACTIVITIES), max_size=3, unique=True))
    return validate_profile(create_profile_draft(analyze(answers, VERSION), prefs))


# Feature: love-profile-phase2, Property 6: 개인화 컨텍스트는 저장된 축 점수와 활동 선호를 그대로 반영한다
# **Validates: Requirements 10.3, 10.4**
@settings(max_examples=100, deadline=None)
@given(profile=profiles(), kind=st.sampled_from(["love", "comfort", "date"]))
def test_user_payload_reflects_scores_and_activity_preferences(profile, kind):
    character = character_by_id(profile.character_id)
    user = user_payload(profile, character, kind)
    assert [a["axis"] for a in user["axes"]] == list(AXIS_ORDER)
    for a in user["axes"]:
        scores = profile.tendency_scores[a["axis"]]
        assert a["count"] == scores[a["letter"]]
        assert a["count"] + scores[a["other"]] == a["of"]
    if kind == "date":
        assert user["activity_preferences"] == list(profile.activity_preferences)
    else:
        assert "activity_preferences" not in user
