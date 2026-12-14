"""로컬 서버(실제 Gemini 모드)를 거치는 Live 통합 시험. 가상 고민과 합성 음성만 쓴다.

1) /api/reading/guest/love 로 실제 Gemini 첫 리딩 1회
2) /api/reading/live 한 소켓에서 합성 음성 3턴: 상징 질문 → '이해가 안 돼요' → 두 번째 카드로 이동
자동 재시도 없음. 키는 서버 환경에만 있고 이 스크립트는 읽지 않는다.
"""
import argparse
import asyncio
import json
import time
import urllib.request
import wave

C = lambda p, i, o: {"position": p, "card_id": i, "orientation": o}
REQUEST = {"schema_version": "1", "topic_id": "contact", "spread_id": "love_three",
           "situation": {"relationship_status": "썸", "emotion": "불안", "question": "먼저 연락을 계속해도 될까?",
                         "worry": "요즘 내가 먼저 연락하는 일이 많아서 지쳐요."},
           "cards": [C(1, "card:major_17_the_star", "upright"), C(2, "card:major_18_the_moon", "reversed"), C(3, "card:major_13_death", "upright")]}


def pcm(path):
    with wave.open(path, "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2
        return w.readframes(w.getnframes())


async def turn(ws, audio):
    t = time.monotonic()
    ready = json.loads(await ws.recv())
    if ready.get("event") != "ready":
        return {"error": ready.get("event")}
    for i in range(0, len(audio), 3200):
        await ws.send(audio[i:i + 3200])
    await ws.send("end")
    got = 0
    while True:
        msg = await asyncio.wait_for(ws.recv(), 60)
        if isinstance(msg, bytes):
            got = len(msg)
            continue
        data = json.loads(msg)
        if data.get("event") == "result":
            r = data["result"]
            return {"seconds": round(time.monotonic() - t, 2), "audio_bytes": got, "heard": r.get("message"),
                    "answer": (r.get("reply") or {}).get("answer"), "focus": r.get("focus"), "source": r.get("ai_source"),
                    "remaining_turns": r.get("remaining_turns")}
        return {"error": data.get("event")}


async def main(base, wavs):
    import websockets
    req = urllib.request.Request(base + "/api/reading/guest/love", data=json.dumps(REQUEST).encode(), headers={"Content-Type": "application/json"})
    body = json.load(urllib.request.urlopen(req, timeout=90))
    err = body.get("error") or {}
    report = {"reading_source": body.get("ai_source"), "reading_error": err.get("code"), "reading_error_details": err.get("details")}
    cards = body["reading"]["cards"]
    report["reading_cards"] = [{"position": c["position"], "symbol_id": c.get("symbol_id"), "interpretation": c["interpretation"]} for c in cards]
    if body.get("ai_source") not in ("gemini", "fallback"):
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return
    host = base.split("//", 1)[1]
    first = {"consent": True, "conversation_token": body["conversation_token"], "guide": {"position": 1, "symbol_id": cards[0].get("symbol_id")}}
    guides = [None, {"position": 1, "symbol_id": cards[0].get("symbol_id")}, {"position": 2, "symbol_id": cards[1].get("symbol_id")}]
    turns = []
    async with websockets.connect("ws://" + host + "/api/reading/live", origin=base, max_size=8_000_000) as ws:
        await ws.send(json.dumps(first))
        for i, w in enumerate(wavs):
            if i:
                await ws.send(json.dumps({"type": "next", "guide": guides[i]}))
            r = await turn(ws, pcm(w))
            turns.append(r)
            if "error" in r:
                break
        await ws.send("close")
    report["turns"] = turns
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default="http://127.0.0.1:8013")
    ap.add_argument("--consent", required=True, action="store_true",
                    help="음성·상담 이력을 Gemini에 전송하는 데 동의")
    ap.add_argument("wavs", nargs=3)
    a = ap.parse_args()
    asyncio.run(main(a.base, a.wavs))