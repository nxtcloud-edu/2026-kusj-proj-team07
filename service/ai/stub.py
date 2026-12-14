"""외부 AI 없이 동작하는 클라이언트.

- StubAIClient: 시연용. 규칙 기반 문장으로 AI 응답 형식을 만든다. 실제 AI 생성 결과가 아니다.
- BlockedAIClient: 차단 모드. 항상 AI 호출 실패로 처리되어 서비스가 대체 응답을 낸다.
- ScriptedAIClient: 테스트용. 정해진 순서로 응답, 오류, 지연을 돌려준다.
"""
from __future__ import annotations

from typing import Any, Callable

from service.ai.errors import AICallError
from service.ai.module import AIRequest
from service.content import compose_advice, compose_cheer


class StubAIClient:
    source = "stub"

    def __init__(self) -> None:
        self.calls: list[AIRequest] = []

    def generate(self, request: AIRequest, timeout_s: float) -> dict[str, Any]:
        self.calls.append(request)
        if request.purpose == "legacy_tarot":
            cards = request.payload["cards"]
            names = ", ".join(f"{c['name']}({c['direction']})" for c in cards)
            return {"title": "체험용 타로 · 기본 안내", "keywords": ["관찰", "선택", "성찰"],
                    "card_meaning": names, "interpretation": "외부 AI 없이 선택한 카드를 보여 드려요.",
                    "message": "카드는 상대의 마음을 확정하지 않아요.",
                    "advice": "실제로 있었던 일과 내가 기대하는 점을 한 가지씩 나누어 적어 보세요."}
        if request.purpose == "prepare":
            from service.pre_reading import preview
            return preview(request.payload)
        if request.purpose == "conversation":
            from service.conversation import basic_reply
            return basic_reply(request.payload)
        if request.purpose == "cheer":
            return compose_cheer(request.payload, "full")
        if request.purpose.startswith("reading_"):
            from service.reading_content import compose_reading

            return compose_reading(request.purpose.removeprefix("reading_"), request.payload, "full")
        return compose_advice(request.payload, "full")


class BlockedAIClient:
    source = "blocked"

    def __init__(self, reason: str = "BLOCKED") -> None:
        self.reason = reason
        self.calls: list[AIRequest] = []

    def generate(self, request: AIRequest, timeout_s: float) -> dict[str, Any]:
        self.calls.append(request)
        raise AICallError("UPSTREAM", reason=self.reason)


class ScriptedAIClient:
    """script 항목: dict(응답), AICallError(오류), 또는 (request, timeout)을 받는 callable."""

    source = "stub"

    def __init__(self, script: list[Any], on_call: Callable[[float], None] | None = None) -> None:
        self.script = list(script)
        self.calls: list[AIRequest] = []
        self.timeouts: list[float] = []
        self.on_call = on_call

    def generate(self, request: AIRequest, timeout_s: float) -> dict[str, Any]:
        self.calls.append(request)
        self.timeouts.append(timeout_s)
        if self.on_call:
            self.on_call(timeout_s)
        step = self.script.pop(0) if self.script else AICallError("EMPTY")
        if isinstance(step, Exception):
            raise step
        if callable(step):
            return step(request, timeout_s)
        return step
