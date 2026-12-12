"""공통 오류 코드와 응답 형식 (design.md의 오류 코드 표)."""
from typing import Any

CATEGORY_REQUEST = "REQUEST"
CATEGORY_PROFILE_ACCESS = "PROFILE_ACCESS"
CATEGORY_AI_CALL = "AI_CALL"
CATEGORY_INTERNAL = "INTERNAL"

ERROR_CATEGORY = {
    "INVALID_REQUEST": CATEGORY_REQUEST,
    "INVALID_ANSWERS": CATEGORY_REQUEST,
    "MISSING_FIELD": CATEGORY_REQUEST,
    "NO_MATCH": CATEGORY_REQUEST,
    "PROFILE_NOT_FOUND": CATEGORY_PROFILE_ACCESS,
    "PROFILE_INVALID": CATEGORY_PROFILE_ACCESS,
    "PROFILE_ACCESS_ERROR": CATEGORY_PROFILE_ACCESS,
    "AUTHORIZATION_FAILED": CATEGORY_PROFILE_ACCESS,
    "AI_CALL_ERROR": CATEGORY_AI_CALL,
    "INTERNAL_ERROR": CATEGORY_INTERNAL,
}

AI_ERROR_KINDS = ("TIMEOUT", "RATE_LIMITED", "EMPTY", "INVALID_RESPONSE", "UPSTREAM")


def error_body(code: str, message: str, details: dict[str, Any] | None = None) -> dict:
    return {
        "success": False,
        "error": {
            "code": code,
            "category": ERROR_CATEGORY[code],
            "message": message,
            "details": details or {},
        },
    }