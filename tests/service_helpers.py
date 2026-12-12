from fastapi.testclient import TestClient

from service.ai.module import AIConfig, AIModule
from service.ai.stub import ScriptedAIClient, StubAIClient
from service.main import app
from service.profile import create_profile_draft
from service.services import ai_flow
from service.tendency_core import analyze
from tests.helpers import answers_for_code

client = TestClient(app)

TOP_KEYS = {"schema_version", "service", "success", "fallback_used", "ai_source", "source_label", "base_character",
            "situational_card", "card_drawn", "advice", "cheer", "date", "error"}


def profile(code="DTN", prefs=None, margin=5):
    return create_profile_draft(analyze(answers_for_code(code, margin=margin), "tt-1.0.0"), prefs)


def situation(status="썸", emotion="불안", worry=None):
    s = {"relationship_status": status, "emotion": emotion}
    if worry is not None:
        s["worry"] = worry
    return s


def use_client(monkeypatch, ai_client):
    """ai_flow가 지정한 클라이언트를 쓰게 한다. 반환값으로 호출 기록을 본다."""
    monkeypatch.setattr(ai_flow, "ai_module_factory", lambda: AIModule(ai_client, AIConfig(), clock=lambda: 0.0, sleeper=lambda s: None))
    return ai_client


def use_stub(monkeypatch):
    return use_client(monkeypatch, StubAIClient())


def scripted(monkeypatch, script):
    return use_client(monkeypatch, ScriptedAIClient(script))