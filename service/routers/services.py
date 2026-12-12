"""개인화 서비스 엔드포인트. 요청은 프로필 스냅샷을 포함하며 서버는 아무것도 저장하지 않는다."""
from typing import Any

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

from service import cards
from service.ai import factory
from service.content import service_options
from service.services import advice, cheer, date

router = APIRouter()


def _respond(result: tuple[int, dict]) -> JSONResponse:
    status, body = result
    return JSONResponse(status_code=status, content=body, headers={"Cache-Control": "no-store"})


@router.get("/api/service/status")
def service_status():
    return factory.status()


@router.get("/api/service/options")
def get_service_options():
    return service_options()


@router.get("/api/cards")
def get_cards():
    return {"total": 78, "cards": cards.card_list(), "themes": cards.meanings()["themes"], "note": cards.meanings()["note"]}


@router.post("/api/service/cheer")
def service_cheer(payload: Any = Body(...)):
    return _respond(cheer.handle(payload))

@router.post("/api/service/advice")
def service_advice(payload: Any = Body(...)):
    return _respond(advice.handle(payload))


@router.post("/api/service/date")
def service_date(payload: Any = Body(...)):
    return _respond(date.handle(payload))
