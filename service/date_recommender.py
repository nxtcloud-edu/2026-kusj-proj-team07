"""규칙 기반 데이트 코스 추천 (AI를 쓰지 않는다).

우선순위(design.md, Requirement 7.2)
1. 필수 조건: 1인당 예산, 이동 시간을 포함한 총 시간, 지정한 동행, 사용자가 필수로 표시한 활동·분위기
   -> 하나라도 어기면 후보에서 제외한다. 사용자 동의 없이 완화하지 않는다.
2. 이번에 요청한 활동(A)과 분위기(B)
3. 저장된 활동 선호(C1)와 성향 점수(C2: 코스 성향 태그와 겹치는 내 방향 문자의 점수 합)
4. 상황별 카드 테마(D)
정렬: (A, B, C1, C2, D) 내림차순, 이후 1인당 비용 오름차순, id 오름차순.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from service.catalog import Activity, CatalogRepository, Course
from service.content import content
from service.tendency_core import AXIS_ORDER

MAX_ACTIVITIES = 5
MAX_COURSES = 3


@dataclass(frozen=True)
class DateQuery:
    budget_krw: int
    time_min: int
    type_code: str
    tendency_scores: dict
    activity_preferences: tuple[str, ...] = ()
    companion: str | None = None
    preferred_activity: str | None = None
    mood: str | None = None
    mandatory: frozenset[str] = field(default_factory=frozenset)  # preferred_activity, mood (동행은 지정하면 항상 필수)
    card_theme: str | None = None
    card_themes: tuple[str, ...] = ()  # 데이트 리딩의 세 장 테마(가장 낮은 우선순위)

    prefer_meal: bool = False

    @property
    def themes(self) -> set[str]:
        return set(self.card_themes) or ({self.card_theme} if self.card_theme else set())


def _view(item: Activity | Course) -> dict[str, Any]:
    if isinstance(item, Course):
        return {"cost": item.cost_per_person_krw, "duration": item.duration_min, "companions": item.companion_types,
                "moods": item.mood_tags, "types": item.activity_types, "traits": item.trait_tags, "themes": item.theme_tags}
    return {"cost": item.cost_per_person_krw, "duration": item.duration_min, "companions": set(item.companion_types),
            "moods": set(item.mood_tags), "types": {item.activity_type}, "traits": set(item.trait_tags), "themes": set(item.theme_tags)}


def violations(item: Activity | Course, q: DateQuery, *, check_budget_time: bool = True) -> list[str]:
    v = _view(item)
    out = []
    if check_budget_time and v["cost"] > q.budget_krw:
        out.append("budget")
    if check_budget_time and v["duration"] > q.time_min:
        out.append("time")
    if q.companion and q.companion not in v["companions"]:
        out.append("companion")
    if "preferred_activity" in q.mandatory and q.preferred_activity and q.preferred_activity not in v["types"]:
        out.append("preferred_activity")
    if "mood" in q.mandatory and q.mood and q.mood not in v["moods"]:
        out.append("mood")
    return out


def _letter_scores(q: DateQuery) -> dict[str, int]:
    if not q.type_code:
        return {}  # 게스트는 성향 점수를 만들어 내지 않는다
    return {q.type_code[i]: int(q.tendency_scores[axis][q.type_code[i]]) for i, axis in enumerate(AXIS_ORDER)}


def rank_parts(item: Activity | Course, q: DateQuery) -> dict[str, int]:
    v = _view(item)
    letters = _letter_scores(q)
    return {
        "A": int(bool(q.preferred_activity) and q.preferred_activity in v["types"]),
        "B": int(bool(q.mood) and q.mood in v["moods"]),
        "C1": len(set(q.activity_preferences) & v["types"]),
        "C2": sum(score for letter, score in letters.items() if letter in v["traits"]),
        "D": len(q.themes & v["themes"]),
    }


def sort_key(item: Activity | Course, q: DateQuery) -> tuple:
    p = rank_parts(item, q)
    return (-p["A"], -p["B"], -int(q.prefer_meal and "food" in _view(item)["types"]), int(isinstance(item, Course) and len(item.steps) == 1), -p["C1"], -p["C2"], -p["D"], _view(item)["cost"], item.id)


def _reasons(item, q: DateQuery, names: dict[str, dict[str, str]]) -> list[str]:
    p = rank_parts(item, q)
    v = _view(item)
    out = []
    if p["A"]:
        out.append(f"요청한 활동({names['activity'].get(q.preferred_activity, q.preferred_activity)})이 들어 있어요.")
    if p["B"]:
        out.append(f"원하는 분위기({names['mood'].get(q.mood, q.mood)})와 어울려요.")
    if p["C1"]:
        liked = [names["activity"].get(a, a) for a in q.activity_preferences if a in v["types"]]
        out.append(f"저장한 활동 선호({', '.join(liked)})와 맞아요.")
    directions = content()["directions"]
    matched = [letter for letter in q.type_code if letter in v["traits"]]
    if matched:
        out.append("성향과 어울려요: " + ", ".join(directions[m]["label"] for m in matched[:2]) + ".")
    if p["D"]:
        matched_themes = [names['theme'].get(t, t) for t in sorted(q.themes & v["themes"])]
        out.append(f"카드 테마({', '.join(matched_themes)})와 어울려요.")
    return out


def _activity_out(a: Activity, q: DateQuery, names) -> dict[str, Any]:
    return {"id": a.id, "name_ko": a.name_ko, "kind_ko": a.kind_ko, "activity_type": a.activity_type,
            "cost_per_person_krw": a.cost_per_person_krw, "duration_min": a.duration_min,
            "description": a.description, "reasons": _reasons(a, q, names)}


def _course_out(c: Course, q: DateQuery, names) -> dict[str, Any]:
    return {"id": c.id, "name_ko": c.name_ko,
            "steps": [{"id": s.id, "name_ko": s.name_ko, "kind_ko": s.kind_ko, "cost_per_person_krw": s.cost_per_person_krw,
                       "duration_min": s.duration_min, "description": s.description} for s in c.steps],
            "travel_min": list(c.travel_min), "travel_min_total": c.travel_total_min,
            "total_cost_per_person_krw": c.cost_per_person_krw, "total_duration_min": c.duration_min,
            "reasons": _reasons(c, q, names)}


def recommend(repo: CatalogRepository, q: DateQuery, names: dict[str, dict[str, str]]) -> dict[str, Any]:
    activities = sorted((a for a in repo.list_activities() if not violations(a, q)), key=lambda a: sort_key(a, q))
    courses = sorted((c for c in repo.list_courses() if not violations(c, q)), key=lambda c: sort_key(c, q))
    notes: list[str] = []
    if q.preferred_activity and "preferred_activity" not in q.mandatory and courses and not rank_parts(courses[0], q)["A"]:
        notes.append("요청한 활동이 들어간 코스는 조건 안에서 찾지 못해, 다른 조건에 맞는 코스를 먼저 보여 드려요.")
    closest = None
    if not courses:
        # 예산·시간 외 필수 조건은 지키는 코스 중 가장 가까운 것을 안내만 한다(자동 완화 없음).
        others = [c for c in repo.list_courses() if not violations(c, q, check_budget_time=False)]
        if others:
            best = min(others, key=lambda c: (max(0, c.cost_per_person_krw - q.budget_krw) / 10000 + max(0, c.duration_min - q.time_min) / 60, c.id))
            closest = {"name_ko": best.name_ko, "total_cost_per_person_krw": best.cost_per_person_krw, "total_duration_min": best.duration_min}
    if not courses:
        if closest:
            gaps = []
            extra = closest["total_cost_per_person_krw"] - q.budget_krw
            minutes = closest["total_duration_min"] - q.time_min
            if extra > 0:
                gaps.append(f"1인당 {extra:,}원")
            if minutes > 0:
                gaps.append(f"{minutes}분")
            notes.append(f"‘{closest['name_ko']}’에는 " + "과 ".join(gaps) + "이 더 필요해요.")
        else:
            labels = {"companion": "동행", "preferred_activity": "필수 활동", "mood": "필수 분위기"}
            needed = min((violations(c, q, check_budget_time=False) for c in repo.list_courses()), key=len, default=[])
            notes.append("현재 목록에 이 조건 조합이 없어요. " + "·".join(labels[x] for x in needed) + " 선택을 확인해 주세요.")
    return {
        "activities": [_activity_out(a, q, names) for a in activities[:MAX_ACTIVITIES]],
        "courses": [_course_out(c, q, names) for c in courses[:MAX_COURSES]],
        "notes": notes,
        "closest": closest,
        "candidate_course_ids": [c.id for c in courses],
    }