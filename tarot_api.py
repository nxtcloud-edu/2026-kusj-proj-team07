from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from google.genai import errors
from service.ai.errors import AICallError

from tarot_ai import generate_tarot_reading, TarotResult
from tarot_cards import TAROT_CARDS, normalize_card


app = FastAPI(
    title="AI Tarot API",
    description="Team 07 Gemini 타로카드 해석 API",
    version="1.1.0"
)

course_frontend_dir = Path(__file__).with_name("course-recommendation") / "frontend"
if course_frontend_dir.is_dir():
    app.mount(
        "/course",
        StaticFiles(directory=course_frontend_dir, html=True),
        name="course-frontend"
    )


# 타로카드 입력 데이터
class TarotCard(BaseModel):

    name: str = Field(
        min_length=1,
        max_length=100
    )

    direction: Literal["정방향", "역방향"]

    @field_validator("name")
    @classmethod
    def validate_card_name(cls, value):
        return normalize_card(value)


# 사용자 요청 데이터
class TarotRequest(BaseModel):

    cards: list[TarotCard] = Field(
        min_length=1,
        max_length=10
    )

    category: str = Field(
        default="종합운",
        max_length=30
    )

    question: str = Field(
        default="오늘의 운세가 궁금합니다.",
        max_length=1000
    )

    @field_validator("cards")
    @classmethod
    def validate_duplicate_cards(cls, cards):

        names = [card.name for card in cards]

        if len(names) != len(set(names)):
            raise ValueError(
                "동일한 카드를 중복 선택할 수 없습니다."
            )

        return cards


# 서버 기본 정보
@app.get("/")
def home():

    return {
        "service": "Team 07 AI Tarot API",
        "status": "running",
        "version": "1.1.0"
    }


# 서버 상태 확인
@app.get("/health")
def health_check():

    return {
        "status": "ok"
    }


# 전체 타로카드 목록
@app.get("/api/tarot/cards")
def get_tarot_cards():

    return {
        "total": len(TAROT_CARDS),
        "cards": TAROT_CARDS
    }


# AI 타로 해석
@app.post(
    "/api/tarot/reading",
    response_model=TarotResult
)
def tarot_reading(request: TarotRequest):

    try:

        result = generate_tarot_reading(
            cards=[
                card.model_dump()
                for card in request.cards
            ],
            category=request.category,
            question=request.question
        )

        return result

    except AICallError as e:
        unavailable = e.kind in ("TIMEOUT", "RATE_LIMITED") or e.status in (429, 500, 503)
        if e.reason in ("DISABLE_EXTERNAL_AI", "UNKNOWN_MODE", "NO_API_KEY", "BLOCKED"):
            unavailable = True
        raise HTTPException(status_code=503 if unavailable else 502,
                            detail="타로 해석을 지금 이용할 수 없어요.") from None

    except errors.APIError as e:

        if e.code in [429, 500, 503]:

            raise HTTPException(
                status_code=503,
                detail="AI 서비스가 혼잡합니다. 다시 시도해 주세요."
            )

        raise HTTPException(
            status_code=502,
            detail="Gemini API 호출에 실패했습니다."
        )

    except Exception:

        raise HTTPException(
            status_code=500,
            detail="타로 해석 생성에 실패했습니다."
        )


# 테스트용 웹페이지
@app.get("/demo", include_in_schema=False)
def tarot_demo():

    return FileResponse(
        Path(__file__).with_name("tarot_demo.html"),
        media_type="text/html"
    )
