"""서명한 맥락을 브라우저 메모리로 왕복한다. DB·파일·서버 대화 저장 없음.

토큰은 암호화가 아닌 변조 검증용이다. URL/로그/영구 저장에 넣지 않는다.
프로세스 재시작 시 만료된다(로컬 단일 worker MVP).
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from threading import Lock

_used = {}
_lock = Lock()


def _consume(token, created):
    # 검증이 끝난 요청만 소비한다. 서명만 보관하고 대화 내용은 저장하지 않는다.
    signature = token.rsplit(".",1)[1]
    with _lock:
        now = time.time()
        for key in [k for k,v in _used.items() if v<now]:
            del _used[key]
        if signature in _used or len(_used)>=10000:
            raise ServiceError("INVALID_REQUEST","이미 사용한 대화이거나 대화 한도에 도달했어요.")
        _used[signature] = created+TTL_SECONDS

from service.ai.errors import AICallError
from service.ai.module import AIRequest
from service.ai.prompts import PROMPTS
from service.ai.schemas import ConversationAIResult
from service.services import ai_flow
from service.services.common import ServiceError, check_keys, error_payload, require_object, SOURCE_LABELS

_KEY = secrets.token_bytes(32)
MAX_TURNS = 8
MAX_CARDS = 2
TTL_SECONDS = 7200
MAX_TOKEN = 160000


def _seal(context):
    raw = json.dumps(context, ensure_ascii=False, separators=(",", ":")).encode()
    encoded = base64.urlsafe_b64encode(raw).decode()
    return encoded + "." + hmac.new(_KEY, encoded.encode(), hashlib.sha256).hexdigest()


def start(payload, result, source):
    return _seal({"created": time.time(), "context": payload, "initial_reading": result,
                  "initial_source": source, "history": [], "additional_cards": []})


def _open(token, *, phase="reading"):
    if not isinstance(token, str) or len(token) > MAX_TOKEN:
        raise ServiceError("INVALID_REQUEST", "대화 정보가 올바르지 않아요.")
    try:
        encoded, signature = token.rsplit(".", 1)
        expected = hmac.new(_KEY, encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError()
        context = json.loads(base64.b64decode(encoded, altchars=b"-_", validate=True))
    except (ValueError, UnicodeError, TypeError):
        raise ServiceError("INVALID_REQUEST", "대화 정보가 만료되었거나 바뀌었어요. 새 리딩을 시작해 주세요.") from None
    if context.get("phase", "reading") != phase:
        raise ServiceError("INVALID_REQUEST", "현재 상담 단계와 맞지 않는 대화예요.")
    if time.time() - context["created"] > TTL_SECONDS:
        raise ServiceError("INVALID_REQUEST", "대화 시간이 만료됐어요. 새 리딩을 시작해 주세요.")
    if len(context["history"]) >= MAX_TURNS:
        raise ServiceError("INVALID_REQUEST", "이 대화의 추가 질문 8회를 모두 사용했어요. 새 리딩에서 현재 상황을 정리해 주세요.")
    return context


def basic_reply(payload):
    from service.reading_guidance import love_guidance
    context = payload["context"]
    card = payload.get("additional_card")
    if payload.get("contact_boundary") == "no_contact":
        guide = love_guidance({**context, "situation": {**context.get("situation", {}), "contact_boundary": "no_contact"}})
        return {"answer": guide["summary"], "action": guide["actions"][0], "question": guide["reflection_questions"][0],
                "card_insight": f"{card['name_ko']}의 상징은 '{card['meaning']}'이에요. 추가 카드가 연락 자제 요청을 바꾸지는 않아요." if card else None}
    mode = payload["mode"]
    if mode=="update":
        msg = payload["message"].replace(" ","")
        if any(x in msg for x in ("거절","싫다고","연락하지","그만하")):
            return {"answer":"상대가 거절했다면 이전의 제안은 여기서 멈춰 주세요. 답을 바꾸려 다시 묻지 않아도 돼요.",
                    "question":"내 마음을 안전하게 털어놓을 수 있는 사람이 있나요?"}
        if any(x in msg for x in ("다음주","나중에","시간을달")):
            return {"answer":"대화를 미루기로 했다면 앞선 제안을 지금 반복할 필요는 없어요. 다시 이야기할 시점에 서로 동의했는지와 아직 정하지 않은 일을 나눠 보세요.",
                    "question":"다음에 이야기하기로 한 시점까지 서로 합의했나요?"}
    guide = payload.get("guide")
    if guide:
        active = context["cards"][guide["position"] - 1]
        mood = next((m for m in ("불안", "설렘", "걱정", "기대", "두려움", "슬픔") if m in payload["message"]), None)
        detail = f"말씀하신 ‘{mood}’" if mood else "방금 나눠 주신 이야기"
        note = None
        if guide["next_position"]:
            upcoming = context["cards"][guide["next_position"] - 1]
            note = f"{detail}에 비춰 ‘{upcoming['position_name']}’ 자리를 볼게요. ‘{upcoming['meaning']}’ 중 지금 내 상황에 와닿는 부분만 남겨도 좋아요."
        motifs = active.get("motifs") or []
        m = next((x for x in motifs if x.get("symbol_id") == guide.get("symbol_id")), None) or (motifs[0] if motifs else None)
        why = ""
        if m and m.get("modern_basis") not in ("관찰", "후대"):
            # 기본 안내도 '왜 그런 뜻인지'는 검수된 카드 지식으로 답한다. 새로 적은 말의 의미는 해석하지 않는다.
            why = " ".join(x for x in (f"{m['name']}에 대해 다시 설명하면, {m.get('observation', '')}", m.get("waite", ""), m.get("role_in_card", "")) if x)
        return {"answer": (f"{active['name_ko']} 그림 앞에서 {detail}에 잠시 머물러 봐요. " + (why + " " if why else "")
                           + "기본 안내에서는 새로 적어 주신 말의 맥락을 깊이 해석하기 어려워요."),
                "question": "그 장면에서 직접 확인한 일은 무엇인가요?", "card_insight": note}
    return {
        "answer": ("앞서 이야기한 고민에 실제로 해 본 소식을 이어 주셨네요. " if mode == "update" else "앞서 뽑은 카드와 같은 고민을 이어가고 있어요. ")
                  + "지금은 기본 안내 모드라 새로 적은 내용의 의미를 구체적으로 해석하지 못해요. 이전 조언이 실제 상황에 맞지 않았다면 따르지 않아도 괜찮아요.",
        "action": None,
        "question": ("시도한 뒤 실제로 달라진 점과 아직 어려운 점은 무엇인가요?" if mode == "update" else
                     "앞선 이야기에서 더 살펴보고 싶은 실제 장면이나 아직 답을 얻지 못한 점은 무엇인가요?"),
        "card_insight": f"추가 카드 {card['name_ko']}({card['orientation_ko']})의 상징은 '{card['meaning']}'이에요. 이 관점이 지금 고민과 맞는지 살펴보세요." if card else None,
    }


def validate_guide(focus, state, mode):
    from service.cards import verified_symbols
    if not isinstance(focus, dict):
        raise ServiceError("INVALID_REQUEST", "해설 위치를 확인해 주세요.")
    check_keys(focus, {"position", "symbol_id"}, "guide")
    pos = focus.get("position")
    spread = state["context"]["cards"]
    if mode == "card" or type(pos) is not int or not 1 <= pos <= len(spread):
        raise ServiceError("INVALID_REQUEST", "해설 위치를 확인해 주세요.")
    active = spread[pos - 1]
    symbol = focus.get("symbol_id")
    if symbol is not None and not any(symbol == s["symbol_id"] for s in verified_symbols(active["card_id"])):
        raise ServiceError("INVALID_REQUEST", "확인되지 않은 그림 단서예요.")
    return {"position": pos, "card_id": active["card_id"], "symbol_id": symbol,
             "next_position": pos + 1 if pos < len(spread) else None}


def safety_response():
    # 기존 안전 경로를 재사용하며 대화 토큰을 더 발급하지 않는다.
    from service import reading_texts as T
    return {"success": True, "ai_source": "safety", "source_label": "지금은 안전이 먼저예요.",
                 "safety": {"message": "지금은 타로보다 안전한 도움을 먼저 연결해 주세요. 믿을 만한 사람에게 현재 상황을 알려 주세요.", "resources": T.CRISIS_RESOURCES},
                 "conversation_token": None, "remaining_turns": 0}


def handle(raw):
    from service import reading
    result = {"success": False, "error": None}
    try:
        raw = require_object(raw)
        check_keys(raw, {"schema_version", "conversation_token", "message", "mode", "card", "contact_boundary", "guide"}, "request")
        state = _open(raw.get("conversation_token"))
        message = reading._text(raw, "message", 500)
        if not message:
            raise ServiceError("INVALID_REQUEST", "이어갈 질문이나 소식을 1~500자로 적어 주세요.")
        mode = raw.get("mode")
        if not isinstance(mode, str) or mode not in ("question", "update", "card"):
            raise ServiceError("INVALID_REQUEST", "대화 방식을 선택해 주세요.")
        boundary = raw.get("contact_boundary")
        if boundary is not None and boundary not in ("unknown", "open", "no_contact"):
            raise ServiceError("INVALID_REQUEST", "연락 경계 선택이 올바르지 않아요.")
        if mode != "card" and "card" in raw:
            raise ServiceError("INVALID_REQUEST", "추가 카드 방식에서만 카드를 보낼 수 있어요.")
        added = None
        if mode == "card":
            if len(state["additional_cards"]) >= MAX_CARDS:
                raise ServiceError("INVALID_REQUEST", "추가 카드는 한 대화에서 두 장까지 볼 수 있어요.")
            added = reading.parse_cards([raw.get("card")], {"positions": [{"position": 1, "key": "message", "name_ko": "추가 관점", "role": "현재 후속 질문을 살펴볼 관점"}]})[0]
            used = state["context"]["cards"] + state["additional_cards"]
            if added["card_id"] in {c["card_id"] for c in used}:
                raise ServiceError("INVALID_REQUEST", "이미 뽑은 카드예요. 다른 카드를 골라 주세요.")
        guide = validate_guide(raw["guide"], state, mode) if "guide" in raw else None
        _consume(raw["conversation_token"],state["created"])
        if reading.is_crisis({"worry": message}):
            return 200, safety_response()
        # 한번 확인된 연락 자제 요청을 이후 요청이 조용히 해제할 수 없다.
        current = state["context"].get("situation", {})
        if reading.explicit_stop(message):
            boundary = "no_contact"
        previous_boundary = state.get("contact_boundary", current.get("contact_boundary", "unknown"))
        boundary = "no_contact" if "no_contact" in (previous_boundary, boundary) else boundary or previous_boundary
        ai_payload = {**state, "message": message, "mode": mode, "additional_card": added, "contact_boundary": boundary}
        if guide:
            ai_payload["guide"] = guide
        error = None
        if boundary == "no_contact":
            reply, source = basic_reply(ai_payload), "rules"
        else:
            module = ai_flow.ai_module_factory()
            try:
                reply = module.call(AIRequest("conversation", PROMPTS["conversation"], ai_payload)).model_dump()
                if added and not reply.get("card_insight"):
                    raise AICallError("INVALID_RESPONSE", reason="MISSING_CARD_INSIGHT")
                source = module.source
            except AICallError as exc:
                reply, source = basic_reply(ai_payload), "fallback"
                error = error_payload("AI_CALL_ERROR", "AI 응답을 받지 못해 기본 안내를 보여 드려요. 이전 대화는 그대로 유지해요.", exc.details())
        if not added and not (guide and guide["next_position"] and boundary != "no_contact"):
            reply["card_insight"] = None
        reply = ConversationAIResult.model_validate(reply).model_dump()
        state["history"].append({**({"guide": guide} if guide else {}), "mode": mode, "user": message, "assistant": reply, "source": source,
                                 "card_id": added["card_id"] if added else None})
        state["contact_boundary"] = boundary
        if added:
            state["additional_cards"].append(added)
        # 다음 카드가 공개되기 전에는 이 문장을 현재 답변에 섞지 않는다.
        bridge = None
        if guide and reply.get("card_insight"):
            upcoming = state["context"]["cards"][guide["next_position"] - 1]
            bridge = {"position": upcoming["position"], "card_id": upcoming["card_id"],
                      "text": reply["card_insight"]}
            reply = {**reply, "card_insight": None}
        left = MAX_TURNS - len(state["history"])
        return 200, {"success": True, "reply": reply, "ai_source": source, "source_label": SOURCE_LABELS[source],
                     "fallback_used": source == "fallback", "error": error, "card": added,
                     "conversation_token": _seal(state) if left else None, "remaining_turns": left,
                     "remaining_cards": MAX_CARDS - len(state["additional_cards"]),
                     **({"next_card_note": bridge} if bridge else {})}
    except ServiceError as exc:
        result["error"] = error_payload(exc.code, exc.message, exc.details)
        return exc.status, result
