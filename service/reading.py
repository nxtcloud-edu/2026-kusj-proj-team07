"""공통 타로 리딩 엔진: 사랑과 관계(love), 마음의 위로(comfort), 우리의 데이트(date).

- 카드는 사용자가 브라우저에서 직접 뽑는다. 서버와 AI는 카드를 고르지 않는다.
- 서버는 배열 위치, 카드 ID 중복, 방향을 검증하고 카드 의미·상징을 서버 데이터로 채운다.
- AI 결과의 카드 ID·위치와 데이트 후보 ID를 다시 검증하고, 실패하면 규칙 기반 결과로 대신한다.
- 위기 신호가 있으면 타로 해석을 하지 않고 안전한 도움을 먼저 안내한다.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from service import cards as card_data
from service import reading_texts as T
from service import relationship_profile, place_search, planning
from service.ai.errors import AICallError
from service.ai.module import AIRequest
from service.ai.prompts import PROMPTS
from service.ai.schemas import ReadingAIResult
from service.content import content, service_options
from service.services import ai_flow
from service.services.common import ServiceError, check_keys
from service.tendency_core import AXES, AXIS_ORDER, DATA_DIR, questionnaire_for

KINDS = ("love", "comfort", "date")
COMFORT_STYLES = tuple(T.COMFORT)


@lru_cache(maxsize=1)
def spreads() -> dict[str, Any]:
    return json.loads((DATA_DIR / "spreads.json").read_text(encoding="utf-8"))


def spread_for(kind: str) -> dict[str, Any]:
    return spreads()["spreads"][kind]


def _text(raw: dict, key: str, limit: int) -> str | None:
    v = raw.get(key)
    if v is None:
        return None
    if not isinstance(v, str):
        raise ServiceError("INVALID_REQUEST", "입력 형식이 올바르지 않아요.", {"fields": [f"situation.{key}"]})
    v = v.strip()
    if len(v) > limit:
        raise ServiceError("INVALID_REQUEST", f"{limit}자 이하로 적어 주세요.", {"fields": [f"situation.{key}"]})
    return v or None


def parse_situation(kind: str, raw: Any) -> dict[str, Any]:
    raw = {} if raw is None else raw
    if not isinstance(raw, dict):
        raise ServiceError("INVALID_REQUEST", "상황 입력 형식이 올바르지 않아요.", {"fields": ["situation"]})
    check_keys(raw, {"relationship_status", "emotion", "worry", "question", "comfort_style", "contact_boundary", "help_goal"}, "situation")
    opts = service_options()
    sit = {"relationship_status": _text(raw, "relationship_status", 30), "emotion": _text(raw, "emotion", 30),
           "worry": _text(raw, "worry", opts["worry_max_length"]), "question": _text(raw, "question", 200),
           "comfort_style": _text(raw, "comfort_style", 20), "contact_boundary": _text(raw, "contact_boundary", 20)}
    if "help_goal" in raw:
        goal = _text(raw, "help_goal", 20)
        if kind != "love" or goal not in ("comfort", "understand", "decide", "message"):
            raise ServiceError("INVALID_REQUEST", "원하는 도움을 확인해 주세요.", {"fields": ["help_goal"]})
        sit["help_goal"] = goal
    # 자유 입력과 종전의 관계·감정 쌍을 모두 지원한다. 비워 둔 선택지는 전송하지 않는다.
    if kind == "love":
        if not (sit["worry"] or sit["question"] or (sit["relationship_status"] and sit["emotion"])):
            raise ServiceError("MISSING_FIELD", "마음에 걸리는 일을 한 줄만 들려주세요.", {"fields": ["worry"]})
        # 명시적으로 위로를 요청한 경우에만 적용한다. 감정이나 이별 여부로 추론하지 않는다.
        if not sit.get("help_goal") and any(
            "".join((sit[k] or "").split()).rstrip(".!…").endswith(("위로받고싶어요", "위로만받고싶어요", "위로해주세요"))
            for k in ("worry", "question")
        ):
            sit["help_goal"] = "comfort"
    required = ("emotion",) if kind == "comfort" else ()
    missing = [k for k in required if not sit[k]]
    if missing:
        raise ServiceError("MISSING_FIELD", "필수 항목을 입력해 주세요.", {"fields": missing})
    bad = [k for k, allowed in (("relationship_status", opts["relationship_statuses"]), ("emotion", opts["emotions"]),
                                ("comfort_style", COMFORT_STYLES), ("contact_boundary", ("unknown", "open", "no_contact"))) if sit[k] and sit[k] not in allowed]
    if bad:
        raise ServiceError("INVALID_REQUEST", "선택지에 없는 값이 있어요.", {"fields": bad})
    return {k: v for k, v in sit.items() if v is not None}


def parse_cards(raw: Any, spread: dict) -> list[dict[str, Any]]:
    positions = {p["position"]: p for p in spread["positions"]}
    if not isinstance(raw, list) or len(raw) != len(positions):
        raise ServiceError("INVALID_REQUEST", f"카드 {len(positions)}장을 골라 주세요.", {"fields": ["cards"]})
    out, seen_ids, seen_pos = [], set(), set()
    for item in raw:
        if not isinstance(item, dict):
            raise ServiceError("INVALID_REQUEST", "카드 입력 형식이 올바르지 않아요.", {"fields": ["cards"]})
        check_keys(item, {"position", "card_id", "orientation"}, "cards[]")  # 의미·테마는 받지 않는다
        pos, cid, ori = item.get("position"), item.get("card_id"), item.get("orientation")
        if type(pos) is not int or pos not in positions or pos in seen_pos:
            raise ServiceError("INVALID_REQUEST", "배열 위치가 올바르지 않아요.", {"fields": ["cards.position"]})
        if not isinstance(cid, str) or cid not in card_data.id_to_name() or cid in seen_ids:
            raise ServiceError("INVALID_REQUEST", "알 수 없거나 중복된 카드예요.", {"fields": ["cards.card_id"]})
        if not isinstance(ori, str) or ori not in card_data.ORIENTATION_KO:
            raise ServiceError("INVALID_REQUEST", "카드 방향이 올바르지 않아요.", {"fields": ["cards.orientation"]})
        seen_pos.add(pos)
        seen_ids.add(cid)
        p = positions[pos]
        out.append({**card_data.card_info(cid, ori), "position": pos, "position_key": p["key"],
                    "position_name": p["name_ko"], "position_role": p["role"]})
    return sorted(out, key=lambda c: c["position"])

_STOP_REQUEST = re.compile(
    r"(?:연락(?:을|은)?(?:하지말(?:아달라(?:고)?|라고|래|아달래|라는)|그만하라고|받지않겠다고)"
    r"|메시지(?:를|는)?보내지말(?:라고|아달라고|라는))"
)
_STOP_NEGATION = re.compile(
    r"^(?:는)?(?:(?:한|말한|부탁받은)적(?:이|은|도)?없|말한건아니|뜻(?:은|이)?아니|요청(?:은|이)?없)"
)
_THIRD_PARTY_REPORT = re.compile(r"^친구(?:의)?(?:얘기|이야기|사례)(?:에서는|로는|에선)")


def explicit_stop(text: str) -> bool:
    # Match what was asked in each clause. A denied or third-party stop request
    # is not evidence that the user's partner set that boundary.
    for sentence in re.split(r"[.!?。！？\n]+", text or ""):
        compact = "".join(sentence.split())
        if _THIRD_PARTY_REPORT.search(compact) and "제상대" not in compact:
            continue
        for match in _STOP_REQUEST.finditer(compact):
            tail = compact[match.end():match.end() + 22]
            if not _STOP_NEGATION.search(tail):
                return True
    return False


def is_crisis(sit: dict) -> bool:
    text = " ".join(sit.get(k) or "" for k in ("worry", "question")).replace(" ", "")
    return any(w.replace(" ", "") in text for w in T.CRISIS_WORDS)


def user_payload(profile, character: dict, kind: str) -> dict[str, Any]:
    qn = questionnaire_for(profile.test_version)
    labels = content()["directions"]
    ax = []
    for i, axis in enumerate(AXIS_ORDER):
        letter = profile.type_code[i]
        ax.append({"axis": axis, "letter": letter, "label": labels[letter]["label"],
                   "count": int(profile.tendency_scores[axis][letter]), "of": qn.per_axis,
                   "other": AXES[axis][1] if letter == AXES[axis][0] else AXES[axis][0]})
    user = {"character_id": profile.character_id, "character_name": character["name_ko"], "type_code": profile.type_code,
            "test_version": profile.test_version, "axes": ax}
    if kind == "date":
        user["activity_preferences"] = list(profile.activity_preferences)
    return user


def ai_cards(cards: list[dict], kind: str | None = None, topic_id: str | None = None) -> list[dict]:
    keys = ("position", "position_name", "position_role", "position_key", "card_id", "name_ko", "name_en",
            "orientation", "orientation_ko", "meaning", "symbols_ko", "theme")
    return [{**{k: c[k] for k in keys}, **card_data.reading_lens(c["card_id"], c["orientation"], kind, topic_id)} for c in cards]


def validate_ai(kind: str, result: ReadingAIResult, cards: list[dict], candidates: dict | None) -> dict[str, Any]:
    """AI(또는 Stub) 결과가 실제로 뽑은 카드와 위치, 검증된 후보만 쓰는지 확인한다."""
    if [(c.position, c.card_id) for c in result.cards] != [(c["position"], c["card_id"]) for c in cards]:
        raise AICallError("INVALID_RESPONSE", reason="CARD_MISMATCH")
    data = result.model_dump()
    for item, card in zip(data["cards"], cards):
        valid = {s["symbol_id"]: s["name"] for s in card_data.verified_symbols(item["card_id"])}
        if item.get("symbol_id") in valid:
            item["symbol"] = valid[item["symbol_id"]]
        else:
            item.pop("symbol_id", None)
            item["symbol"] = (card.get("symbols_ko") or [card["name_ko"]])[0]
    if len(cards) == 1:
        data["connection"] = None
    if kind == "comfort" and not (data.get("message") and data.get("small_action")):
        raise AICallError("INVALID_RESPONSE", reason="MISSING_FIELD")
    if kind == "date":
        course_ids = {c["id"] for c in candidates["courses"]}
        if data.get("course_id") not in course_ids or not data.get("date_theme"):
            raise AICallError("INVALID_RESPONSE", reason="UNKNOWN_COURSE")
        chosen = next(c for c in candidates["courses"] if c["id"] == data["course_id"])
        if chosen["id"].startswith("dyn2_"):
            plan = data.get("plan") or []
            if [i["activity_id"] for i in plan] != [s["id"] for s in chosen["steps"]]:
                raise AICallError("INVALID_RESPONSE", reason="PLAN_ORDER")
            for item,s in zip(plan,chosen["steps"]):
                if not (item["keyword"] in (s["keywords"] or [""]) and
                        s["minimum_min"] <= item["stay_min"] <= s["maximum_min"] and
                        s["min_cost_krw"] <= item["cost_krw"] <= s["max_cost_krw"]):
                    raise AICallError("INVALID_RESPONSE", reason="PLAN_RANGE")
            if sum(i["stay_min"] for i in plan)+chosen["travel_min_total"]>candidates["time_min"]:
                raise AICallError("INVALID_RESPONSE", reason="PLAN_TIME")
        elif data.get("plan"):
            raise AICallError("INVALID_RESPONSE", reason="PLAN_UNEXPECTED")
        allowed = {s["id"] for s in chosen["steps"]}
        positions = {c["position"] for c in cards}
        picks = data.get("activity_picks") or []
        if not picks or any(p["activity_id"] not in allowed or p["position"] not in positions for p in picks):
            raise AICallError("INVALID_RESPONSE", reason="UNKNOWN_ACTIVITY")
        if len({p["position"] for p in picks}) != len(picks) or {p["position"] for p in picks} != positions:
            raise AICallError("INVALID_RESPONSE", reason="DUPLICATE_POSITION")
        # 배열의 마지막 카드가 앞선 활동을 '한 번 더' 추가하는 일정으로 해석되지 않게 한다.
        step_order = {s["id"]: i for i, s in enumerate(chosen["steps"])}
        sequence = [step_order[p["activity_id"]] for p in sorted(picks, key=lambda p: p["position"])]
        if sequence != sorted(sequence) or set(sequence) != set(range(len(chosen["steps"]))):
            raise AICallError("INVALID_RESPONSE", reason="COURSE_ORDER_MISMATCH")
    return data


def run_ai(kind: str, payload: dict, cards: list[dict], candidates: dict | None) -> tuple[dict, str, dict | None]:
    from service.reading_content import compose_reading
    from service.services.common import error_payload

    purpose = f"reading_{kind}"
    module = ai_flow.ai_module_factory()
    try:
        result = module.call(AIRequest(purpose=purpose, system_prompt=PROMPTS[purpose], payload=payload))
        validated = validate_ai(kind, result, cards, candidates)
        if kind == "love" and module.source == "gemini":
            if validated.get("focus_position") not in {card["position"] for card in cards}:
                validated["focus_position"] = None
            from service.consultation_quality import reading_requests_draft, reading_user_turn, validate_turn

            latest = reading_user_turn(payload)
            wants_draft = reading_requests_draft(payload)
            validate_turn(validated, latest, draft_required=wants_draft)
            if wants_draft:
                validated["focus_position"] = None
        return validated, module.source, None
    except AICallError as e:
        basic = validate_ai(kind, ReadingAIResult.model_validate(compose_reading(kind, payload, "basic")), cards, candidates)
        return basic, "fallback", error_payload("AI_CALL_ERROR", ai_flow.FALLBACK_MESSAGE, e.details())

def _step(a) -> dict:
    return {"id": a.id, "name_ko": a.name_ko, "kind_ko": a.kind_ko, "themes": sorted(a.theme_tags), "moods": sorted(a.mood_tags),
            "cost_per_person_krw": a.cost_per_person_krw, "duration_min": a.duration_min}


def date_candidates(repo, query, rec: dict) -> dict:
    """필수 조건을 이미 통과한 후보만 AI에 준다(코스 최대 6개, 활동 최대 8개)."""
    from service.date_recommender import sort_key, violations

    by_id = {c.id: c for c in repo.list_courses()}
    courses = [by_id[i] for i in rec["candidate_course_ids"][:6]]
    acts = sorted((a for a in repo.list_activities() if not violations(a, query)), key=lambda a: sort_key(a, query))[:8]
    return {
        "courses": [{"id": c.id, "name_ko": c.name_ko, "steps": [_step(s) for s in c.steps], "themes": sorted(c.theme_tags),
                     "moods": sorted(c.mood_tags), "total_cost_per_person_krw": c.cost_per_person_krw,
                     "total_duration_min": c.duration_min, "travel_min_total": c.travel_total_min, "rule_rank": i + 1}
                    for i, c in enumerate(courses)],
        "activities": [_step(a) for a in acts],
    }


def date_output(data: dict, candidates: dict, repo, query, names: dict, cards: list[dict], dynamic, req) -> dict:
    """활동 정보를 다시 조회하고 제안된 체류 시간과 자체 비용 상한을 검증한다."""
    from service.date_recommender import _course_out, violations

    from dataclasses import replace
    by_id = {c.id:c for c in (dynamic or repo.list_courses())}
    course = by_id[data["course_id"]]
    if dynamic:
        course = replace(course,steps=tuple(replace(a,duration_min=p["stay_min"]) for a,p in zip(course.steps,data["plan"])))
    if violations(course, query):  # 이중 확인: 조건을 어기는 코스는 절대 보여 주지 않는다
        raise AICallError("INVALID_RESPONSE", reason="COURSE_VIOLATES_CONDITIONS")
    acts = {a.id:a for a in course.steps}
    by_pos = {c["position"]: c for c in cards}
    picks = []
    for p in sorted(data.get("activity_picks") or [], key=lambda x: x["position"]):
        a = acts[p["activity_id"]]
        c = by_pos[p["position"]]
        picks.append({"position": p["position"], "position_name": c["position_name"], "card_name_ko": c["name_ko"],
                      "orientation_ko": c["orientation_ko"], "activity": _step(a), "description": a.description, "reason": p["reason"]})
    others = [cid for cid in [x["id"] for x in candidates["courses"]] if cid != course.id][:2]
    base = {a.id:a for a in getattr(repo,"repo",repo).list_activities()}

    def render(c):
        out = _course_out(c,query,names)
        if req["dynamic"]:
            for step in out["steps"]:
                step.update(planning.details(_step(base[step["id"]]),req))
            out["min_cost_krw"] = sum(s["min_cost_krw"] for s in out["steps"])
            if dynamic and c.id == course.id:
                for step,item in zip(out["steps"],data["plan"]):
                    step.update(keyword=item["keyword"], mission=item["mission"])
        return out
    return {
        "plan_version":"2" if dynamic else "1", "stage":req["stage"], "goal":req["goal"],
        "cost_basis": "per_person", "estimates": True, "catalog_version": repo.catalog_version(),
        "budget_krw": query.budget_krw, "time_min": query.time_min,
        "applied": {"companion": query.companion, "preferred_activity": query.preferred_activity, "mood": query.mood,
                    "mandatory_fields": sorted(query.mandatory | ({"companion"} if query.companion else set())),
                    "activity_preferences": list(query.activity_preferences), "card_themes": sorted(query.themes)},
        "theme": data.get("date_theme"),
        "course": render(course),
        "picks": picks,
        "alternatives": [render(by_id[i]) for i in others],
        "conversation_topics": data.get("conversation_topics") or [],
        "notice": "금액은 자체 추정치예요. 방문 전 메뉴 가격·영업시간·예약 가능 여부를 확인해 주세요.",
    }

DISCLAIMER = ("타로는 지금을 돌아보는 상징적인 도구예요. 미래, 상대의 실제 마음, 관계의 결과를 정하지 않으며, "
              "중요한 결정은 나의 바람과 실제 대화를 바탕으로 내려 주세요.")
PUBLIC_CARD_KEYS = ("position", "position_key", "position_name", "position_role", "card_id", "name_ko", "name_en",
                    "orientation", "orientation_ko", "meaning", "symbols_ko", "theme", "theme_label", "image_url")


def empty(kind: str) -> dict:
    return {"schema_version": "1", "service": "reading", "kind": kind, "success": False, "fallback_used": False,
            "ai_source": None, "source_label": None, "base_character": None, "spread": None, "cards": [],
            "reading": None, "date": None, "safety": None, "disclaimer": DISCLAIMER, "error": None}


def handle(kind: str, raw: Any, *, guest: bool = False) -> tuple[int, dict]:
    from service.catalog import CatalogUnavailable, get_repository
    from service.date_recommender import DateQuery, recommend
    from service.services import date as date_service
    from service.services.common import SOURCE_LABELS, base_character, error_payload, load_profile, require_object

    daily = kind == "daily" and guest
    if daily:
        kind = "comfort"
    if kind not in KINDS:
        body = empty(kind)
        body["error"] = error_payload("INVALID_REQUEST", "알 수 없는 상담 유형이에요.", {"fields": ["kind"]})
        return 404, body
    try:
        payload = require_object(raw)
        check_keys(payload, {"schema_version", "spread_id", "situation", "cards", "topic_id"} | ({"pre_token", "return_note"} if kind == "love" else set()) | (set() if guest else {"profile"}) | ({"request"} if kind == "date" else set()), "request")
        if daily:
            check_keys(payload, {"schema_version", "spread_id", "cards"}, "request")
        spread = spread_for(kind)
        topic = None
        if "topic_id" in payload:
            from service.reading_topics import for_id
            topic = for_id(payload["topic_id"]) if isinstance(payload["topic_id"], str) and kind == "love" else None
            if topic is None:
                raise ServiceError("INVALID_REQUEST", "상담 주제가 올바르지 않아요.", {"fields": ["topic_id"]})
            spread = {**spread, "name_ko": topic["name_ko"], "intro": topic["question"], "positions": topic["positions"]}
        if payload.get("spread_id") != spread["id"]:
            raise ServiceError("INVALID_REQUEST", "배열법이 올바르지 않아요.", {"fields": ["spread_id"]})
        profile, character = (None, None) if guest else load_profile(payload)
        sit = {} if daily else parse_situation(kind, payload.get("situation"))
        return_note = None
        if "return_note" in payload:
            raw_note = payload["return_note"]
            if "pre_token" in payload or not isinstance(raw_note, dict) or not sit.get("worry"):
                raise ServiceError("INVALID_REQUEST", "지난 메모와 이번 이야기를 확인해 주세요.")
            check_keys(raw_note, {"summary", "question"}, "return_note")
            summary = _text(raw_note, "summary", 240)
            question = _text(raw_note, "question", 200)
            if not summary or not question:
                raise ServiceError("INVALID_REQUEST", "지난 메모의 요약과 질문을 확인해 주세요.")
            return_note = {"summary": summary, "question": question}
        if kind == "love" and any(explicit_stop(text) for text in (
            sit.get("worry", ""), sit.get("question", ""), (return_note or {}).get("summary", "")
        )):
            sit["contact_boundary"]="no_contact"
        cards = parse_cards(payload.get("cards"), spread)
        preparation = None
        if "pre_token" in payload:
            from service.pre_reading import transition
            preparation = transition(payload, sit)
        req = date_service.parse_request(payload.get("request")) if kind == "date" else None
    except ServiceError as e:
        body = empty(kind)
        body["error"] = error_payload(e.code, e.message, e.details)
        return e.status, body

    body = empty(kind)
    body.update(success=True, base_character=base_character(character) if character else None,
                spread={k: spread[k] for k in ("id", "name_ko", "intro", "positions")},
                cards=[{k: c[k] for k in PUBLIC_CARD_KEYS} for c in cards])
    if is_crisis(sit):
        body.update(ai_source="safety", source_label="지금은 타로 해석보다 안전이 먼저예요.",
                    safety={"message": "많이 힘든 마음이 느껴져요. 지금은 카드 해석보다 당신의 안전이 더 중요해요. "
                                       "혼자 견디지 말고 지금 바로 이야기를 들어 줄 수 있는 곳에 연락해 주세요.",
                            "resources": T.CRISIS_RESOURCES})
        return 200, body

    ai_payload = {"reading_kind": kind, "spread": {"id": spread["id"], "name_ko": spread["name_ko"]}, "cards": ai_cards(cards, kind, (topic or {}).get("id")),
                  "user": user_payload(profile, character, kind) if profile else {},
                  "relationship_profile": relationship_profile.summary(profile.relationship_profile) if profile else {}, "situation": sit}
    if topic:
        # 화면의 예시 질문·권장 행동은 사용자가 말한 사실이나 바람이 아니다.
        ai_payload["topic"] = {k: topic[k] for k in ("id", "name_ko", "guide")}
    if preparation:
        ai_payload["pre_reading"] = preparation
    if return_note:
        ai_payload["return_note"] = return_note
    candidates = query = repo = names = None
    if kind == "date":
        try:
            repo = get_repository()
        except CatalogUnavailable:
            body.update(success=False, error=error_payload("INTERNAL_ERROR", "추천 카탈로그를 불러오지 못했어요."))
            return 503, body
        query = DateQuery(budget_krw=req["budget_krw"], time_min=req["time_min"], type_code=profile.type_code if profile else "",
                          tendency_scores=profile.tendency_scores if profile else {}, activity_preferences=tuple(profile.activity_preferences) if profile else (),
                          companion=req["companion"], preferred_activity=req["preferred_activity"], mood=req["mood"],
                          prefer_meal=bool(req["food"]), mandatory=req["mandatory"], card_themes=tuple(c["theme"] for c in cards))
        names = date_service._names()
        dynamic = planning.plans(repo,query,req) if req["dynamic"] else []
        if not dynamic:
            if req["dynamic"]:
                repo = planning.ConservativeCatalog(repo)
            if req.get("outing") and (req["outing"]["order"] or req.get("food")):
                rec = dict(courses=[], closest=None, notes=["예산·시간 또는 선택한 활동과 식사 조건을 조정해 주세요."])
            else:
                rec = recommend(repo, query, names)
        if not dynamic and not rec["courses"]:  # 조건에 맞는 후보가 없으면 AI를 부르지 않는다
            body.update(ai_source="rules", source_label=SOURCE_LABELS["rules"],
                        date={**place_search.search_info(req), "courses": [], "course": None, "picks": [], "closest": rec["closest"], "notice": " ".join(rec["notes"]) or date_service.NO_MATCH_MESSAGE,
                              "cost_basis": "per_person", "budget_krw": query.budget_krw, "time_min": query.time_min},
                        error=error_payload("NO_MATCH", "조건을 만족하는 코스가 없습니다."))
            return 200, body
        candidates = None if dynamic else date_candidates(repo, query, rec)
        if dynamic:
            base = {a.id:a for a in repo.list_activities()}
            candidates = {"time_min":query.time_min, "courses":[
                {"id":c.id, "name_ko":c.name_ko, "travel_min_total":c.travel_total_min,
                 "steps":[{**_step(a),**planning.details(_step(base[a.id]),req)} for a in c.steps]}
                for c in dynamic]}
        if req["food"]:
            # 요청 활동·분위기가 같은 후보 중 식사를 포함한 경우를 먼저 고려한다.
            # 사용자가 직접 입력한 선호만 허용한다. 장소 검색은 모델 응답 검증 뒤에 수행한다.
            ai_payload["request_meal_preference"] = True
            food_ids = {a.id for a in repo.list_activities() if a.activity_type == "food"}
            for course in candidates["courses"]:
                course["includes_meal"] = any(s["id"] in food_ids for s in course["steps"])
        if req["dynamic"]:
            ai_payload["preferences"] = {k:req[k] for k in ("region","food","stage","goal")}
        if req.get("outing"):
            ai_payload["preferences"]["outing"] = req["outing"]
        ai_payload["date_candidates"] = candidates
        ai_payload["request"] = {k: req[k] for k in ("budget_krw", "time_min", "companion", "preferred_activity", "mood")} | {
            "mandatory_fields": sorted(req["mandatory"]), "cost_basis": "per_person"}

    if daily:
        from service.reading_content import compose_reading
        from service.reading_texts import TOPIC
        data = compose_reading("comfort", ai_payload, "basic")
        card = cards[0]
        data.update(title=f"오늘의 연애 타로 · {card['name_ko']}",
                    summary=f"오늘은 '{card['meaning']}'의 관점으로 관계를 돌아보세요.",
                    message=f"{card['name_ko']}의 상징({', '.join(card['symbols_ko'][:2])})을 보며, 오늘 내가 관계에서 소중히 여기고 싶은 것을 떠올려 보세요.",
                    small_action="오늘 고마웠던 일 하나를 떠올리고, 전하고 싶다면 짧은 감사의 말을 건네 보세요.")
        topic = TOPIC.get(card["theme"], "오늘 관계에서 가장 마음에 남은 순간은 무엇인지")
        question = f"요즘의 관계를 떠올리며 {topic} 생각해 보세요."
        entry = card_data.knowledge().get(card["card_id"])
        if entry:
            data.update(summary=entry[card["orientation"]],
                        message=entry["topics"]["위로"],
                        small_action="잠시 멈춰 이 질문에 한 문장으로 답해 보세요. " + entry["topics"]["돌아보기"])
            question = entry["topics"]["돌아보기"]
        data["reflection_questions"] = [question]
        data.update(synthesis="오늘의 카드 상징을 내 일상에 비추어 보고, 와닿는 부분만 가볍게 가져가세요.",
                    perspective="카드는 하루를 결정하지 않아요. 오늘의 선택은 나에게 있어요.",
                    actions=[data["small_action"]])
        data = validate_ai("comfort", ReadingAIResult.model_validate(data), cards, None)
        source, error = "rules", None
        body["daily"] = True
    elif kind == "love" and sit.get("contact_boundary") == "no_contact":
        # 명시된 거절은 생성형 응답이 재해석하지 않도록 전체 안내를 규칙으로 제공한다.
        from service.reading_content import compose_reading
        data = validate_ai(kind, ReadingAIResult.model_validate(compose_reading(kind, ai_payload)), cards, candidates)
        source, error = "rules", None
    else:
        data, source, error = run_ai(kind, ai_payload, cards, candidates)
    if kind == "date":
        try:
            body["date"] = date_output(data, candidates, repo, query, names, cards, dynamic, req)
        except AICallError as e:
            from service.reading_content import compose_reading

            data = validate_ai(kind, ReadingAIResult.model_validate(compose_reading(kind, ai_payload, "basic")), cards, candidates)
            body["date"] = date_output(data, candidates, repo, query, names, cards, dynamic, req)
            source, error = "fallback", error_payload("AI_CALL_ERROR", ai_flow.FALLBACK_MESSAGE, e.details())
        if req.get("outing"):
            body["date"]["outing"] = req["outing"]
        body["date"].update(place_search.search_info(req))
        body["date"].update(place_search.enrich(req,body["date"]["course"]))
    if not daily and source != "rules":
        from service.reading_content import comfort_style
        listening = ((kind == "love" and sit.get("help_goal") == "comfort") or
                     (kind == "comfort" and comfort_style(ai_payload) in ("listen", "empathy")))
        if listening:
            body["listening"] = True
            data.update(reflection_questions=[], conversation_examples=[])
            if kind == "love":
                data.update(actions=[], draft=None)
    reading = {k: v for k, v in data.items() if k not in ("plan", "course_id", "activity_picks", "date_theme", "conversation_topics")}
    body.update(ai_source=source, source_label=SOURCE_LABELS[source], fallback_used=source == "fallback", reading=reading, error=error)
    if daily:
        body["source_label"] = "오늘의 기본 카드 메시지예요. AI를 호출하지 않아요."
    elif kind == "love" and sit.get("contact_boundary") == "no_contact":
        body["source_label"] = "연락 자제 요청을 존중하는 기본 안내예요. AI를 호출하지 않아요."
    if not daily:
        from service.conversation import card_limit, start
        body["conversation_token"] = start(ai_payload, data, source)
        body["conversation_card_limit"] = card_limit(kind)
    return 200, body
