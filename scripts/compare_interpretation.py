"""해석 품질 비교(B/C/D) 수동 도구. --execute 없이는 외부 호출을 하지 않는다.

B: 기존 코드(--before 작업 트리)의 프롬프트 + 기존 입력
C: 현재 프롬프트 + 기존 입력
D: 현재 프롬프트 + 현재 카드 지식 입력
모델·온도·스키마는 세 조건이 같다. 재시도하지 않으며 실패도 1회로 센다.
누적 호출 상한은 기록 폴더 기준 6회. 키와 실제 사용자 정보는 기록하지 않는다.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 6
C = lambda p, i, o: {"position": p, "card_id": i, "orientation": o}
CASES = {
    "contact": {"schema_version": "1", "topic_id": "contact", "spread_id": "love_three",
                "situation": {"relationship_status": "썸", "emotion": "불안", "question": "먼저 연락을 계속해도 될까?",
                              "worry": "요즘 내가 먼저 연락하는 일이 많아서 지쳐요. 상대도 나를 생각하는지 모르겠어요."},
                "cards": [C(1, "card:major_17_the_star", "upright"), C(2, "card:major_18_the_moon", "reversed"), C(3, "card:major_13_death", "upright")]},
    "free": {"schema_version": "1", "topic_id": "free", "spread_id": "love_three",
             "situation": {"relationship_status": "연애 중", "emotion": "혼란", "question": "우리 관계에서 내가 할 수 있는 건 뭘까?",
                           "worry": "서로 당연하다고 생각하던 약속이 요즘 자꾸 어긋나요."},
             "cards": [C(1, "card:major_06_the_lovers", "reversed"), C(2, "card:major_16_the_tower", "upright"), C(3, "card:cups_02_two_of_cups", "upright")]},
}
# 각 코드 트리에서 서버와 같은 경로로 AI 입력(payload)과 시스템 프롬프트를 만든다. 외부 호출은 막는다.
DUMP = r"""
import json, sys
from service import reading
from service.ai.prompts import PROMPTS
captured = {}
def fake_run_ai(kind, payload, cards, candidates):
    captured["payload"] = payload
    from service.reading_content import compose_reading
    from service.ai.schemas import ReadingAIResult
    return reading.validate_ai(kind, ReadingAIResult.model_validate(compose_reading(kind, payload)), cards, candidates), "stub", None
reading.run_ai = fake_run_ai
req = json.loads(sys.stdin.read())
reading.handle("love", req, guest=True)
print(json.dumps({"payload": captured["payload"], "prompt": PROMPTS["reading_love"]}, ensure_ascii=False))
"""


def dump(code_root: Path, request: dict) -> dict:
    env = {**os.environ, "AI_MODE": "stub", "DISABLE_EXTERNAL_AI": "1", "PYTHONPATH": str(code_root), "PYTHONIOENCODING": "utf-8"}
    env.pop("GEMINI_API_KEY", None)
    out = subprocess.run([sys.executable, "-B", "-c", DUMP], cwd=code_root, env=env, input=json.dumps(request, ensure_ascii=False),
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


def inputs(condition: str, case: str, before: Path) -> dict:
    req = CASES[case]
    old, new = dump(before, req), dump(ROOT, req)
    payload = (old if condition in ("B", "C") else new)["payload"]
    prompt = (old if condition == "B" else new)["prompt"]
    return {"payload": payload, "prompt": prompt}

def record_dir() -> Path:
    folder = Path(subprocess.check_output(["git", "rev-parse", "--git-path", "info/interpretation-compare-2026-12-13"], cwd=ROOT, text=True, encoding="utf-8").strip())
    folder = folder if folder.is_absolute() else ROOT / folder
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def call(prompt: str, payload: dict) -> dict:
    from google import genai
    from google.genai import types
    sys.path.insert(0, str(ROOT))
    from service.ai.gemini_core import MODEL_NAME
    from service.ai.schemas import GEMINI_SCHEMAS
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                          http_options=types.HttpOptions(timeout=60000, retry_options=types.HttpRetryOptions(attempts=1)))
    started = time.monotonic()
    try:
        r = client.models.generate_content(
            model=MODEL_NAME, contents=json.dumps(payload, ensure_ascii=False),
            config=types.GenerateContentConfig(system_instruction=prompt, temperature=0.7, max_output_tokens=4096,
                                               response_mime_type="application/json", response_schema=GEMINI_SCHEMAS["reading_love"]))
        u = r.usage_metadata
        return {"ok": True, "model": MODEL_NAME, "seconds": round(time.monotonic() - started, 3), "text": r.text,
                "usage": {"input": getattr(u, "prompt_token_count", None), "output": getattr(u, "candidates_token_count", None),
                          "thinking": getattr(u, "thoughts_token_count", None), "total": getattr(u, "total_token_count", None)}}
    except Exception as e:  # 예외 본문에는 키가 없지만 요약만 남긴다
        return {"ok": False, "model": MODEL_NAME, "seconds": round(time.monotonic() - started, 3), "error": type(e).__name__ + ": " + str(e)[:300]}
    finally:
        client.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--condition", choices="BCD", required=True)
    ap.add_argument("--case", choices=sorted(CASES), required=True)
    ap.add_argument("--before", type=Path, required=True, help="기준 커밋(b2db0e3) 작업 트리 경로")
    ap.add_argument("--execute", action="store_true")
    a = ap.parse_args()
    data = inputs(a.condition, a.case, a.before)
    name = f"{a.case}_{a.condition}"
    if not a.execute:
        print(json.dumps({"case": name, "prompt_chars": len(data["prompt"]), "payload_chars": len(json.dumps(data["payload"], ensure_ascii=False)), "calls": 0}, ensure_ascii=False))
        return
    if not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("GEMINI_API_KEY가 없어 호출하지 않았습니다.")
    folder = record_dir()
    done = sorted(p.name for p in folder.glob("*.json"))
    if len(done) >= LIMIT or f"{name}.json" in done:
        raise SystemExit(f"상한 또는 중복으로 호출하지 않았습니다: {len(done)}/{LIMIT}")
    (folder / f"{name}.json").write_text(json.dumps({"reserved": True}), encoding="utf-8")  # 실패해도 1회로 센다
    result = call(data["prompt"], data["payload"])
    (folder / f"{name}.json").write_text(json.dumps({"case": a.case, "condition": a.condition, "request": CASES[a.case],
                                                     "payload": data["payload"], "result": result}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"case": name, "ok": result["ok"], "seconds": result["seconds"], "usage": result.get("usage"), "error": result.get("error")}, ensure_ascii=False))


if __name__ == "__main__":
    main()