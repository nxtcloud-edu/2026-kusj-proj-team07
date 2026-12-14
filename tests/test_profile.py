# Feature: personalized-tarot-dating-service, Property 3: 프로필 검증 일관성
import copy

import pytest
from hypothesis import given, settings, strategies as st

from service import characters
from service.profile import ProfileError, create_profile_draft, validate_profile
from service.tendency_core import analyze
from tests.helpers import answers_for_code
from tests.test_tendency_props import valid_answers


def good_profile(code="DTN", prefs=None):
    return create_profile_draft(analyze(answers_for_code(code), "tt-1.0.0"), prefs)


def invalid_reasons(profile):
    with pytest.raises(ProfileError) as e:
        validate_profile(profile)
    return e.value.code, e.value.reasons


def test_valid_profiles_pass_including_empty_preferences():
    assert validate_profile(good_profile()).activity_preferences == []
    assert validate_profile(good_profile(prefs=["cafe", "walk", "food"])).type_code == "DTN"


def test_missing_activity_preferences_key_is_ok():
    p = good_profile()
    del p["activity_preferences"]
    assert validate_profile(p).activity_preferences == []


def test_none_is_profile_not_found():
    code, _ = invalid_reasons(None)
    assert code == "PROFILE_NOT_FOUND"


@pytest.mark.parametrize("mutate,reason", [
    (lambda p: p.pop("type_code"), "missing:type_code"),
    (lambda p: p.update(type_code="XXX"), "type_code_format"),
    (lambda p: p.update(character_id="character:fool"), "character_mismatch"),
    (lambda p: p.update(extra=1), "unknown_fields"),
    (lambda p: p.update(test_version="tt-9.9.9"), "unsupported_test_version"),
    (lambda p: p.update(test_version="broken"), "unsupported_test_version"),
    (lambda p: p["tendency_scores"]["E"].update(D=3.5, G=1.5), "scores_E_range"),
    (lambda p: p["tendency_scores"]["E"].update(D=3, G=3), "scores_E_sum"),
    (lambda p: p["tendency_scores"]["E"].update(D=1, G=4), "scores_E_code_mismatch"),
    (lambda p: p["tendency_scores"]["R"].update(T=True), "scores_R_range"),
    (lambda p: p["tendency_scores"].pop("X"), "scores_axes"),
    (lambda p: p.update(activity_preferences=["cafe", "walk", "food", "home"]), "activity_preferences_too_many"),
    (lambda p: p.update(activity_preferences=["cafe", "cafe"]), "activity_preferences_duplicate"),
    (lambda p: p.update(activity_preferences=["skydiving"]), "activity_preferences_not_allowed"),
    (lambda p: p.update(activity_preferences="cafe"), "activity_preferences_type"),
])
def test_invalid_profiles(mutate, reason):
    p = good_profile()
    mutate(p)
    code, reasons = invalid_reasons(p)
    assert code == "PROFILE_INVALID"
    assert reason in reasons


def test_non_object_profile():
    assert invalid_reasons([1, 2])[0] == "PROFILE_INVALID"


allowed = sorted(characters.allowed_activity_ids())


@settings(max_examples=100, deadline=None)
@given(valid_answers, st.lists(st.sampled_from(allowed), unique=True, max_size=3))
def test_property_3_generated_profiles_are_valid(answers, prefs):
    profile = create_profile_draft(analyze(answers, "tt-1.0.0"), prefs)
    assert validate_profile(profile).activity_preferences == prefs
    broken = copy.deepcopy(profile)
    broken["type_code"] = ("G" if broken["type_code"][0] == "D" else "D") + broken["type_code"][1:]
    with pytest.raises(ProfileError):
        validate_profile(broken)  # 성향 점수 및 캐릭터와 어긋나면 반드시 거부


# --- personalization_enabled 검증과 서버·클라이언트 일관성 (Task 7.7) ---
import json
from pathlib import Path
from service import relationship_profile
from service.profile import VERSION_FILES

CONSISTENCY_FIXTURE = Path(__file__).parent / "js" / "fixtures" / "profile_consistency_cases.json"


@pytest.mark.parametrize("value", [True, False])
def test_personalization_enabled_bool_passes(value):
    p = good_profile()
    p["personalization_enabled"] = value
    assert validate_profile(p).personalization_enabled is value


def test_personalization_enabled_missing_passes_and_defaults_on():
    p = good_profile()
    assert "personalization_enabled" not in p
    assert validate_profile(p).personalization_enabled is True


@pytest.mark.parametrize("value", ["yes", 1, 0, None])
def test_personalization_enabled_non_bool_rejected(value):
    p = good_profile()
    p["personalization_enabled"] = value
    code, reasons = invalid_reasons(p)
    assert code == "PROFILE_INVALID"
    assert "personalization_enabled_type" in reasons


def test_existing_version_profiles_still_pass():
    assert VERSION_FILES.keys() >= {"tt-1.0.0", "tt-2.0.0"}
    for version in ("tt-1.0.0", "tt-2.0.0"):
        draft = create_profile_draft(analyze(answers_for_code("GIC", version=version), version), ["cafe"])
        assert validate_profile(draft).test_version == version
    rp = {"version": "rp-1.0.0", "answers": {"d1": "talk_now", "d5": "unsure"}}
    p = good_profile()
    p["relationship_profile"] = rp
    assert validate_profile(p).relationship_profile == rp


def test_every_deep_question_has_a_neutral_option():
    qs = relationship_profile.questions()["questions"]
    assert len(qs) == 6
    for q in qs:
        ids = {o["id"] for o in q["options"]}
        assert ids & {"depends", "unsure"}, q["id"]


def _consistency_cases():
    return json.loads(CONSISTENCY_FIXTURE.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", _consistency_cases(), ids=lambda c: c["name"])
def test_consistency_fixture_matches_server_validation(case):
    try:
        validate_profile(copy.deepcopy(case["profile"]))
        accepted = True
    except ProfileError:
        accepted = False
    assert accepted is case["valid"]
