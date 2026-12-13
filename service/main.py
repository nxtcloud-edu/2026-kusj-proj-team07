"""통합 FastAPI 앱.

기존 타로 API(tarot_api.py)의 경로와 요청/응답은 그대로 두고, 새 성향 분석 라우터와 웹 화면을 더한다.
기존 앱의 "/"(JSON 상태 안내)만 웹 화면에 양보한다. 실행:
    python -m uvicorn service.main:app --reload
"""
from pathlib import Path
import os

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, RedirectResponse

import tarot_api
from service.routers import live as live_router
from service.routers import profile as profile_router
from service.routers import services as services_router

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

app = FastAPI(title="Personalized Tarot Dating Service", version="0.1.0")


@app.middleware("http")
async def block_external_ai_in_offline_mode(request, call_next):
    if os.getenv("DISABLE_EXTERNAL_AI") == "1" and request.url.path.rstrip("/") == "/api/tarot/reading" and request.method == "POST":
        return JSONResponse(status_code=503, content={"detail": "로컬 검증 모드에서는 실제 AI 호출을 사용하지 않습니다."})
    return await call_next(request)

@app.get("/course", include_in_schema=False)
@app.get("/course/", include_in_schema=False)
@app.get("/course/index.html", include_in_schema=False)
def course_entry():
    return RedirectResponse("/?reading=date", status_code=307)


legacy = APIRouter()
for route in tarot_api.app.routes:
    if isinstance(route, APIRoute) and route.path != "/":
        legacy.routes.append(route)
app.include_router(legacy)
app.include_router(profile_router.router)
app.include_router(services_router.router)
app.include_router(live_router.router)

# 마지막에 마운트해야 위의 API 경로가 먼저 매칭된다.
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
