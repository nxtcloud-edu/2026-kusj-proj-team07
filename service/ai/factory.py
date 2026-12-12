"""실행 모드 선택. 매 요청마다 환경변수를 읽는다.

AI_MODE
- stub (기본): 외부 AI 없이 규칙 기반 Stub 응답. 결과에 ai_source="stub"으로 표시한다.
- blocked: 외부 AI 호출 금지. AI 단계는 항상 실패로 처리되어 대체 응답(ai_source="fallback")을 낸다.
- gemini: 실제 Gemini 호출. DISABLE_EXTERNAL_AI=1이거나 GEMINI_API_KEY가 없으면 blocked로 낮춘다.
"""
from __future__ import annotations

import os

from service.ai.module import AIConfig, AIModule
from service.ai.stub import BlockedAIClient, StubAIClient
from service.config import load_settings

MODES = ("stub", "blocked", "gemini")

MODE_LABELS = {
    "stub": "시연 모드(Stub): 외부 AI를 쓰지 않고 규칙 기반으로 만든 결과예요. 실제 AI가 생성한 결과가 아니에요.",
    "blocked": "차단 모드: 외부 AI를 호출하지 않아요. AI가 필요한 결과는 기본 결과로 보여 드려요.",
    "gemini": "AI 모드: 입력 내용이 응답 생성을 위해 외부 AI(Gemini)로 전송돼요.",
}


def resolve_mode() -> tuple[str, str | None]:
    requested = (os.getenv("AI_MODE") or "stub").strip().lower()
    if requested not in MODES:
        return "blocked", "UNKNOWN_MODE"
    if requested == "gemini":
        if os.getenv("DISABLE_EXTERNAL_AI") == "1":
            return "blocked", "DISABLE_EXTERNAL_AI"
        if not os.getenv("GEMINI_API_KEY"):
            return "blocked", "NO_API_KEY"
    return requested, None


def build_ai_module() -> AIModule:
    mode, reason = resolve_mode()
    config = AIConfig.from_settings(load_settings())
    if mode == "stub":
        return AIModule(StubAIClient(), config)
    if mode == "gemini":
        from service.ai.gemini_core import GeminiClient

        return AIModule(GeminiClient(os.environ["GEMINI_API_KEY"]), config)
    return AIModule(BlockedAIClient(reason or "BLOCKED"), config)


def status() -> dict:
    mode, reason = resolve_mode()
    return {"ai_mode": mode, "reason": reason, "label": MODE_LABELS[mode], "external_ai": mode == "gemini"}