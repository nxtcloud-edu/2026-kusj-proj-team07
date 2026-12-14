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

# ---------- 타로 리딩(사랑과 관계, 마음의 위로, 우리의 데이트) ----------
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Para = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
Interp = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


class ReadingCardOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    position: int
    card_id: str
    symbol_id: str | None = None
    symbol: Line
    interpretation: Interp


class ActivityPick(BaseModel):
    model_config = ConfigDict(extra="ignore")
    position: int
    activity_id: str
    reason: Line


class PlanStep(BaseModel):
    activity_id: str
    keyword: str
    stay_min: int = Field(strict=True)
    cost_krw: int = Field(strict=True)
    mission: Line


class ReadingAIResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: Title
    summary: Line
    cards: list[ReadingCardOut] = Field(min_length=1, max_length=3)
    connection: Interp | None = None
    synthesis: Para
    perspective: Line
    actions: list[Line] = Field(min_length=1, max_length=3)
    reflection_questions: list[Line] = Field(min_length=1, max_length=3)
    conversation_examples: list[Line] | None = Field(default=None, max_length=3)
    message: Message | None = None
    small_action: Line | None = None
    plan: list[PlanStep] | None = Field(default=None,min_length=1,max_length=3)
    date_theme: Title | None = None
    course_id: str | None = None
    activity_picks: list[ActivityPick] | None = Field(default=None, max_length=3)
    conversation_topics: list[Line] | None = Field(default=None, max_length=3)


class GeminiCardOut(BaseModel):
    position: int
    card_id: str
    symbol_id: str | None = None
    symbol: str
    interpretation: str


class GeminiPick(BaseModel):
    position: int
    activity_id: str
    reason: str


class GeminiReadingSchema(BaseModel):
    title: str
    summary: str
    cards: list[GeminiCardOut]
    connection: str | None = None
    synthesis: str
    perspective: str
    actions: list[str]
    reflection_questions: list[str]
    conversation_examples: list[str] | None = None
    message: str | None = None
    small_action: str | None = None
    date_theme: str | None = None
    course_id: str | None = None
    activity_picks: list[GeminiPick] | None = None
    conversation_topics: list[str] | None = None


class GeminiPlanStep(BaseModel):
    activity_id: str
    keyword: str
    stay_min: int
    cost_krw: int
    mission: str


class GeminiDateSchema(GeminiReadingSchema):
    plan: list[GeminiPlanStep] | None = None


for _k in ("reading_love", "reading_comfort", "reading_date"):
    RESULT_MODELS[_k] = ReadingAIResult
    GEMINI_SCHEMAS[_k] = GeminiReadingSchema


GEMINI_SCHEMAS["reading_date"] = GeminiDateSchema


class ConversationAIResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    answer: Para
    action: Line | None = None
    question: Line | None = None
    card_insight: Interp | None = None


class GeminiConversationSchema(BaseModel):
    answer: str
    action: str | None = None
    question: str | None = None
    card_insight: str | None = None


RESULT_MODELS["conversation"] = ConversationAIResult
GEMINI_SCHEMAS["conversation"] = GeminiConversationSchema


class TarotResult(BaseModel):
    title: str
    keywords: list[str]
    card_meaning: str
    interpretation: str
    message: str
    advice: str


RESULT_MODELS["legacy_tarot"] = TarotResult
GEMINI_SCHEMAS["legacy_tarot"] = TarotResult


class GeminiPreparation(BaseModel):
    reply: str
    focus: str
    ready: bool


class PreparationResult(BaseModel):
    reply: Line
    focus: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    ready: bool = Field(strict=True)


RESULT_MODELS["prepare"] = PreparationResult
GEMINI_SCHEMAS["prepare"] = GeminiPreparation
