"""서명한 맥락을 브라우저 메모리로 왕복한다. DB나 파일에 대화를 저장하지 않는다.

연결 오류가 나면 완료된 답변을 서버 메모리에서 최대 2분 동안 다시 받을 수 있다.

토큰은 암호화가 아닌 변조 검증용이다. URL/로그/영구 저장에 넣지 않는다.
프로세스 재시작 시 만료된다(로컬 단일 worker MVP).
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
import re
from threading import Lock

_used = {}
_lock = Lock()

# A short-lived receipt lets a reconnect recover a completed turn. It is
# scoped to the exact signed token and request contents, never written to disk.
_receipts = {}
_receipt_lock = Lock()
_RECEIPT_TTL = 120
_MAX_RECEIPTS = 128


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
LOVE_MAX_CARDS = 4


def card_limit(kind):
    return LOVE_MAX_CARDS if kind == "love" else MAX_CARDS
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
    reference = payload.get("reference_card")
    if reference:
        return {"answer": f"{reference['name_ko']}의 {reference['orientation_ko']} 의미는 ‘{reference['meaning']}’이에요.",
                "question": "이 관점이 지금 상황에서 무엇을 살펴보는 데 도움이 되나요?"}
    guide = payload.get("guide")
    if mode != "card" and context["reading_kind"] == "love":
        from service.reading_guidance import contact_signal, contact_help
        sit = context["situation"]
        message = payload["message"]
        compact = "".join(message.split())
        facts = [sit.get("worry", ""), sit.get("question", "")]
        facts.extend(turn["user"] for turn in payload.get("history", []))
        facts.append(message)
        signals = [contact_signal(t) for t in facts]
        signal = "declined" if "declined" in signals else next(filter(None, reversed(signals)), None)
        if guide:
            active = context["cards"][guide["position"] - 1]
            motifs = active.get("motifs") or []
            named = next((m for m in motifs if m["name"].split()[-1] in message), None)
            selected = next((m for m in motifs if m["symbol_id"] == guide.get("symbol_id")), None)
            if named or any(word in compact for word in ("그림", "상징", "카드의미", "카드뜻")):
                m = named or selected
                if not m or m.get("modern_basis") in ("관찰", "후대"):
                    return {"answer": "그림만으로는 지금 고민과의 연결을 확인하기 어려워요. 카드의 뜻을 상대의 의도로 해석할 근거도 없어요."}
                link = m.get("role_in_card") or m.get("waite", "")
                if signal == "initiative" and m["symbol_id"] == "jugs":
                    link = "한쪽에 마음을 쏟으면서 나를 위해 남길 몫도 있는지 돌아보는 비유예요. 먼저 연락하는 데 드는 힘을 살펴볼 수 있지만 상대의 호감을 알려 주지는 않아요."
                return {"answer": f"{m['observation']} {link}"[:600]}
        if sit.get("help_goal") == "comfort" and not any(x in compact for x in ("문구", "보내면", "할까요")):
            return {"answer": "지금은 답을 찾지 않아도 괜찮아요. 말하고 싶은 만큼만 들려주세요."}
        if signal and (mode == "update" or any(x in compact for x in ("연락", "보내", "문구", "메시지", "약속", "만남"))):
            summary, action, example = contact_help(signal, " ".join(facts))
            if signal == "declined":
                return {"answer": summary, "action": action}
            if any(x in compact for x in ("무슨말", "보내면", "문구", "써줘", "작성")):
                return {"answer": f"평소 대화가 편하고 연락을 원치 않는다는 요청이 없었다면 이렇게 말할 수 있어요. “{example}”"}
            if signal == "initiative":
                return {"answer": "오늘도 의무처럼 먼저 연락하지 않아도 돼요. 답장이 온다는 것만으로 다음 대화까지 내가 책임져야 하는 건 아니에요.",
                        "action": "내가 정말 나누고 싶은 이야기가 있을 때만 먼저 말을 걸어도 괜찮아요. 기다리는 시간을 상대의 호감을 재는 시험으로 쓰지는 마세요."}
            return {"answer": summary, "action": action}
    if guide:
        mood = next((m for m in ("불안", "설렘", "걱정", "기대", "두려움", "슬픔") if m in payload["message"]), None)
        note = None
        if mood and guide["next_position"]:
            note = f"앞에서 이야기한 ‘{mood}’이 지금 바라는 것과 어떻게 연결되는지 살펴볼게요."
        return {"answer": "기본 안내에서는 방금 알려 주신 상황까지 판단하기 어려워요. 앞선 조언이 실제 상황과 다르다면 따르지 않아도 돼요.",
                "card_insight": note}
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
    check_keys(focus, {"position", "symbol_id", "card_id", "revealed"}, "guide")
    pos = focus.get("position")
    spread = state["context"]["cards"]
    if mode == "card" or type(pos) is not int or not 1 <= pos <= len(spread):
        raise ServiceError("INVALID_REQUEST", "해설 위치를 확인해 주세요.")
    revealed = focus.get("revealed", pos)
    if type(revealed) is not int or not pos <= revealed <= len(spread):
        raise ServiceError("INVALID_REQUEST", "공개된 카드 수를 확인해 주세요.")
    active = spread[pos - 1]
    if "card_id" in focus and focus["card_id"] != active["card_id"]:
        raise ServiceError("INVALID_REQUEST", "선택한 자리와 카드가 일치하지 않아요.")
    symbol = focus.get("symbol_id")
    if symbol is not None and not any(symbol == s["symbol_id"] for s in verified_symbols(active["card_id"])):
        raise ServiceError("INVALID_REQUEST", "확인되지 않은 그림 단서예요.")
    return {"position": pos, "revealed": revealed, "card_id": active["card_id"], "symbol_id": symbol,
             "next_position": pos + 1 if pos < len(spread) else None}


def checked_focus(raw, state, guide, answer):
    if not guide or not isinstance(raw, dict) or not raw.get("card_id") or "revealed" in raw:
        return None
    try:
        target = validate_guide(raw, state, "question")
    except ServiceError:
        return None
    if target["position"] > guide["revealed"]:
        return None
    # 유효한 ID라도 답변과 무관한 카드로 화면을 이동하지 않는다.
    card = state["context"]["cards"][target["position"] - 1]
    text = "".join(answer.split())
    name = "".join(card.get("name_ko", "").split())
    if target["symbol_id"]:
        from service.cards import verified_symbols
        symbol = next(s for s in verified_symbols(target["card_id"]) if s["symbol_id"] == target["symbol_id"])
        labels = ["".join(s.split()) for s in (symbol["name"], *symbol.get("aliases", []))]
        if not any(label and label in text for label in labels):
            return None
    if target["position"] != guide.get("position") and (not name or name not in text):
        return None
    return {k: target[k] for k in ("position", "card_id", "symbol_id")}


def safety_response():
    # 기존 안전 경로를 재사용하며 대화 토큰을 더 발급하지 않는다.
    from service import reading_texts as T
    return {"success": True, "ai_source": "safety", "source_label": "지금은 안전이 먼저예요.",
                 "safety": {"message": "지금은 타로보다 안전한 도움을 먼저 연결해 주세요. 믿을 만한 사람에게 현재 상황을 알려 주세요.", "resources": T.CRISIS_RESOURCES},
                 "conversation_token": None, "remaining_turns": 0}


def _handle(raw):
    from service import reading
    result = {"success": False, "error": None}
    try:
        raw = require_object(raw)
        check_keys(raw, {"schema_version", "conversation_token", "message", "mode", "card", "contact_boundary", "guide", "reference_card_id"}, "request")
        state = _open(raw.get("conversation_token"))
        limit = card_limit(state["context"]["reading_kind"])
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
            if len(state["additional_cards"]) >= limit:
                raise ServiceError("INVALID_REQUEST", f"추가 카드는 한 대화에서 {limit}장까지 볼 수 있어요.")
            added = reading.parse_cards([raw.get("card")], {"positions": [{"position": 1, "key": "message", "name_ko": "추가 관점", "role": "현재 후속 질문을 살펴볼 관점"}]})[0]
            used = state["context"]["cards"] + state["additional_cards"]
            if added["card_id"] in {c["card_id"] for c in used}:
                raise ServiceError("INVALID_REQUEST", "이미 뽑은 카드예요. 다른 카드를 골라 주세요.")
        reference = None
        if "reference_card_id" in raw:
            reference = next((c for c in state["additional_cards"] if c["card_id"] == raw["reference_card_id"]), None)
            if not reference or mode == "card" or "guide" in raw:
                raise ServiceError("INVALID_REQUEST", "이 상담에서 이미 뽑은 추가 카드만 다시 살펴볼 수 있어요.")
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
        ai_payload = {**state, "history": list(state["history"]), "additional_cards": list(state["additional_cards"]),
                      "message": message, "mode": mode, "additional_card": added, "contact_boundary": boundary}
        if guide:
            ai_payload["guide"] = guide
        if reference:
            ai_payload["reference_card"] = reference
        error = None
        if boundary == "no_contact":
            reply, source = basic_reply(ai_payload), "rules"
        else:
            module = ai_flow.ai_module_factory()
            try:
                is_love = state["context"]["reading_kind"] == "love"
                prompt = PROMPTS["love_followup" if is_love else "conversation"]
                reply = module.call(AIRequest("conversation", prompt, ai_payload)).model_dump()
                if is_love and module.source == "gemini":
                    from service.consultation_quality import requests_draft, validate_turn

                    validate_turn(reply, message, draft_required=requests_draft(message))
                if added and not reply.get("card_insight"):
                    raise AICallError("INVALID_RESPONSE", reason="MISSING_CARD_INSIGHT")
                source = module.source
            except AICallError as exc:
                reply, source = basic_reply(ai_payload), "fallback"
                error = error_payload("AI_CALL_ERROR", "AI 응답을 받지 못해 기본 안내를 보여 드려요. 이전 대화는 그대로 유지해요.", exc.details())
        if not added and not (guide and guide["next_position"] and boundary != "no_contact"):
            reply["card_insight"] = None
        reply = ConversationAIResult.model_validate(reply).model_dump()
        target = checked_focus(reply.pop("focus", None), state, guide, reply["answer"]) if source == "gemini" else None
        suggest = reply.pop("suggest_card", False) and source == "gemini" and not added and (
            state["context"]["reading_kind"] == "love" and len(state["additional_cards"]) < limit
            and len(state["history"]) + 1 < MAX_TURNS)
        state["history"].append({**({"focus": target} if target else {}), **({"guide": guide} if guide else {}), "mode": mode, "user": message, "assistant": reply, "source": source,
                                 "card_id": added["card_id"] if added else None,
                                 **({"reference_card_id": reference["card_id"]} if reference else {})})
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
                     "remaining_cards": limit - len(state["additional_cards"]),
                     **({"focus": target} if target else {}), **({"suggest_card": True} if suggest else {}),
                     **({"next_card_note": bridge} if bridge else {})}
    except ServiceError as exc:
        result["error"] = error_payload(exc.code, exc.message, exc.details)
        return exc.status, result


def handle(raw):
    if not isinstance(raw, dict) or "request_id" not in raw:
        return _handle(raw)

    def invalid(message, status=422):
        return status, {"success": False, "error": error_payload("INVALID_REQUEST", message)}

    request_id = raw["request_id"]
    token = raw.get("conversation_token")
    if (not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_id)
            or not isinstance(token, str) or len(token) > MAX_TOKEN):
        return invalid("다시 요청할 대화 정보가 올바르지 않아요.")
    payload = {k: v for k, v in raw.items() if k != "request_id"}
    fingerprint = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).digest()
    key = (hashlib.sha256(token.encode("utf-8")).digest(), request_id)
    with _receipt_lock:
        now = time.monotonic()
        for expired in [k for k, (_, expiry, _) in _receipts.items() if expiry is not None and expiry <= now]:
            del _receipts[expired]
        cached = _receipts.get(key)
        if cached:
            prior_fingerprint, _, response = cached
            if prior_fingerprint != fingerprint:
                return invalid("다시 받으려면 처음 보낸 질문과 카드가 같아야 해요.")
            if response is None:
                return invalid("답변을 아직 준비하고 있어요. 잠시 후 같은 질문으로 다시 시도해 주세요.", 409)
            return response
        if len(_receipts) >= _MAX_RECEIPTS:
            return invalid("이어보기를 처리할 수 있는 요청이 많아요. 잠시 뒤 다시 시도해 주세요.", 503)
        _receipts[key] = (fingerprint, None, None)
    response = None
    try:
        response = _handle(payload)
        return response
    finally:
        with _receipt_lock:
            if response and response[0] == 200:
                _receipts[key] = (fingerprint, time.monotonic() + _RECEIPT_TTL, response)
            else:
                _receipts.pop(key, None)
