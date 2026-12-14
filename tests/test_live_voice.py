import asyncio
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


class TurnSource:
    """실제 SDK처럼 발화가 끝날 때까지 모의 답변을 내보내지 않는다."""
    def __init__(self):
        self.ready = asyncio.Event()

    async def receive(self):
        await self.ready.wait()
        self.ready.clear()
        async for item in self.reply():
            yield item


def fake_turn(monkeypatch, message="불안해요", split=False):
    _, first = initial(monkeypatch)
    state = conversation._open(first["conversation_token"])
    state["initial_source"] = "gemini"
    calls = []

    class Session(TurnSource):
        async def send_realtime_input(self, **args):
            calls.append(args)
            if "activity_end" in args:
                self.ready.set()

        async def reply(self):
            if split:
                yield types.LiveServerMessage(server_content={
                    "turn_complete": True, "interaction_status": "IN_PROGRESS"})
            yield types.LiveServerMessage(server_content={
                "input_transcription": {"text": message},
                "output_transcription": {"text": "두 물병을 함께 볼까요?"},
                "model_turn": {"parts": [{"inline_data": {"data": b"\0\1" * 400, "mime_type": "audio/pcm;rate=24000"}}]},
                "turn_complete": not split, "interaction_status": "IDLE" if split else None,
            })

    @asynccontextmanager
    async def fake(context):
        assert context["focus"] == "jugs" and "date_candidates" not in context
        assert live.config_for(context).realtime_input_config.automatic_activity_detection.disabled
        yield Session()

    monkeypatch.setattr(live, "connect", fake)
    monkeypatch.setattr(live, "enabled", lambda: True)
    monkeypatch.setattr(live, "BUDGET", CallBudget())
    return {"consent": True, "conversation_token": conversation._seal(state), "guide": {"position": 1, "symbol_id": "jugs"}}, calls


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
    for value in (None, False, 1, "true"):
        altered = {**data, "consent": value}
        if value is None:
            del altered["consent"]
        with client.websocket_connect(PATH, headers=HEADERS) as ws:
            ws.send_json(altered)
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
    for key in ("guide", "date", "boundary", "card_id"):
        altered = dict(data)
        if key == "card_id":
            altered["guide"] = {**data["guide"], "card_id": "card:major_18_the_moon"}
        elif key == "guide":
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

    class Session(TurnSource):
        def __init__(self):
            super().__init__()
            self.turn = 0

        async def send_realtime_input(self, **args):
            sent.append(args)
            if "activity_end" in args:
                self.ready.set()

        async def send_client_content(self, turns, turn_complete):
            notes.append((turns.parts[0].text, turn_complete))

        async def send_tool_response(self, function_responses):
            tool_replies.extend(function_responses)

        async def reply(self):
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
    data = {"consent": True, "conversation_token": conversation._seal(state), "guide": {"position": 1, "symbol_id": "jugs"}}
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
    assert follow(r1["conversation_token"]).status_code == 422
    assert follow(r2["conversation_token"]).status_code == 422
    assert follow(r3["conversation_token"]).status_code == 200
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
    monkeypatch.setenv("AI_MAX_ATTEMPTS", "2")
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


def test_live_single_attempt_budget(monkeypatch):
    import asyncio
    monkeypatch.setenv("AI_MAX_ATTEMPTS", "1")
    seen = fake_genai(monkeypatch, 1)

    async def run():
        async with live.connect({}):
            pytest.fail("연결이 초기화되면 다시 시도하지 않아야 한다")

    with pytest.raises(ConnectionResetError):
        asyncio.run(run())
    assert seen["connects"] == 1


def test_third_turn_failure_preserves_history(monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_LIVE_DEBUG", "1")
    data, *_ = multi_turn(monkeypatch, [([], "첫 답"), ([], "두 번째 답"), ([], "틀림없이 돌아와요")])
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        for _ in range(2):
            speak(ws)
            ws.send_json({"type": "next", "guide": data["guide"]})
        assert ws.receive_json()["event"] == "ready"
        ws.send_bytes(b"\0\0" * 64)
        ws.send_text("end")
        restored = ws.receive_json()
    assert restored["event"] == "error"
    state = conversation._open(restored["conversation_token"])
    assert [h["assistant"]["answer"] for h in state["history"]] == ["첫 답", "두 번째 답"]
    assert follow(restored["conversation_token"]).status_code == 200
    stderr = capsys.readouterr().err
    assert "blocked_output" in stderr and "validate" in stderr
    assert "틀림없이" not in stderr and data["conversation_token"] not in stderr


def test_interaction_status_precedes_turn_complete(monkeypatch):
    data, _ = fake_turn(monkeypatch, split=True)
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        audio, result = speak(ws)
        assert audio and result["message"] == "불안해요"
        ws.send_text("close")


def test_third_turn_after_split_tool_and_audio(monkeypatch):
    """SDK가 도구 전용 turn_complete에서 이터레이터를 닫는 경우."""
    data, _, _, _, sessions, _ = multi_turn(monkeypatch, [([], "첫 답")])
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        speak(ws)
        session = sessions[0]
        events = [
            types.LiveServerMessage(tool_call={"function_calls": [{
                "id": "x", "name": "highlight_symbol", "args": {"position": 1, "symbol_id": "jugs"}
            }]}, server_content={"input_transcription": {"text": "물병은요?"}, "turn_complete": True}),
            *[types.LiveServerMessage(server_content={
                "output_transcription": {"text": text},
                "model_turn": {"parts": [{"inline_data": {"data": b"\0\1", "mime_type": "audio/pcm"}}]},
                "turn_complete": True, **extra
            }) for text, extra in [
                ("물병을 볼게요.", {}),
                ("다시 제안하지 않아도 돼요.", {"input_transcription": {"text": "세 번 피했어요."}}),
                ("보내지 않을 메모예요.", {"input_transcription": {"text": "어떻게 쓸까요?"}})
            ]]
        ]

        async def receive():
            if events[0].tool_call:
                session.ready.set()
            yield events.pop(0)

        session.reply = receive
        for message in ["물병은요?", "세 번 피했어요.", "어떻게 쓸까요?"]:
            ws.send_json({"type": "next", "guide": data["guide"]})
            _, result = speak(ws)
            assert result["message"] == message
            assert bool(result["focus"]) == (message == "물병은요?")
        ws.send_text("close")
    assert len(sessions) == 1 and not events
    assert len(conversation._open(result["conversation_token"])["history"]) == 4


def test_ipv4_is_opt_in_and_scoped_to_live_client(monkeypatch):
    import socket
    import ssl
    from types import SimpleNamespace

    def fake_client():
        return SimpleNamespace(_api_client=SimpleNamespace(
            _websocket_ssl_ctx={"ssl": ssl.create_default_context()}))

    first, other = fake_client(), fake_client()
    options = first._api_client._websocket_ssl_ctx
    tls = options["ssl"]
    monkeypatch.delenv("GEMINI_LIVE_IPV4_ONLY", raising=False)
    live._configure_live_transport(first)
    assert "family" not in options
    monkeypatch.setenv("GEMINI_LIVE_IPV4_ONLY", "1")
    live._configure_live_transport(first)
    assert options["family"] == socket.AF_INET
    assert options["ssl"] is tls and tls.check_hostname and tls.verify_mode == ssl.CERT_REQUIRED
    assert "family" not in other._api_client._websocket_ssl_ctx


def test_debug_does_not_log_voice_or_transcript(monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_LIVE_DEBUG", "1")
    data, _ = fake_turn(monkeypatch, "비공개 질문")
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        speak(ws)
        ws.send_text("close")
    logs = capsys.readouterr().err
    assert "비공개 질문" not in logs and "두 물병" not in logs and data["conversation_token"] not in logs
    row = next(json.loads(line.split("] ", 1)[1]) for line in logs.splitlines() if line.startswith("[live-trace]"))
    assert row["browser_bytes"] == row["sdk_sent_bytes"] == 512
    assert row["reply_bytes"] == 800
    assert row["ms"]["first_pcm_sent"] <= row["ms"]["activity_end"] <= row["ms"]["reply_audio"]


def test_no_activity_before_browser_pcm(monkeypatch):
    data, calls = fake_turn(monkeypatch)
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        assert ws.receive_json()["event"] == "ready"
        ws.send_text("end")
        assert ws.receive_json()["event"] == "error"
    assert not calls


def test_failed_pcm_send_identifies_stage_and_preserves_privacy(monkeypatch, capsys):
    data, _ = fake_turn(monkeypatch)
    monkeypatch.setenv("GEMINI_LIVE_DEBUG", "1")

    class Broken(TurnSource):
        async def send_realtime_input(self, **packet):
            if "audio" in packet:
                raise ConnectionResetError("private remote message")

    @asynccontextmanager
    async def connect(ctx):
        yield Broken()

    monkeypatch.setattr(live, "connect", connect)
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        assert ws.receive_json()["event"] == "ready"
        ws.send_bytes(bytes(2048))
        assert ws.receive_json()["event"] == "error"
    logs = capsys.readouterr().err
    assert "private remote message" not in logs and data["conversation_token"] not in logs
    row = next(json.loads(line.split("] ", 1)[1]) for line in logs.splitlines() if line.startswith("[live-trace]"))
    assert row["stage"] == "send_pcm" and row["outcome"] == "failed"
    assert row["browser_bytes"] == 2048 and row["sdk_sent_bytes"] == 0


def test_third_turn_interruption_discards_stale_audio_and_keeps_fourth_turn(monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_LIVE_DEBUG", "1")
    data, sent, _, _, sessions, _ = multi_turn(monkeypatch, [([], "첫 답"), ([], "그림 설명")])
    msg = types.LiveServerMessage

    def audio(content, text, raw):
        return msg(server_content={**content, "output_transcription": {"text": text},
                   "model_turn": {"parts": [{"inline_data": {"data": raw, "mime_type": "audio/pcm"}}]}})

    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        followup = {"type": "next", "guide": data["guide"]}
        speak(ws)
        ws.send_json(followup)
        speak(ws)
        batches = [
            [audio({}, "폐기할 설명", bytes(820320)),
             msg(server_content={"interrupted": True}),
             msg(server_content={"input_transcription": {"text": "세 번 피했어요."}, "turn_complete": True})],
            [audio({"turn_complete": True}, "더 제안하지 않아도 돼요.", b"ab")],
            [audio({"turn_complete": True, "input_transcription": {"text": "뭐라고 쓸까요?"}},
                   "나에게 쓸 메모예요.", b"cd")],
        ]

        async def receive():
            if len(batches) == 3:
                sessions[0].ready.set()
            for item in batches.pop(0):
                yield item

        sessions[0].reply = receive
        ws.send_json(followup)
        raw, result = speak(ws)
        assert raw == b"ab" and result["message"] == "세 번 피했어요."
        assert result["reply"]["answer"] == "더 제안하지 않아도 돼요."
        ws.send_json(followup)
        raw, result = speak(ws)
        assert raw == b"cd"
        history = conversation._open(result["conversation_token"])["history"]
        assert len(history) == 4 and "폐기할 설명" not in str(history)
        ws.send_text("close")
    assert len(sessions) == 1 and not batches
    assert sum("activity_start" in packet for packet in sent) == 4
    stderr = capsys.readouterr().err
    assert '"discarded_bytes": 820320' in stderr and "세 번 피했어요" not in stderr


def test_interruption_without_new_response_never_plays_old_audio(monkeypatch):
    data, _, _, _, sessions, _ = multi_turn(monkeypatch, [([], "첫 답")])
    with client.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(data)
        speak(ws)

        async def receive():
            sessions[0].ready.set()
            yield types.LiveServerMessage(server_content={"interrupted": True, "turn_complete": True})

        sessions[0].reply = receive
        ws.send_json({"type": "next", "guide": data["guide"]})
        assert ws.receive_json()["event"] == "ready"
        ws.send_bytes(bytes(2048))
        ws.send_text("end")
        error = ws.receive_json()
        assert error["event"] == "error"
        assert len(conversation._open(error["conversation_token"])["history"]) == 1


def test_standalone_four_clips_no_transcript_in_report(monkeypatch, capsys):
    import asyncio
    from types import SimpleNamespace
    from scripts import live_diagnose as diag

    class SDK:
        connections = 0
        inputs = 0

        @asynccontextmanager
        async def connect(self, **kwargs):
            self.connections += 1
            yield self

        async def send_realtime_input(self, **kwargs):
            if "activity_start" in kwargs:
                self.inputs += 1

        async def receive(self):
            yield types.LiveServerMessage(server_content={
                "input_transcription": {"text": "나의 질문"},
                "output_transcription": {"text": "나의 답변"},
                "model_turn": {"parts": [{"inline_data": {"data": bytes(160), "mime_type": "audio/pcm"}}]},
                "turn_complete": True})

        async def aclose(self):
            pass

    sdk = SDK()
    sdk.live = sdk
    monkeypatch.setattr(diag, "client", lambda: SimpleNamespace(aio=sdk, close=lambda: None))
    monkeypatch.setattr(diag, "pcm16k", lambda _: bytes(128))
    asyncio.run(diag.run("audio", list(range(4))))
    raw = capsys.readouterr().out
    assert "나의" not in raw
    report = json.loads(raw)
    assert report["ok"] and sdk.connections == 1 and sdk.inputs == 4
    assert [t["sent_bytes"] for t in report["turns"]] == [128] * 4
