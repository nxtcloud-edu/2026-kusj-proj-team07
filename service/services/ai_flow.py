"""AI 단계 실행: 성공하면 AI(또는 Stub) 결과, AI 호출 오류면 규칙 기반 대체 응답."""
from __future__ import annotations

from typing import Any, Callable

from service.ai.errors import AICallError
from service.ai.factory import build_ai_module
from service.ai.module import AIModule, AIRequest
from service.ai.prompts import PROMPTS
from service.ai.schemas import RESULT_MODELS
from service.services.common import error_payload

# 테스트는 이 값을 바꿔 ScriptedAIClient 등을 주입한다.
ai_module_factory: Callable[[], AIModule] = build_ai_module

FALLBACK_MESSAGE = "AI 결과를 받지 못해 기본 결과를 보여 드려요. 잠시 뒤 다시 시도할 수 있어요."


def generate(purpose: str, payload: dict[str, Any], compose: Callable[[dict, str], dict]) -> tuple[dict, str, dict | None]:
    """반환: (본문, ai_source, error). ai_source는 gemini | stub | fallback."""
    module = ai_module_factory()
    request = AIRequest(purpose=purpose, system_prompt=PROMPTS[purpose], payload=payload)
    try:
        result = module.call(request)
        return result.model_dump(), module.source, None
    except AICallError as e:
        basic = RESULT_MODELS[purpose].model_validate(compose(payload, "basic")).model_dump()
        return basic, "fallback", error_payload("AI_CALL_ERROR", FALLBACK_MESSAGE, e.details())