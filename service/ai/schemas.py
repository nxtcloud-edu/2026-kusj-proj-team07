"""서비스별 AI 응답 스키마.

검증용 모델(제약 포함)과 Gemini response_schema용 단순 모델을 나눈다.
SDK가 길이 제약을 스키마로 변환하지 못하는 경우를 피하기 위해서다.
"""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class CheerAIResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    message: Message
    small_action: Line


class AdviceAIResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    perspectives: list[Line] = Field(min_length=1, max_length=3)
    conversation_methods: list[Line] = Field(min_length=1, max_length=3)
    message: Message
    card_insight: Line | None = None


class GeminiCheerSchema(BaseModel):
    message: str
    small_action: str


class GeminiAdviceSchema(BaseModel):
    perspectives: list[str]
    conversation_methods: list[str]
    message: str
    card_insight: str | None = None


RESULT_MODELS = {"cheer": CheerAIResult, "advice_card": AdviceAIResult, "advice_nocard": AdviceAIResult}
GEMINI_SCHEMAS = {"cheer": GeminiCheerSchema, "advice_card": GeminiAdviceSchema, "advice_nocard": GeminiAdviceSchema}