"""실제 루프백 WebSocket + 설치된 SDK. 외부 서버, 키, 유료 모델을 사용하지 않는다."""
import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from google import genai
from google.genai.live import AsyncSession
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from service.routers import live


def test_keepalive_during_playback_and_pcm(monkeypatch):
    monkeypatch.setattr(live, "enabled", lambda: True)
    monkeypatch.setenv("GEMINI_API_KEY", "offline")
    monkeypatch.setenv("AI_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("GEMINI_LIVE_IPV4_ONLY", "0")

    async def run():
        connections = []
        frames = []
        burst_done = asyncio.Event()

        async def server(sock):
            async for raw in sock:
                msg = json.loads(raw)
                if "tool_response" in msg:
                    continue
                inp = msg["realtime_input"]
                if "activityEnd" not in inp and "activity_end" not in inp:
                    continue
                frames.append(inp)
                n = len(frames)
                if n == 2:
                    await sock.send(json.dumps({"toolCall": {"functionCalls": [
                        {"name": "clear_highlight", "id": "x", "args": {"position": 1}}]}}))
                await sock.send(json.dumps({"serverContent": {
                    "inputTranscription": {"text": f"질문{n}"},
                    "outputTranscription": {"text": f"답변{n}"},
                    "modelTurn": {"parts": [{"inlineData": {"data": "YWI=", "mimeType": "audio/pcm"}}]},
                    "turnComplete": True}}))
                if n == 2:
                    # 응답 전달 뒤 추가 음성이 밀려오는 경우. 실제 기본 상한(16프레임)을 넘긴다.
                    await asyncio.sleep(.04)
                    for _ in range(48):
                        await sock.send(json.dumps({"serverContent": {"modelTurn": {
                            "parts": [{"inlineData": {"data": "AAAA"*256, "mimeType": "audio/pcm"}}]}}}))
                        await asyncio.sleep(.001)
                    await sock.send(json.dumps({"serverContent": {"turnComplete": True}}))
                    burst_done.set()

        class Browser:
            async def send_json(self, msg):
                assert msg["event"] == "ready"
                self.packets = iter([{"type": "websocket.receive", "bytes": bytes(2048)},
                                     {"type": "websocket.receive", "text": "end"}])

            async def receive(self):
                return next(self.packets)

        async with serve(server, "127.0.0.1", 0, ping_interval=None) as listener:
            port = listener.sockets[0].getsockname()[1]

            @asynccontextmanager
            async def local(**kwargs):
                async with connect(f"ws://127.0.0.1:{port}", proxy=None, ping_interval=.25,
                                   ping_timeout=.35, close_timeout=.2) as sock:
                    connections.append(sock)
                    yield AsyncSession(SimpleNamespace(vertexai=False), sock)

            async def close():
                pass

            fake = SimpleNamespace(aio=SimpleNamespace(live=SimpleNamespace(connect=local), aclose=close),
                                   close=lambda: None)
            monkeypatch.setattr(genai, "Client", lambda **kw: fake)
            async with live.connect({}) as session, live.LiveReceiver(session) as receiver:
                trace = live.LiveTrace()
                state = {"context": {"cards": [{"card_id": "card:major_17_the_star"}]}}
                for n in range(1, 5):
                    trace.begin()
                    turn = await asyncio.wait_for(live.exchange(Browser(), receiver, state, 1, trace), 3)
                    assert turn[:3] == (f"질문{n}", f"답변{n}", b"ab")
                    if n == 2:
                        await asyncio.wait_for(burst_done.wait(), 2)
                        await asyncio.sleep(.85)
                        sock = connections[0]
                        assert sock.close_code is None, (sock.close_code, sock.protocol.close_sent)
                        assert receiver.late_bytes == 48 * 768
                        pong = await sock.ping()
                        await asyncio.wait_for(pong, .5)
                assert len(connections) == 1 and len(frames) == 4

    asyncio.run(run())
