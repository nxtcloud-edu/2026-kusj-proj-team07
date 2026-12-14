"""프로필 생성과 검증. 일관성 규칙은 design.md의 "프로필 일관성 규칙"을 따른다."""
from __future__ import annotations

from typing import Any

from service import characters
from service.models import UserProfile
from service import relationship_profile
from service.tendency_core import AXES, AXIS_ORDER, CHARACTER_BY_CODE, VERSION_FILES, TendencyResult, character_id_for, questionnaire_for


class ProfileError(Exception):
    def __init__(self, code: str, reasons: list[str] | None = None):
        self.code = code  # PROFILE_NOT_FOUND | PROFILE_INVALID
        self.reasons = reasons or []
        super().__init__(f"{code}: {self.reasons}")


def create_profile_draft(result: TendencyResult, activity_preferences: list[str] | None = None) -> dict[str, Any]:
    profile = {**result.as_dict(), "activity_preferences": list(activity_preferences or [])}
    return profile


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def validate_profile(profile: Any) -> UserProfile:
    """없으면 PROFILE_NOT_FOUND, 형식이나 일관성 위반이면 PROFILE_INVALID."""
    if profile is None:
        raise ProfileError("PROFILE_NOT_FOUND")
    reasons: list[str] = []
    if not isinstance(profile, dict):
        raise ProfileError("PROFILE_INVALID", ["not_an_object"])

    required = ("type_code", "character_id", "tendency_scores", "test_version")
    for key in required:
        if key not in profile:
            reasons.append(f"missing:{key}")
    extra = set(profile) - set(required) - {"activity_preferences", "relationship_profile", "personalization_enabled"}
    if extra:
        reasons.append("unknown_fields")
    if reasons:
        raise ProfileError("PROFILE_INVALID", reasons)

    version = profile["test_version"]
    if not isinstance(version, str) or version not in VERSION_FILES:
        raise ProfileError("PROFILE_INVALID", ["unsupported_test_version"])
    qn = questionnaire_for(version)
    per_axis, threshold = qn.per_axis, qn.threshold

    code = profile["type_code"]
    if not (isinstance(code, str) and len(code) == 3 and all(code[i] in AXES[a] for i, a in enumerate(AXIS_ORDER))):
        raise ProfileError("PROFILE_INVALID", ["type_code_format"])

    if profile["character_id"] != character_id_for(code):
        reasons.append("character_mismatch")

    scores = profile["tendency_scores"]
    if not isinstance(scores, dict) or set(scores) != set(AXIS_ORDER):
        reasons.append("scores_axes")
    else:
        for i, axis in enumerate(AXIS_ORDER):
            first, second = AXES[axis]
            axis_scores = scores[axis]
            if not (isinstance(axis_scores, dict) and set(axis_scores) == {first, second}):
                reasons.append(f"scores_{axis}_directions")
                continue
            a, b = axis_scores[first], axis_scores[second]
            if not (_is_int(a) and _is_int(b) and 0 <= a <= per_axis and 0 <= b <= per_axis):
                reasons.append(f"scores_{axis}_range")
                continue
            if a + b != per_axis:
                reasons.append(f"scores_{axis}_sum")
                continue
            winner = first if a >= threshold else second
            if code[i] != winner:
                reasons.append(f"scores_{axis}_code_mismatch")

    prefs = profile.get("activity_preferences", [])
    if not isinstance(prefs, list) or not all(isinstance(p, str) for p in prefs):
        reasons.append("activity_preferences_type")
    else:
        if len(prefs) > characters.max_activity_selections():
            reasons.append("activity_preferences_too_many")
        if len(set(prefs)) != len(prefs):
            reasons.append("activity_preferences_duplicate")
        if any(p not in characters.allowed_activity_ids() for p in prefs):
            reasons.append("activity_preferences_not_allowed")

    if "personalization_enabled" in profile and not isinstance(profile["personalization_enabled"], bool):
        reasons.append("personalization_enabled_type")

    reasons.extend(relationship_profile.problems(profile.get("relationship_profile")))

    if reasons:
        raise ProfileError("PROFILE_INVALID", reasons)
    try:
        return UserProfile.model_validate({**profile, "activity_preferences": prefs})
    except Exception:
        raise ProfileError("PROFILE_INVALID", ["schema"]) from None


assert set(CHARACTER_BY_CODE) == {a + b + c for a in "DG" for b in "TI" for c in "NC"}
