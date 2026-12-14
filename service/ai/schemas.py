"""서비스별 AI 응답 스키마.

검증용 모델(제약 포함)과 Gemini response_schema용 단순 모델을 나눈다.
SDK가 길이 제약을 스키마로 변환하지 못하는 경우를 피하기 위해서다.
"""
from typing import Annotated, Literal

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


class MessageDraft(BaseModel):
    audience: Literal["recipient", "self"]
    text: Line


class SituationChange(BaseModel):
    quote: Line
    effect: Line


class ConsultationDecision(BaseModel):
    option: Line
    evidence: Line
    condition: Line | None = None


class GeminiConsultationDecision(BaseModel):
    option: str
    evidence: str
    condition: str | None = None


class GeminiMessageDraft(BaseModel):
    audience: Literal["recipient", "self"]
    text: str


class GeminiSituationChange(BaseModel):
    quote: str
    effect: str


class ReadingAIResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: Title
    summary: Line
    cards: list[ReadingCardOut] = Field(min_length=1, max_length=3)
    connection: Interp | None = None
    synthesis: Para
    perspective: Line
    actions: list[Line] = Field(min_length=1, max_length=3)
    reflection_questions: list[Line] = Field(max_length=3)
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
    interpretation: str = Field(description="이 카드의 고유한 의미로 지금 살펴볼 선택 기준. 사용자에게 없던 과거 행동이나 감정을 부여하지 않는다.")


class GeminiPick(BaseModel):
    position: int
    activity_id: str
    reason: str


class GeminiReadingSchema(BaseModel):
    title: str
    summary: str = Field(description="고민 요약 대신 첫 문장에 직접 답한다. 연락이 허용된 문구 요청이면 따옴표 안에 실제 보낼 문장부터 쓴다.")
    cards: list[GeminiCardOut]
    connection: str | None = None
    synthesis: str = Field(description="사용자가 밝힌 행동과 아직 모르는 의도를 구분한다. 약속 회피만으로 거절 의도나 이유를 추정하지 않는다.")
    perspective: str
    actions: list[str]
    reflection_questions: list[str]
    conversation_examples: list[str] | None = Field(default=None, description="확인된 상황만 사용한다. 상대의 사정, 바쁨, 감정을 상상하지 않는다. 반복 회피라면 내 선택을 적은 나만의 메모로 쓴다.")
    message: str | None = None
    small_action: str | None = None
    date_theme: str | None = None
    course_id: str | None = None
    activity_picks: list[GeminiPick] | None = None
    conversation_topics: list[str] | None = None


class LoveReadingAIResult(ReadingAIResult):
    # 기존 리딩 필드는 읽되 짧은 상담에서 비어 있어도 된다.
    synthesis: Para | None = None
    perspective: Line | None = None
    actions: list[Line] = Field(default_factory=list, max_length=3)
    reflection_questions: list[Line] = Field(default_factory=list, max_length=3)
    draft: MessageDraft | None = None
    change: SituationChange | None = None
    focus_position: int | None = Field(default=None, strict=True)
    decision: ConsultationDecision | None = None


class GeminiLoveSchema(BaseModel):
    title: str
    summary: str
    cards: list[GeminiCardOut]
    connection: str | None = None
    actions: list[str] = Field(default_factory=list)
    reflection_questions: list[str] = Field(default_factory=list)
    draft: GeminiMessageDraft | None = None
    change: GeminiSituationChange | None = None
    focus_position: int | None = None
    decision: GeminiConsultationDecision | None = None


class GeminiLoveDraftSchema(GeminiLoveSchema):
    draft: GeminiMessageDraft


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


GEMINI_SCHEMAS["reading_love"] = GeminiLoveSchema
RESULT_MODELS["reading_love"] = LoveReadingAIResult
GEMINI_SCHEMAS["reading_date"] = GeminiDateSchema


class CardFocus(BaseModel):
    position: int
    card_id: str
    symbol_id: str | None = None


class ConversationAIResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    answer: Para
    draft: MessageDraft | None = None
    change: SituationChange | None = None
    decision: ConsultationDecision | None = None
    focus: dict | None = None
    suggest_card: bool = False
    action: Line | None = None
    question: Line | None = None
    card_insight: Interp | None = None


class GeminiConversationSchema(BaseModel):
    answer: str = Field(description="질문에 대한 직접 답변. 문구는 초안부터, 변화는 달라진 판단과 근거부터. 현재 사용자 진술로 확인할 수 없는 감정을 이전 리딩에서 가져오지 않는다. 그림 질문은 현재 카드에서 보이는 장면을 구체적으로 설명한다.")
    draft: GeminiMessageDraft | None = None
    change: GeminiSituationChange | None = None
    decision: GeminiConsultationDecision | None = None
    focus: CardFocus | None = Field(default=None, description="특정 그림을 설명하면 해당 공개 카드의 position, card_id와 설명한 motifs.symbol_id를 지정한다. 그림 설명이 없으면 null")
    suggest_card: bool = Field(default=False, description="새로운 관점이 필요하고 사용자가 원할 때만 추가 뽑기를 제안")
    action: str | None = None
    question: str | None = None
    card_insight: str | None = None


class GeminiConversationDraftSchema(GeminiConversationSchema):
    draft: GeminiMessageDraft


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
    clarification: str | None = Field(description=(
        "답에 따라 상담 방향이 달라질 때만 실제 행동에 대한 확인 질문 한 문장. "
        "누가 먼저 연락하는지만 들었다면 상대가 대화에 참여하는 방식을 묻는다. "
        "이미 답했거나 위로·문구·즉시 선택 요청 또는 마지막 턴이면 null."))
    reply: str = Field(description="사용자가 말한 구체적 사실에 대한 짧은 반응. 질문이나 감정 추측 없이 쓴다.")
    focus: str = Field(description="앞으로 카드로 살펴볼 관점. 호감이나 거절을 전제하지 않는다.")


class PreparationResult(BaseModel):
    clarification: Line | None
    reply: Line
    focus: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


RESULT_MODELS["prepare"] = PreparationResult
GEMINI_SCHEMAS["prepare"] = GeminiPreparation
