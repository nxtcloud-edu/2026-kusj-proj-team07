from contextlib import asynccontextmanager

import pytest
from google.genai import types
from starlette.websockets import WebSocketDisconnect

from service import conversation
from service.ai.gemini_core import CallBudget
from service.routers import live
from tests.service_helpers import client
from tests.test_conversation import initial, follow

PATH = "/api/reading/live"
HEADERS = {"host": "127.0.0.1:8011", "origin": "http://127.0.0.1:8011"}


def fake_turn(monkeypatch, message="불안해요"):
    _, first = initial(monkeypatch)
    state = conversation._open(first["conversation_token"])
    state["initial_source"] = "gemini"
    calls = []

    class Session:
        async def send_realtime_input(self, **args):
            calls.append(args)

        async def receive(self):
            yield types.LiveServerMessage(server_content={
                "input_transcription": {"text": message},
                "output_transcription": {"text": "두 물병을 함께 볼까요?"},
                "model_turn": {"parts": [{"inline_data": {"data": b"\0\1" * 400, "mime_type": "audio/pcm;rate=24000"}}]},
                "turn_complete": True,
            })

    @asynccontextmanager
    async def fake(context):
        assert context["focus"] == "jugs" and "date_candidates" not in context
        assert live.config_for(context).realtime_input_config.automatic_activity_detection.disabled
        yield Session()

    monkeypatch.setattr(live, "connect", fake)
    monkeypatch.setattr(live, "enabled", lambda: True)
    monkeypatch.setattr(live, "BUDGET", CallBudget())
    return {"conversation_token": conversation._seal(state), "guide": {"position": 1, "symbol_id": "jugs"}}, calls


def test_disabled_even_when_opted_in(monkeypatch):
    monkeypatch.setenv("ENABLE_GEMINI_LIVE", "1")
    monkeypatch.setenv("DISABLE_EXTERNAL_AI", "1")
    assert not client.get("/api/service/status").json()["voice_live"]
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(PATH, headers=HEADERS):
        pytest.fail("offline socket accepted")


def test_live_roundtrip_and_shared_token(monkeypatch):
    data, calls = fake_turn(monkeypatch)
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        assert ws.receive_json()["event"] == "ready"
        ws.send_bytes(b"\0\0"*1024)
        ws.send_text("end")
        assert len(ws.receive_bytes()) == 800
        answer = ws.receive_json()["result"]
    assert list(calls[0]) == ["activity_start"] and "activity_end" in calls[-1]
    assert calls[1]["audio"].mime_type == "audio/pcm;rate=16000"
    assert answer["remaining_turns"] == 7 and answer["message"] == "불안해요"
    assert follow(data["conversation_token"]).status_code == 422
    assert follow(answer["conversation_token"]).json()["remaining_turns"] == 6
    assert len(live.BUDGET.calls) == 1 and not live.BUDGET.active


@pytest.mark.parametrize("msg,source", [("죽고 싶어요", "safety"), ("연락하지 말라고 했어요", "rules")])
def test_no_audio_before_safety(monkeypatch, msg, source):
    data, _ = fake_turn(monkeypatch, msg)
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        ws.receive_json()
        ws.send_bytes(b"\0\0"*64)
        ws.send_text("end")
        assert ws.receive_json()["result"]["ai_source"] == source


def test_reject_bad_input_and_origin(monkeypatch):
    data, calls = fake_turn(monkeypatch)
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(PATH,headers={**HEADERS,"origin":"https://other.example"}):
        pytest.fail("cross origin")
    for key in ("guide", "date", "boundary"):
        altered = dict(data)
        if key == "guide":
            altered["guide"] = {"position": 1, "symbol_id": "bogus"}
        else:
            state = conversation._open(data["conversation_token"])
            if key == "date":
                state["context"]["reading_kind"] = "date"
            else:
                state["contact_boundary"] = "no_contact"
            altered["conversation_token"] = conversation._seal(state)
        with client.websocket_connect(PATH, headers=HEADERS) as ws:
            ws.send_json(altered)
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
    assert not calls
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        ws.receive_json()
        ws.send_bytes(b"X"*9000)
        restored = ws.receive_json()
        assert restored["event"] == "error"
    assert follow(restored["conversation_token"]).status_code == 200
