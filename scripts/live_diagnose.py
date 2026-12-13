"""Gemini Live 최소 연결 진단. LOVE ARCANA 기능과 독립적이다.

단계(앞 단계가 실패하면 멈춘다. 자동 재시도 없음):
  plan    : 외부 호출 없이 SDK 버전, 접속 주소, 키 설정 여부만 출력
  models  : v1beta 모델 목록(페이지 전체)에서 bidiGenerateContent 지원 모델 확인
  text    : 세션 1개 - 텍스트 입력 → 음성 출력·출력 자막 → 같은 세션에서 두 번째 턴
  audio   : 세션 1개 - 합성 한국어 음성(16kHz PCM) 입력, 수동 발화 구간 → 입력·출력 자막과 음성
  tools   : 세션 1개 - 함수 하나(highlight_symbol)를 호출하게 하고 응답을 돌려준다
키는 출력하지 않는다. 결과 요약은 표준 출력에만 쓴다.
"""
import argparse
import asyncio
import json
import os
import sys
import time
import wave
from pathlib import Path

MODEL = os.getenv("GEMINI_LIVE_MODEL") or "gemini-4-live"
API_VERSION = "v1beta"
SESSION_LIMIT = 60  # 진단 세션 하나의 최대 초


def client():
    from google import genai
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options={"api_version": API_VERSION})


def plan():
    import google.genai as g
    from google.genai import _api_client
    print(json.dumps({"sdk": g.__version__, "sdk_default_version": _api_client.GOOGLE_AI_API_DEFAULT_VERSION,
                      "used_version": API_VERSION, "model": MODEL, "key_set": bool(os.getenv("GEMINI_API_KEY")),
                      "vertex_env": bool(os.getenv("GOOGLE_GENAI_USE_VERTEXAI")),
                      "ws": f"wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.{API_VERSION}.GenerativeService.BidiGenerateContent"},
                     ensure_ascii=False))


def models():
    c = client()
    try:
        names, live = 0, []
        for m in c.models.list(config={"page_size": 100}):
            names += 1
            acts = getattr(m, "supported_actions", None) or []
            if "bidiGenerateContent" in acts:
                live.append(m.name)
        print(json.dumps({"listed": names, "bidi_models": live, "target_listed": any(n.endswith(MODEL) for n in live)}, ensure_ascii=False))
    finally:
        c.close()


async def collect(session, label, started):
    """한 턴의 응답을 모은다. 도구 호출이 오면 돌려준다."""
    from google.genai import types
    out = {"turn": label, "audio_bytes": 0, "in_text": "", "out_text": "", "tool_calls": [], "first_audio_s": None}
    async for ev in session.receive():
        if ev.tool_call and ev.tool_call.function_calls:
            res = []
            for fc in ev.tool_call.function_calls:
                out["tool_calls"].append({"name": fc.name, "args": dict(fc.args or {})})
                res.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": "ok"}))
            await session.send_tool_response(function_responses=res)
            out["tool_replied"] = True
            continue
        sc = ev.server_content
        if not sc:
            continue
        if sc.input_transcription:
            out["in_text"] += sc.input_transcription.text or ""
        if sc.output_transcription:
            out["out_text"] += sc.output_transcription.text or ""
        if sc.model_turn:
            for p in sc.model_turn.parts or []:
                if p.inline_data and p.inline_data.data:
                    if out["first_audio_s"] is None:
                        out["first_audio_s"] = round(time.monotonic() - started, 2)
                    out["audio_bytes"] += len(p.inline_data.data)
        if sc.turn_complete:
            if out.get("tool_replied") and not out["audio_bytes"]:
                continue  # 함수 응답 뒤 새 턴에서 말한다
            return out
    return out

def pcm16k(path):
    """합성 음성 WAV를 16kHz 모노 16비트 PCM으로 읽는다(이미 그 형식으로 만든 파일만 허용)."""
    with wave.open(str(path), "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2, "16kHz mono 16bit WAV가 필요해요"
        return w.readframes(w.getnframes())


async def run(step, wav=None):
    from google.genai import types
    c = client()
    report = {"step": step, "model": MODEL, "api_version": API_VERSION}
    started = time.monotonic()
    try:
        cfg = {"response_modalities": ["AUDIO"], "output_audio_transcription": {}}
        if step == "audio":
            cfg.update(input_audio_transcription={}, realtime_input_config={"automatic_activity_detection": {"disabled": True}})
        if step == "tools":
            cfg["tools"] = [{"function_declarations": [{"name": "highlight_symbol", "description": "화면의 그림 요소를 강조한다.",
                             "parameters": {"type": "OBJECT", "properties": {"position": {"type": "INTEGER"}, "symbol_id": {"type": "STRING"}},
                                            "required": ["position", "symbol_id"]}}]}]
        async def body():
            async with c.aio.live.connect(model=MODEL, config=cfg) as s:
                report["connected_s"] = round(time.monotonic() - started, 2)
                turns = []
                if step == "text":
                    await s.send_realtime_input(text="한국어로 한 문장만 인사해 줘.")
                    turns.append(await collect(s, 1, time.monotonic()))
                    await s.send_realtime_input(text="방금 뭐라고 했는지 더 짧게 다시 말해 줘.")
                    turns.append(await collect(s, 2, time.monotonic()))
                elif step == "audio":
                    data = pcm16k(wav)
                    await s.send_realtime_input(activity_start=types.ActivityStart())
                    for i in range(0, len(data), 3200):  # 0.1초 단위
                        await s.send_realtime_input(audio=types.Blob(data=data[i:i + 3200], mime_type="audio/pcm;rate=16000"))
                    await s.send_realtime_input(activity_end=types.ActivityEnd())
                    turns.append(await collect(s, 1, time.monotonic()))
                else:
                    await s.send_realtime_input(text="별 카드의 두 물병을 설명하려고 해. 먼저 highlight_symbol 함수를 position 1, symbol_id jugs로 호출한 뒤 한 문장으로 말해 줘.")
                    turns.append(await collect(s, 1, time.monotonic()))
                report["turns"] = turns
        await asyncio.wait_for(body(), SESSION_LIMIT)
        report["ok"] = all(t["audio_bytes"] > 0 for t in report["turns"])
    except Exception as e:
        report.update(ok=False, error=type(e).__name__, detail=str(e)[:300])
        for attr in ("code", "reason", "rcvd"):
            v = getattr(e, attr, None)
            if v is not None:
                report[attr] = str(v)[:200]
    finally:
        report["seconds"] = round(time.monotonic() - started, 2)
        await c.aio.aclose()
        c.close()
    print(json.dumps(report, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("step", choices=["plan", "models", "text", "audio", "tools"])
    ap.add_argument("--wav", type=Path)
    ap.add_argument("--execute", action="store_true", help="plan 이외 단계는 이 옵션이 있어야 외부 호출을 한다")
    a = ap.parse_args()
    if a.step == "plan":
        return plan()
    if not a.execute:
        raise SystemExit("외부 호출 단계입니다. 승인 후 --execute를 붙여 실행하세요.")
    if not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("GEMINI_API_KEY가 없어 호출하지 않았습니다.")
    if a.step == "models":
        return models()
    asyncio.run(run(a.step, a.wav))


if __name__ == "__main__":
    main()