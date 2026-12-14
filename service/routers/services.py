"""개인화 서비스 엔드포인트. 요청은 프로필 스냅샷을 포함하며 서버는 아무것도 저장하지 않는다."""
import asyncio
import json
from typing import Any

from fastapi import APIRouter, Body, Header
from fastapi.responses import JSONResponse, StreamingResponse
from service.ai.stream import publish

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
    return {**factory.status(), "voice_live": False}


@router.get("/api/service/options")
def get_service_options():
    from service.place_search import enabled, WALKS
    return {**service_options(), "map_enabled": enabled(), "walk_guides": list(WALKS)}


@router.get("/api/date/map-config")
def map_config():
    import os
    import re
    key = os.getenv("KAKAO_JS_KEY", "").strip()
    # 로컬 개발에서 JavaScript 키 추가 후 서버를 다시 시작하지 않아도 된다.
    rest = os.getenv("KAKAO_REST_API_KEY", "").strip()
    if "KAKAO_JS_KEY" not in os.environ:
        from dotenv import dotenv_values
        from pathlib import Path
        env = dotenv_values(Path(__file__).resolve().parents[2]/".env",interpolate=False)
        key = (env.get("KAKAO_JS_KEY") or "").strip()
        if key == (env.get("KAKAO_REST_API_KEY") or "").strip():
            key = ""
    return _respond((200, {"js_key":key if key != rest and re.fullmatch("[a-zA-Z0-9]{32}",key) else None}))


@router.get("/api/cards")
def get_cards():
    from service.card_images import attribution

    return {"total": 78, "illustrated": list(cards.knowledge()), "cards": cards.card_list(), "themes": cards.meanings()["themes"], "note": cards.meanings()["note"],
            "image_attribution": attribution()}


@router.post("/api/service/cheer")
def service_cheer(payload: Any = Body(...)):
    return _respond(cheer.handle(payload))

@router.post("/api/service/advice")
def service_advice(payload: Any = Body(...)):
    return _respond(advice.handle(payload))


@router.post("/api/date/preview")
def preview_date(payload: Any = Body(...)):
    return _respond(date.preview(payload))


@router.post("/api/service/date")
def service_date(payload: Any = Body(...)):
    return _respond(date.handle(payload))


@router.get("/api/atlas/{card_id}")
def atlas_entry(card_id: str):
    if card_id not in cards.id_to_name():
        return JSONResponse(status_code=404, content={"detail":"카드를 찾을 수 없어요."})
    entry = cards.knowledge().get(card_id, {})
    return {**entry, "symbols": cards.verified_symbols(card_id),
            "upright": entry.get("upright") or cards.card_info(card_id,"upright")["meaning"],
            "reversed": entry.get("reversed") or cards.card_info(card_id,"reversed")["meaning"]}


@router.get("/api/cards/{card_id}")
def get_card(card_id: str, orientation: str = "upright"):
    """선택한 카드 한 장의 공개 정보. 해석 요청에도 같은 card_id와 orientation을 쓴다."""
    if card_id not in cards.id_to_name() or orientation not in cards.ORIENTATION_KO:
        return JSONResponse(status_code=404, content={"detail": "카드를 찾을 수 없어요."})
    return cards.card_info(card_id, orientation)

@router.get("/api/spreads")
def get_spreads():
    from service import reading

    return reading.spreads()


def _dialogue(handler, payload, accept):
    if "application/x-ndjson" not in accept or factory.resolve_mode()[0] != "gemini":
        return _respond(handler(payload))

    async def events():
        queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def send(event):
            loop.call_soon_threadsafe(queue.put_nowait, event)

        def run():
            scope = publish.set(lambda delta: send({"event": "text", "delta": delta}))
            try:
                status, body = handler(payload)
                send({"event": "final", "status": status, "body": body})
            except Exception:
                send({"event": "error"})
            finally:
                publish.reset(scope)

        task = asyncio.create_task(asyncio.to_thread(run))
        try:
            while True:
                event = await queue.get()
                yield json.dumps(event, ensure_ascii=False) + "\n"
                if event["event"] != "text":
                    break
        finally:
            task.cancel()

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/api/reading/prepare")
def prepare_reading(payload: Any = Body(...), accept: str = Header("")):
    from service import pre_reading
    return _dialogue(pre_reading.handle, payload, accept)


@router.post("/api/reading/continue")
def continue_reading(payload: Any = Body(...), accept: str = Header("")):
    from service import conversation
    return _dialogue(conversation.handle, payload, accept)


@router.post("/api/reading/{kind}")
def post_reading(kind: str, payload: Any = Body(...)):
    from service import reading

    return _respond(reading.handle(kind, payload))


@router.get("/api/reading/topics")
def get_reading_topics():
    from service.reading_topics import TOPICS
    return {"topics": TOPICS}


@router.post("/api/reading/guest/{kind}")
def post_guest_reading(kind: str, payload: Any = Body(...)):
    from service import reading
    return _respond(reading.handle(kind, payload, guest=True))
