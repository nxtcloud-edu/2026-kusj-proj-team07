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


def multi_turn(monkeypatch, answers):
    """한 세션에서 여러 턴. 턴마다 모델이 함수를 호출한 뒤 음성으로 답한다."""
    _, first = initial(monkeypatch)
    state = conversation._open(first["conversation_token"])
    state["initial_source"] = "gemini"
    sent, notes, tool_replies, sessions = [], [], [], []

    class Session:
        def __init__(self):
            self.turn = 0

        async def send_realtime_input(self, **args):
            sent.append(args)

        async def send_client_content(self, turns, turn_complete):
            notes.append((turns.parts[0].text, turn_complete))

        async def send_tool_response(self, function_responses):
            tool_replies.extend(function_responses)

        async def receive(self):
            calls, text = answers[self.turn]
            self.turn += 1
            if calls:
                yield types.LiveServerMessage(tool_call={"function_calls": calls})
                # 실제 gemini-4-live 관찰(2026-12-13): 함수 호출만 담은 턴이 먼저 끝나고, 함수 응답 뒤 새 턴에서 말한다.
                yield types.LiveServerMessage(server_content={"turn_complete": True})
            yield types.LiveServerMessage(server_content={
                "input_transcription": {"text": f"질문 {self.turn}"},
                "output_transcription": {"text": text},
                "model_turn": {"parts": [{"inline_data": {"data": b"\0\1" * 200, "mime_type": "audio/pcm;rate=24000"}}]},
                "turn_complete": True})

    @asynccontextmanager
    async def fake(context):
        assert live.config_for(context).tools[0].function_declarations[0].name == "highlight_symbol"
        assert context["card"]["knowledge"]["core"] and "bounds" not in json.dumps(context, ensure_ascii=False)
        s = Session()
        sessions.append(s)
        yield s

    monkeypatch.setattr(live, "connect", fake)
    monkeypatch.setattr(live, "enabled", lambda: True)
    monkeypatch.setattr(live, "BUDGET", CallBudget())
    data = {"conversation_token": conversation._seal(state), "guide": {"position": 1, "symbol_id": "jugs"}}
    return data, sent, notes, tool_replies, sessions, state["context"]["cards"][1]


import json  # noqa: E402


def speak(ws):
    assert ws.receive_json()["event"] == "ready"
    ws.send_bytes(b"\0\0" * 256)
    ws.send_text("end")
    audio = ws.receive_bytes()
    return audio, ws.receive_json()["result"]


def test_multi_turn_session_keeps_context_and_validates_highlights(monkeypatch):
    from service.cards import verified_symbols
    answers = [([{"id": "a", "name": "highlight_symbol", "args": {"position": 1, "symbol_id": "jugs"}},
                 {"id": "b", "name": "highlight_symbol", "args": {"position": 1, "symbol_id": "made_up"}}], "두 물병을 볼까요?"),
               ([{"id": "c", "name": "highlight_symbol", "args": {"position": 2, "symbol_id": "SECOND"}}], "이제 다음 카드를 봐요."),
               ([], "정리해 볼게요.")]
    data, sent, notes, replies, sessions, second = multi_turn(monkeypatch, answers)
    sid = verified_symbols(second["card_id"])[0]["symbol_id"]
    answers[1][0][0]["args"]["symbol_id"] = sid
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        audio, r1 = speak(ws)
        assert len(audio) == 400 and r1["focus"] == [{"position": 1, "card_id": "card:major_17_the_star", "symbol_id": "jugs"}]
        ws.send_json({"type": "next", "guide": {"position": 2, "symbol_id": sid}})
        _, r2 = speak(ws)
        assert r2["focus"][0]["symbol_id"] == sid and r2["remaining_turns"] == r1["remaining_turns"] - 1
        ws.send_json({"type": "next", "guide": {"position": 2, "symbol_id": sid}})
        _, r3 = speak(ws)
        assert r3["focus"] == [] and r3["reply"]["answer"] == "정리해 볼게요."
        ws.send_text("close")
    assert len(sessions) == 1 and len(live.BUDGET.calls) == 1 and not live.BUDGET.active
    assert [r.response["ok"] for r in replies] == [True, False, True]
    assert len(notes) == 1 and notes[0][1] is False and second["name_ko"] in notes[0][0]  # 카드가 바뀔 때만 화면 안내를 넣는다
    assert sum("activity_start" in s for s in sent) == 3


def test_blocked_output_is_not_played(monkeypatch):
    data, *_ = multi_turn(monkeypatch, [([], "그 사람은 틀림없이 돌아올 거예요.")])
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        ws.receive_json()
        ws.send_bytes(b"\0\0" * 64)
        ws.send_text("end")
        restored = ws.receive_json()
    assert restored["event"] == "error"
    assert follow(restored["conversation_token"]).status_code == 200


def test_session_time_limit(monkeypatch):
    monkeypatch.setattr(live, "SESSION_SECONDS", -1)
    data, *_ = multi_turn(monkeypatch, [([], "첫 답이에요.")])
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        _, r = speak(ws)
        assert r["reply"]["answer"] == "첫 답이에요."
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()

@pytest.mark.parametrize("source,allowed", [("gemini", True), ("fallback", True), ("stub", False), ("rules", False)])
def test_live_source_policy(monkeypatch, source, allowed):
    _, first = initial(monkeypatch)
    state = conversation._open(first["conversation_token"])
    state["initial_source"] = source
    guide = conversation.validate_guide({"position": 1, "symbol_id": None}, state, "question")
    if allowed:
        assert live.context_for(state, guide)["card"]["card_id"] == state["context"]["cards"][0]["card_id"]
    else:
        with pytest.raises(ValueError):
            live.context_for(state, guide)

def fake_genai(monkeypatch, failures):
    """연결 수립 단계에서 failures번 재설정 오류를 낸 뒤 성공하는 가짜 SDK."""
    import google.genai as genai
    seen = {"connects": 0, "versions": []}

    class Live:
        def connect(self, model, config):
            seen["connects"] += 1
            seen["model"] = model

            class CM:
                async def __aenter__(self_inner):
                    if seen["connects"] <= failures:
                        raise ConnectionResetError(10054, "reset")
                    return "session"

                async def __aexit__(self_inner, *a):
                    return False
            return CM()

    class Aio:
        live = Live()

        async def aclose(self):
            pass

    class Client:
        def __init__(self, api_key, http_options=None):
            seen["versions"].append((http_options or {}).get("api_version"))
            self.aio = Aio()

        def close(self):
            pass

    monkeypatch.setattr(genai, "Client", Client)
    monkeypatch.setattr(live, "enabled", lambda: True)
    monkeypatch.setattr(live, "RECONNECT_DELAY", 0)
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    return seen


@pytest.mark.parametrize("failures,ok", [(0, True), (1, True), (2, False)])
def test_connect_uses_v1beta_and_reconnects_once_on_reset(monkeypatch, failures, ok):
    import asyncio
    seen = fake_genai(monkeypatch, failures)

    async def run():
        async with live.connect({"a": 1}) as s:
            return s
    if ok:
        assert asyncio.run(run()) == "session"
    else:
        with pytest.raises(ConnectionResetError):
            asyncio.run(run())
    assert seen["versions"] == ["v1beta"] and seen["model"] == "gemini-4-live"
    assert seen["connects"] == min(failures + 1, 2)