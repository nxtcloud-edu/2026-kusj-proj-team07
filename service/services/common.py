"""세 서비스가 공유하는 요청 검증, 결과 형식, AI 입력 구성.

ServiceResult의 최상위 키는 항상 존재하고, 쓰지 않는 본문과 error는 null이다.
고민 원문과 결과는 서버에 저장하거나 로그로 남기지 않는다.
"""
from __future__ import annotations

from typing import Any

from service import characters
from service.content import service_options
from service.errors import ERROR_CATEGORY
from service.profile import ProfileError, validate_profile

SCHEMA_VERSION = "1"

SOURCE_LABELS = {
    "stub": "시연용 Stub 결과예요. 외부 AI 없이 규칙 기반으로 만들었으며 실제 AI가 생성한 결과가 아니에요.",
    "gemini": "AI(Gemini)가 생성한 결과예요.",
    "fallback": "AI 결과 대신 보여 드리는 기본 결과예요.",
    "rules": "규칙 기반 추천이에요. AI를 사용하지 않아요.",
}

PROFILE_MESSAGES = {
    "PROFILE_NOT_FOUND": "저장된 프로필이 없어요. 성향 테스트를 먼저 진행해 주세요. (프로필 저장 문제)",
    "PROFILE_INVALID": "프로필 내용이 올바르지 않아요. 성향을 다시 검사해 주세요. (프로필 저장 문제)",
}


class ServiceError(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None, status: int = 422):
        self.code, self.message, self.details, self.status = code, message, details or {}, status
        super().__init__(code)


def empty_result(service: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "service": service,
        "success": False,
        "fallback_used": False,
        "ai_source": None,
        "source_label": None,
        "base_character": None,
        "situational_card": None,
        "card_drawn": False,
        "advice": None,
        "cheer": None,
        "date": None,
        "error": None,
    }


def error_payload(code: str, message: str, details: dict | None = None) -> dict:
    return {"code": code, "category": ERROR_CATEGORY[code], "message": message, "details": details or {}}


def error_result(service: str, err: ServiceError) -> tuple[int, dict]:
    body = empty_result(service)
    body["error"] = error_payload(err.code, err.message, err.details)
    return err.status, body


def require_object(payload: Any) -> dict:
    if not isinstance(payload, dict):
        raise ServiceError("INVALID_REQUEST", "요청 형식이 올바르지 않아요.")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ServiceError("INVALID_REQUEST", "지원하지 않는 요청 버전이에요.", {"fields": ["schema_version"]})
    return payload


def check_keys(obj: dict, allowed: set[str], where: str) -> None:
    unknown = sorted(set(obj) - allowed)
    if unknown:
        raise ServiceError("INVALID_REQUEST", "알 수 없는 입력 항목이 있어요.", {"fields": [f"{where}.{k}" for k in unknown]})


def load_profile(payload: dict):
    """프로필 오류는 PROFILE_ACCESS 범주이며 AI 대체 응답으로 가리지 않는다."""
    try:
        profile = validate_profile(payload.get("profile"))
    except ProfileError as e:
        raise ServiceError(e.code, PROFILE_MESSAGES[e.code], {"reasons": e.reasons}) from None
    character = characters.character_by_id(profile.character_id)
    return profile, character


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError
    value = value.strip()
    return value or None


def parse_situation(raw: Any) -> dict[str, Any]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ServiceError("INVALID_REQUEST", "상황 입력 형식이 올바르지 않아요.", {"fields": ["situation"]})
    check_keys(raw, {"relationship_status", "emotion", "worry"}, "situation")
    try:
        status, emotion, worry = (_text(raw.get(k)) for k in ("relationship_status", "emotion", "worry"))
    except TypeError:
        raise ServiceError("INVALID_REQUEST", "상황 입력 형식이 올바르지 않아요.", {"fields": ["situation"]}) from None
    missing = [name for name, v in (("relationship_status", status), ("emotion", emotion)) if v is None]
    if missing:
        raise ServiceError("MISSING_FIELD", "필수 항목을 입력해 주세요.", {"fields": missing})
    opts = service_options()
    bad = []
    if status not in opts["relationship_statuses"]:
        bad.append("relationship_status")
    if emotion not in opts["emotions"]:
        bad.append("emotion")
    if bad:
        raise ServiceError("INVALID_REQUEST", "선택지에 없는 값이 있어요.", {"fields": bad})
    if worry is not None and len(worry) > opts["worry_max_length"]:
        raise ServiceError("INVALID_REQUEST", f"고민은 {opts['worry_max_length']}자 이하로 적어 주세요.", {"fields": ["worry"]})
    return {"relationship_status": status, "emotion": emotion, "worry": worry}


def base_character(character: dict) -> dict:
    return {"id": character["id"], "name_ko": character["name_ko"], "type_code": character["type_code"],
            "image_url": character.get("image_url"), "image_card_id": character.get("image_card_id")}


def ai_payload(profile, character: dict, situation: dict | None, card: dict | None) -> dict[str, Any]:
    """AI(또는 Stub)에 보내는 허용 목록 필드. 개인 식별 정보 필드는 존재하지 않는다."""
    payload: dict[str, Any] = {
        "character_id": profile.character_id,
        "character_name": character["name_ko"],
        "type_code": profile.type_code,
        "tendency_scores": profile.tendency_scores,
    }
    if situation:
        payload["relationship_status"] = situation["relationship_status"]
        payload["emotion"] = situation["emotion"]
        if situation.get("worry"):
            payload["worry"] = situation["worry"]
    if card:
        payload["card"] = {k: card[k] for k in ("card_id", "name_ko", "orientation", "meaning", "theme")}
    return payload