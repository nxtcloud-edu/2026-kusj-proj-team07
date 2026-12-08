
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from google.genai import errors

from tarot_ai import generate_tarot_reading, TarotResult


app = FastAPI(
    title="AI Tarot API",
    description="Team 07 Gemini 타로카드 해석 API",
    version="1.0.0"
)


class TarotCard(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    direction: Literal["정방향", "역방향"]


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


@app.get("/")
def home():
    return {
        "service": "Team 07 AI Tarot API",
        "status": "running",
        "version": "1.0.0"
    }


@app.get("/health")
def health_check():
    return {"status": "ok"}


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

    except errors.APIError as e:

        if e.code in [429, 500, 503]:
            raise HTTPException(
                status_code=503,
                detail="AI 서비스가 혼잡합니다."
            )

        raise HTTPException(
            status_code=502,
            detail="Gemini API 호출에 실패했습니다."
        )

    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="입력값 또는 AI 설정을 확인해 주세요."
        )

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="타로 해석 생성에 실패했습니다."
        )

from pathlib import Path
from fastapi.responses import FileResponse


@app.get("/demo", include_in_schema=False)
def tarot_demo():
    return FileResponse(
        Path(__file__).with_name("tarot_demo.html"),
        media_type="text/html"
    )