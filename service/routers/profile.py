"""성향 분석과 프로필 검증 엔드포인트 (TENDENCY_BACKEND=local)."""
from typing import Any

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

from service import characters
from service.errors import error_body
from service.profile import ProfileError, create_profile_draft, validate_profile
from service.tendency_core import InvalidAnswersError, analyze, default_questionnaire

router = APIRouter()

_REASON_MESSAGE = {
    "MISSING": "답하지 않은 질문이 있어요. 모든 질문에 답해 주세요.",
    "DUPLICATE": "같은 질문에 답이 두 번 이상 들어 있어요.",
    "INVALID_QUESTION": "알 수 없는 질문이 포함되어 있어요.",
    "INVALID_OPTION": "알 수 없는 선택지가 포함되어 있어요.",
    "UNSUPPORTED_VERSION": "지원하지 않는 테스트 버전이에요. 페이지를 새로고침해 주세요.",
}


@router.get("/api/tendency/questions")
def get_questions():
    """질문과 선택지를 돌려준다. 선택지가 어떤 방향인지는 내려주지 않는다."""
    qn = default_questionnaire()
    import json
    from service.tendency_core import DATA_DIR

    from service.tendency_core import VERSION_FILES

    raw = json.loads((DATA_DIR / VERSION_FILES[qn.test_version]).read_text(encoding="utf-8"))
    return {
        "test_version": qn.test_version,
        "title": raw["title"],
        "note": raw["note"],
        "total": len(qn.questions),
        "per_axis": qn.per_axis,
        "axes": raw.get("axes"),
        "questions": [
            {"id": q.id, "axis": q.axis, "text_ko": q.text_ko, "options": dict(q.option_texts)}
            for q in qn.questions
        ],
    }


@router.get("/api/characters")
def get_characters():
    return {"characters": characters.all_characters(), "disclaimer": characters.disclaimer()}


@router.get("/api/profile/options")
def get_profile_options():
    return characters.activity_options()


@router.post("/api/tendency/analyze")
def tendency_analyze(payload: dict[str, Any] = Body(...)):
    answers = payload.get("answers")
    test_version = payload.get("test_version")
    if "answers" not in payload or not isinstance(test_version, str):
        fields = [f for f in ("test_version", "answers") if f not in payload or (f == "test_version" and not isinstance(test_version, str))]
        return JSONResponse(
            status_code=422,
            content=error_body("INVALID_REQUEST", "요청 형식이 올바르지 않아요.", {"fields": fields}),
        )
    try:
        result = analyze(answers, test_version)
    except InvalidAnswersError as e:
        return JSONResponse(
            status_code=422,
            content=error_body(
                "INVALID_ANSWERS",
                _REASON_MESSAGE.get(e.reason, "답변을 확인해 주세요."),
                {"reason": e.reason, "question_ids": e.question_ids},
            ),
        )
    profile = create_profile_draft(result)
    return {
        "success": True,
        "type_code": result.type_code,
        "character": characters.character_by_id(result.character_id),
        "tendency_scores": result.tendency_scores,
        "test_version": result.test_version,
        "profile": profile,
        "disclaimer": characters.disclaimer(),
    }


@router.post("/api/profile/validate")
def profile_validate(payload: dict[str, Any] = Body(...)):
    try:
        profile = validate_profile(payload.get("profile"))
    except ProfileError as e:
        status = 422
        message = "프로필이 없어요." if e.code == "PROFILE_NOT_FOUND" else "프로필 내용이 올바르지 않아요."
        return JSONResponse(status_code=status, content=error_body(e.code, message, {"reasons": e.reasons}))
    return {
        "success": True,
        "valid": True,
        "profile": profile.model_dump(exclude=set() if "personalization_enabled" in profile.model_fields_set else {"personalization_enabled"}),
        "character": characters.character_by_id(profile.character_id),
    }

@router.get("/api/profile/deep-questions")
def get_deep_questions():
    from service import relationship_profile

    return relationship_profile.questions()
