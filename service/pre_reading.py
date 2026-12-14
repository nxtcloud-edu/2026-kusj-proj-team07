"""카드를 뽑기 전의 짧은 대화. 서명된 이력은 브라우저 메모리로만 왕복한다."""
import hashlib
import json
import time

from service import conversation as conv, reading, reading_topics, relationship_profile
from service.ai.errors import AICallError
from service.ai.module import AIRequest
from service.ai.prompts import PROMPTS
from service.services import ai_flow
from service.services.common import ServiceError, check_keys, error_payload, load_profile, require_object

MAX_PRE = 3


def binding(raw, sit):
    inputs = [raw.get("profile"), raw.get("topic_id", "free"), sit]
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def resume(raw, sit, *, drawing=False):
    token = raw["pre_token"]
    state = conv._open(token, phase="prepare")
    if binding(raw, sit) != state["binding"]:
        raise ServiceError("INVALID_REQUEST", "처음 이야기나 상담 설정이 달라졌어요. 다시 시작해 주세요.")
    if not drawing and len(state["history"]) >= MAX_PRE:
        raise ServiceError("INVALID_REQUEST", "이제 카드를 고르고 이야기를 이어가 주세요.")
    conv._consume(token, state["created"])
    if state["boundary"]:
        sit["contact_boundary"] = "no_contact"
    if state.get("comfort"):
        sit["help_goal"] = "comfort"
    return state


def transition(raw, sit):
    return resume(raw, sit, drawing=True)["history"]


def preview(payload):
    more = not payload["history"]
    return {"reply": ("카드를 고르기 전에 조금 더 들려주셔도 좋아요."
                      if more else "이제 세 장을 골라 앞서 나눈 이야기를 돌아볼까요?"),
            "clarification": "가장 마음에 남은 장면이 있나요?" if more else None,
            "focus": {"comfort": "지금 내 마음에 어떤 위로가 필요할까요?",
                      "message": "어떤 말로 마음을 전하고 싶나요?",
                      "decide": "선택할 때 내가 중요하게 여기는 건 무엇일까요?"
                      }.get(payload["situation"].get("help_goal"), "이 관계에서 지금 내가 살펴볼 것은 무엇일까요?")}


def handle(raw):
    try:
        raw = require_object(raw)
        continuing = "pre_token" in raw
        check_keys(raw, {"schema_version", "profile", "situation", "topic_id"} |
                   ({"pre_token", "message"} if continuing else set()), "request")
        profile, character = load_profile(raw) if "profile" in raw else (None, None)
        topic_id = raw.get("topic_id", "free")
        topic = reading_topics.for_id(topic_id) if isinstance(topic_id, str) else None
        sit = reading.parse_situation("love", raw.get("situation"))
        message = reading._text(raw, "message", 500) if continuing else sit.get("worry")
        if not topic or not message or not sit.get("worry"):
            raise ServiceError("INVALID_REQUEST", "상담 주제와 이야기를 확인해 주세요.")
        if any(reading.explicit_stop(sit.get(k, "")) for k in ("worry", "question")):
            sit["contact_boundary"] = "no_contact"
        state = resume(raw, sit) if continuing else {
            "phase": "prepare", "created": time.time(), "binding": binding(raw, sit), "history": []}
        if reading.is_crisis(sit) or reading.is_crisis({"worry": message}):
            return 200, conv.safety_response()
        state["boundary"] = sit.get("contact_boundary") == "no_contact" or reading.explicit_stop(message)
        if continuing and reading.parse_situation("love", {"worry": message}).get("help_goal") == "comfort":
            state["comfort"] = True
            sit["help_goal"] = "comfort"
        payload = {"situation": sit, "message": message, "history": list(state["history"]),
                   "positions": topic["positions"], "last_turn": len(state["history"]) == MAX_PRE - 1,
                   "user": reading.user_payload(profile, character, "love") if profile else {},
                   "relationship_profile": relationship_profile.summary(profile.relationship_profile) if profile else {}}
        if state["boundary"]:
            answer = {"reply": "연락을 원하지 않는다는 뜻을 존중해 다시 연락하지 않고 내 마음부터 살펴볼게요.",
                      "focus": "상대의 경계를 지키면서 나를 어떻게 돌볼까요?", "ready": True}
            source = "rules"
        else:
            module = ai_flow.ai_module_factory()
            try:
                answer = module.call(AIRequest("prepare", PROMPTS["prepare"], payload)).model_dump()
                source = module.source
            except AICallError:
                answer, source = preview(payload), "fallback"
            question = answer.pop("clarification")
            answer["ready"] = not question or payload["last_turn"]
            if not answer["ready"]:
                answer["clarification"] = question
                answer["reply"] = f"{answer['reply']} {question}"
        turn = {"user": message, "assistant": answer, "source": source}
        state["history"].append(turn)
        return 200, {"success": True, "turn": turn, "pre_token": conv._seal(state),
                     "remaining": MAX_PRE - len(state["history"])}
    except ServiceError as e:
        return e.status, {"success": False, "error": error_payload(e.code, e.message, e.details)}
