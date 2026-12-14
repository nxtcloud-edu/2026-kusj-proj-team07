"""AI_Module: 재시도와 전체 대기 한도를 단독으로 소유한다.

- 클라이언트(Gemini 코어, Stub, 차단)는 재시도하지 않는다.
- 총 대기 시간(max_ai_wait_s)에는 각 호출, 재시도, 백오프 sleep이 모두 포함된다.
- TIMEOUT과 500/503 UPSTREAM만 재시도하며 429(RATE_LIMITED)는 재시도하지 않는다.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from pydantic import BaseModel, ValidationError

from service.ai.errors import AICallError
from service.ai.schemas import RESULT_MODELS
from service.ai.stream import publish
from service.config import Settings


@dataclass(frozen=True)
class AIRequest:
    purpose: str            # cheer | advice_card | advice_nocard
    system_prompt: str
    payload: dict[str, Any]  # 서비스별 허용 목록 필드만 담는다

    @property
    def response_model(self) -> type[BaseModel]:
        return RESULT_MODELS[self.purpose]


class AIClient(Protocol):
    source: str  # gemini | stub | blocked

    def generate(self, request: AIRequest, timeout_s: float) -> dict[str, Any]: ...


@dataclass(frozen=True)
class AIConfig:
    max_ai_wait_s: float = 30
    attempt_timeout_s: float = 12
    min_attempt_s: float = 8
    max_attempts: int = 2
    backoff_s: float = 2

    @classmethod
    def from_settings(cls, s: Settings) -> "AIConfig":
        return cls(s.ai_max_ai_wait_s, s.ai_attempt_timeout_s, s.ai_min_attempt_s, max(1, s.ai_max_attempts), s.ai_backoff_s)


@dataclass
class CallRecord:
    attempts: int = 0
    timeouts: list[float] = field(default_factory=list)
    slept: float = 0.0


class AIModule:
    def __init__(self, client: AIClient, config: AIConfig | None = None,
                 clock: Callable[[], float] = time.monotonic, sleeper: Callable[[float], None] = time.sleep):
        self.client = client
        self.config = config or AIConfig()
        self.clock = clock
        self.sleeper = sleeper
        self.last = CallRecord()

    @property
    def source(self) -> str:
        return self.client.source

    def call(self, request: AIRequest) -> BaseModel:
        cfg = self.config
        record = self.last = CallRecord()
        deadline = self.clock() + cfg.max_ai_wait_s
        while True:
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise AICallError("TIMEOUT", reason="MAX_AI_WAIT")
            timeout = min(cfg.attempt_timeout_s, remaining)
            record.attempts += 1
            record.timeouts.append(timeout)
            try:
                result = self._attempt(request, timeout)
                if self.clock() > deadline:
                    raise AICallError("TIMEOUT", reason="MAX_AI_WAIT")
                return result
            except AICallError as e:
                error = e
            if publish.get() or request.purpose=="reading_date" or record.attempts >= cfg.max_attempts or not error.retryable:
                raise error
            backoff = cfg.backoff_s
            if deadline - self.clock() < backoff + cfg.min_attempt_s:
                raise error
            self.sleeper(backoff)
            record.slept += backoff

    def _attempt(self, request: AIRequest, timeout: float) -> BaseModel:
        try:
            raw = self.client.generate(request, timeout)
        except AICallError:
            raise
        except TimeoutError:
            raise AICallError("TIMEOUT") from None
        except Exception:
            raise AICallError("UPSTREAM", reason="UNEXPECTED") from None
        if not raw:
            raise AICallError("EMPTY")
        try:
            return request.response_model.model_validate(raw)
        except ValidationError:
            raise AICallError("INVALID_RESPONSE") from None