"""선택형 심화 관계 프로필(rp-1.0.0). 사용자가 직접 알려 주는 선호이며 진단이 아니다.

답하지 않은 문항은 비워 두고 추론하지 않는다. 기본 캐릭터 결정에는 쓰지 않는다.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from service.tendency_core import DATA_DIR

VERSION = "rp-1.0.0"
NEUTRAL = {"depends", "unsure"}  # 상담에서 특정 방향으로 쓰지 않는 답


@lru_cache(maxsize=1)
def questions() -> dict[str, Any]:
    return json.loads((DATA_DIR / "deep_questions.json").read_text(encoding="utf-8"))


def options_by_question() -> dict[str, set[str]]:
    return {q["id"]: {o["id"] for o in q["options"]} for q in questions()["questions"]}


def problems(rp: Any) -> list[str]:
    if rp is None:
        return []
    if not isinstance(rp, dict) or set(rp) - {"version", "answers"}:
        return ["relationship_profile_format"]
    if rp.get("version") != VERSION:
        return ["relationship_profile_version"]
    answers = rp.get("answers", {})
    if not isinstance(answers, dict):
        return ["relationship_profile_answers"]
    allowed = options_by_question()
    out = []
    for qid, value in answers.items():
        if qid not in allowed or not isinstance(value, str) or value not in allowed[qid]:
            out.append(f"relationship_profile_value:{str(qid)[:10]}")
    return out


def summary(rp: dict | None) -> dict[str, Any]:
    """AI 입력용: 답한 문항만 {영역: [{질문 목적, 답}]}으로. 상황에 따라 다름/모름은 그대로 전달한다."""
    if not rp:
        return {}
    answers = rp.get("answers", {})
    out: dict[str, list] = {}
    for q in questions()["questions"]:
        value = answers.get(q["id"])
        if value is None:
            continue
        text = next(o["text_ko"] for o in q["options"] if o["id"] == value)
        out.setdefault(q["area"], []).append({"question_id": q["id"], "topic": q["purpose"], "answer_id": value, "answer_ko": text})
    return out


def answer(rp: dict | None, qid: str) -> str | None:
    value = (rp or {}).get("answers", {}).get(qid)
    return None if value in NEUTRAL else value