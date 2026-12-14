r"""브라우저(헤드리스 Chrome/Edge)에서 ProfileStore 점검과 전체 사용자 흐름 점검을 실행한다.

pytest 수집 대상이 아니다(test_*.py 아님). 로컬 서버만 쓰며 Gemini, AWS, 외부 네트워크를 쓰지 않는다.
    .venv\Scripts\python.exe tests\js\run_browser_checks.py
"""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

# 별도 프로세스로 실행해도 .env의 실제 키를 사용하지 못하게 한다.
os.environ["DISABLE_EXTERNAL_AI"] = "1"
os.environ["KAKAO_REST_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
# 새 서비스는 외부 AI 없이 Stub 모드로 점검한다.
os.environ["AI_MODE"] = "stub"
from google import genai


def blocked_ai(*args, **kwargs):
    raise AssertionError("브라우저 검사에서 실제 Gemini 호출은 금지됩니다.")


genai.Client = blocked_ai

from service.main import app as service_app  # noqa: E402

from service import place_search


def fake_local(params, timeout):
    if "radius" not in params:
        return [dict(id="1",x="127",y="37",place_name="가상역")]
    return [dict(id=str(i),x=str(127+i/1000),y="37",place_name=f"가상커피{i}",category_name="카페",address_name="가상길")
            for i in (2,3)]


place_search._lookup = fake_local
def offline_walk(points, timeout):
    raise ValueError("offline")
place_search._walk = offline_walk
os.environ["KAKAO_JS_KEY"]=""
os.environ["KAKAO_REST_API_KEY"]="browser-fake-only"
import socket


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT = _free_port()
REPORTS: dict[str, dict] = {}

outer = FastAPI()


@outer.post("/__report__/{name}")
async def report(name: str, request: Request):
    REPORTS[name] = await request.json()
    return {"ok": True}


outer.mount("/__tests__", StaticFiles(directory=ROOT / "tests" / "js"), name="tests")
outer.mount("/", service_app)

BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


def find_browser() -> str:
    for b in BROWSERS:
        if Path(b).exists():
            return b
    found = shutil.which("chrome") or shutil.which("msedge")
    if not found:
        raise SystemExit("헤드리스로 실행할 Chrome 또는 Edge를 찾지 못했어요.")
    return found


def run_page(browser: str, name: str, page: str, timeout: float = 90) -> dict:
    REPORTS.pop(name, None)
    profile_dir = tempfile.mkdtemp(prefix="tarot-browser-")
    proc = subprocess.Popen(
        [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
         f"--user-data-dir={profile_dir}", f"http://127.0.0.1:{PORT}/__tests__/{page}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        end = time.time() + timeout
        while time.time() < end and name not in REPORTS:
            time.sleep(0.3)
    finally:
        # 화면 보고와 프로세스 종료를 별도로 기록한다. 종료 전 프로필은 지우지 않는다.
        stopped = False
        try:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=15)
            stopped = True
        except (subprocess.TimeoutExpired, OSError) as exc:
            print(name, "브라우저 종료 확인 실패", proc.pid, type(exc).__name__, flush=True)
        if stopped:
            shutil.rmtree(profile_dir, ignore_errors=True)
    result = REPORTS.get(name, {"name": name, "ok": False, "failures": ["보고를 받지 못했어요(시간 초과)"]})
    return {**result, "stopped": stopped, "page": page,
            "pending": None if stopped else (proc, profile_dir)}


def main() -> int:
    config = uvicorn.Config(outer, host="127.0.0.1", port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    def serve():
        if sys.platform == "win32":
            # 테스트 프로세스 종료 시 Proactor의 socket.shutdown 재호출을 피한다.
            with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                runner.run(server.serve())
        else:
            server.run()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    end = time.time() + 20
    while not server.started:
        if not thread.is_alive() or time.time() > end:
            print("서버를 시작하지 못했어요.")
            return 2
        time.sleep(0.1)
    browser = find_browser()
    results = [
        run_page(browser, "dateboard", "date_board.html"),
        run_page(browser, "return_note", "return_note.html"),
        run_page(browser, "reader", "reader.html", timeout=90),
        run_page(browser, "atlas", "atlas.html"),
        run_page(browser, "profile_store", "profile_store.test.html"),
        run_page(browser, "axis_note", "axis_note.test.html"),
        run_page(browser, "personalization", "personalization.test.html"),
        run_page(browser, "toggle_off", "toggle_off.test.html", timeout=240),
        run_page(browser, "phase2_ui", "phase2_ui.test.html", timeout=240),
        run_page(browser, "e2e", "e2e.html"),
        run_page(browser, "services", "e2e_services.html", timeout=240),
        run_page(browser, "services", "e2e_services.html?desktop", timeout=240),
        run_page(browser, "guest", "e2e_guest.html", timeout=180),
    ]
    server.should_exit = True
    thread.join(timeout=5)
    # Windows에서 Chrome의 종료 신호가 첫 대기 이후 도착하는 경우가 있다.
    # 같은 프로세스 핸들로만 다시 확인한다. 살아 있으면 실패를 유지한다.
    for r in results:
        if r["pending"]:
            proc, folder = r["pending"]
            try:
                proc.wait(timeout=10)
            except (subprocess.TimeoutExpired, OSError):
                pass
            else:
                r["stopped"] = True
                shutil.rmtree(folder, ignore_errors=True)
                print(r["page"], "지연 종료 확인", proc.pid)
        print(("통과" if r["ok"] else "실패"), r["page"], "종료", r["stopped"], json.dumps(r["failures"], ensure_ascii=False))
    return 0 if all(r["ok"] and r["stopped"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
