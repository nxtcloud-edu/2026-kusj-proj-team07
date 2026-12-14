"""데이트 코스 추천 요청 처리. AI를 쓰지 않으며 AI 모드와 무관하게 같은 결과를 낸다."""
from __future__ import annotations

from typing import Any

from service import planning
from service import cards, characters, place_search
from service.catalog import CatalogUnavailable, get_repository
from service.content import service_options
from service.date_recommender import DateQuery, recommend
from service.services.cards_input import parse_card_reading
from service.services.cheer import public_card
from service.services.common import (
    SOURCE_LABELS, ServiceError, base_character, check_keys, empty_result, error_payload, error_result,
    load_profile, require_object,
)

SERVICE = "date"
MAX_BUDGET = 1_000_000
MIN_TIME, MAX_TIME = 10, 1440
NO_MATCH_MESSAGE = "조건에 맞는 코스가 없어요. 예산이나 시간을 늘리거나 필수 조건을 줄여 보세요. 조건은 자동으로 바꾸지 않았어요."


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value):
        return None
    return int(value)


def parse_request(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ServiceError("MISSING_FIELD", "예산과 시간을 입력해 주세요.", {"fields": ["budget_krw", "time_min"]})
    check_keys(raw, {"budget_krw", "time_min", "companion", "preferred_activity", "mood", "mandatory_fields", "region", "food", "use_map", "plan_version", "stage", "goal", "outing"}, "request")
    missing = [f for f in ("budget_krw", "time_min") if raw.get(f) in (None, "")]
    if missing:
        raise ServiceError("MISSING_FIELD", "예산과 시간을 입력해 주세요.", {"fields": missing})
    budget, time_min = _int(raw.get("budget_krw")), _int(raw.get("time_min"))
    bad = []
    if budget is None or not 0 <= budget <= MAX_BUDGET:
        bad.append("budget_krw")
    if time_min is None or not MIN_TIME <= time_min <= MAX_TIME:
        bad.append("time_min")
    opts = service_options()
    choices = {
        "companion": {c["id"] for c in opts["companions"]},
        "preferred_activity": characters.allowed_activity_ids(),
        "mood": {m["id"] for m in opts["moods"]},
    }
    choices.update(stage=planning.STAGES, goal=planning.GOALS)
    if raw.get("plan_version","1") not in ("1","2"):
        bad.append("plan_version")
    values = {"dynamic": raw.get("plan_version")=="2" or bool(raw.get("use_map") or raw.get("goal") or raw.get("stage"))}
    for name, allowed in choices.items():
        v = raw.get(name)
        if v in (None, ""):
            values[name] = None
        elif not isinstance(v, str) or v not in allowed:
            bad.append(name)
        else:
            values[name] = v
    mandatory = raw.get("mandatory_fields", [])
    if not isinstance(mandatory, list) or any(m not in ("companion", "preferred_activity", "mood") for m in mandatory):
        bad.append("mandatory_fields")
        mandatory = []
    elif any(values.get(m) is None for m in mandatory):
        bad.append("mandatory_fields")
    if bad:
        raise ServiceError("INVALID_REQUEST", "입력값을 확인해 주세요.", {"fields": bad})
    if "outing" in raw:
        values.update(dynamic=True, outing=planning.outing(raw["outing"], budget, time_min))
    return {**place_search.preferences(raw), "budget_krw": budget, "time_min": time_min, **values, "mandatory": frozenset(mandatory)}


def _names() -> dict[str, dict[str, str]]:
    opts = service_options()
    return {
        "activity": {o["id"]: o["name_ko"] for o in characters.activity_options()["options"]},
        "mood": {m["id"]: m["name_ko"] for m in opts["moods"]},
        "theme": cards.meanings()["themes"],
    }


def preview(raw):
    """카드와 프로필은 순위만 바꾸므로 후보 존재 여부를 무료로 미리 검사한다."""
    try:
        req = parse_request(raw)
        query = DateQuery(budget_krw=req["budget_krw"], time_min=req["time_min"], type_code="",
                          tendency_scores={}, companion=req["companion"], preferred_activity=req["preferred_activity"],
                          mood=req["mood"], mandatory=req["mandatory"], prefer_meal=bool(req["food"]))
        repo = get_repository()
        if req["dynamic"]:
            pool = planning.plans(repo,query,req)
            if pool:
                return 200, {"count":len(pool), "notes":[], "closest":None}
            if req.get("outing") and (req["outing"]["order"] or req.get("food")):
                return 200, {"count":0, "notes":["선택한 순서에 맞추려면 예산이나 시간이 더 필요해요. 활동을 줄여도 좋아요."], "closest":None}
            repo = planning.ConservativeCatalog(repo)
        result = recommend(repo, query, _names())
        return 200, {"count": len(result["candidate_course_ids"]), "notes": result["notes"], "closest": result["closest"]}
    except ServiceError as exc:
        return error_result(SERVICE, exc)
    except CatalogUnavailable:
        return 503, {"error": {"message": "추천 목록을 불러오지 못했어요."}}


def handle(payload: Any) -> tuple[int, dict]:
    try:
        payload = require_object(payload)
        check_keys(payload, {"schema_version", "profile", "request", "card_reading"}, "request")
        profile, character = load_profile(payload)
        req = parse_request(payload.get("request"))
        card = parse_card_reading(payload.get("card_reading"))
    except ServiceError as e:
        return error_result(SERVICE, e)
    try:
        repo = get_repository()
    except CatalogUnavailable:
        return error_result(SERVICE, ServiceError("INTERNAL_ERROR", "추천 카탈로그를 불러오지 못했어요.", status=503))

    query = DateQuery(
        budget_krw=req["budget_krw"], time_min=req["time_min"], type_code=profile.type_code,
        tendency_scores=profile.tendency_scores, activity_preferences=tuple(profile.activity_preferences),
        companion=req["companion"], preferred_activity=req["preferred_activity"], mood=req["mood"],
        prefer_meal=bool(req["food"]), mandatory=req["mandatory"], card_theme=card["theme"] if card else None,
    )
    rec = recommend(repo, query, _names())
    rec.pop("candidate_course_ids")
    result = empty_result(SERVICE)
    result.update(
        success=True,
        ai_source="rules",
        source_label=SOURCE_LABELS["rules"],
        base_character=base_character(character),
        situational_card=public_card(card) if card else None,
        card_drawn=card is not None,
        date={
            **place_search.search_info(req),
            "cost_basis": "per_person",
            "estimates": True,
            "catalog_version": repo.catalog_version(),
            "budget_krw": query.budget_krw,
            "time_min": query.time_min,
            "applied": {"companion": query.companion, "preferred_activity": query.preferred_activity, "mood": query.mood,
                        "mandatory_fields": sorted(query.mandatory | ({"companion"} if query.companion else set())),
                        "activity_preferences": list(query.activity_preferences), "card_theme": query.card_theme},
            "activities": rec["activities"],
            "courses": rec["courses"],
            "notes": rec["notes"],
            "closest": rec["closest"],
            "notice": repo.notice() if rec["courses"] else NO_MATCH_MESSAGE,
        },
        error=None if rec["courses"] else error_payload("NO_MATCH", "조건을 만족하는 코스가 없습니다."),
    )
    return 200, result