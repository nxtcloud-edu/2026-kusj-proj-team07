"""규칙 기반 개인화 문장 구성.

외부 AI 없이 동작한다. Stub 클라이언트("full")와 AI 실패 시 대체 응답("basic")이 함께 쓴다.
입력은 AI에 보내는 것과 같은 허용 목록 payload이며, 고민 원문은 문장에 옮겨 적지 않는다.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from service import characters
from service.tendency_core import AXIS_ORDER, DATA_DIR

ORIENTATION_KO = {"upright": "정방향", "reversed": "역방향"}
DEFAULT_NAME = "나만의 타로"


@lru_cache(maxsize=1)
def content() -> dict[str, Any]:
    return json.loads((DATA_DIR / "content_ko.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def service_options() -> dict[str, Any]:
    return json.loads((DATA_DIR / "service_options.json").read_text(encoding="utf-8"))


def axis_profile(type_code: str | None, scores: dict | None) -> list[dict]:
    """축마다 사용자 방향, 그 방향의 점수, 우세 폭(margin = 내 방향 - 반대 방향)."""
    if not type_code or not scores:
        return []
    out = []
    for i, axis in enumerate(AXIS_ORDER):
        letter = type_code[i]
        axis_scores = scores.get(axis, {})
        mine = int(axis_scores.get(letter, 0))
        total = sum(int(v) for v in axis_scores.values())
        out.append({"axis": axis, "letter": letter, "score": mine, "margin": mine - (total - mine)})
    return out


def strength_word(margin: int) -> str:
    return "뚜렷하게" if margin >= 3 else "살짝"


def strongest(axes: list[dict]) -> dict | None:
    return max(axes, key=lambda a: a["margin"]) if axes else None  # 동률이면 앞 축(E, R, X)


def _emotion(name: str | None) -> dict:
    emotions = content()["emotions"]
    return emotions.get(name or "", emotions["기타"])


def _card_line(card: dict | None) -> str | None:
    if not card:
        return None
    theme = content()["themes"].get(card.get("theme") or "", content()["themes"]["reflection"])
    orientation = ORIENTATION_KO.get(card.get("orientation", ""), card.get("orientation", ""))
    meaning = card.get("meaning") or "카드의 기본 의미 정보가 아직 없어요."
    return (f"오늘의 상황 카드 · {card.get('name_ko', '카드')} ({orientation}): {meaning} "
            f"{theme['line']} 정답이 아니라 돌아볼 질문으로만 받아들여 주세요.")


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def compose_cheer(payload: dict[str, Any], detail: str = "full") -> dict[str, str]:
    name = payload.get("character_name") or DEFAULT_NAME
    emo = _emotion(payload.get("emotion"))
    directions = content()["directions"]
    axes = axis_profile(payload.get("type_code"), payload.get("tendency_scores"))
    if detail == "basic" or not axes:
        message = f"{name} 캐릭터인 당신, 지금 {emo['phrase']}이 드는군요. {emo['cheer']}"
        return {"message": _clip(message, 500), "small_action": _clip(emo["action"], 300)}

    top = strongest(axes)
    d = directions[top["letter"]]
    message = (f"{name} 캐릭터인 당신에게. {emo['cheer']} {d['cheer']} "
               f"성향 점수에서는 '{d['label']}'인 모습이 {strength_word(top['margin'])} 나타났어요.")
    card = payload.get("card")
    if card:
        theme = content()["themes"].get(card.get("theme") or "", content()["themes"]["reflection"])
        message += f" 오늘의 상황 카드 테마 · {theme['label']}: {theme['line']}"
    if payload.get("worry"):
        message += " " + content()["worry_note"]
    x_letter = axes[2]["letter"]
    action = f"{emo['action']} 여유가 생기면 이것도 좋아요: {directions[x_letter]['action']}"
    return {"message": _clip(message, 500), "small_action": _clip(action, 300)}


def compose_advice(payload: dict[str, Any], detail: str = "full") -> dict[str, Any]:
    name = payload.get("character_name") or DEFAULT_NAME
    emo = _emotion(payload.get("emotion"))
    c = content()
    status = c["relationship_statuses"].get(payload.get("relationship_status") or "", {
        "perspective": "지금은 상대보다 나의 마음을 먼저 살펴보는 것부터 시작해 보세요.",
        "method": "하고 싶은 말을 한 문장으로 정리해 보는 것부터 시작해 보세요.",
    })
    card_line = _card_line(payload.get("card"))
    axes = axis_profile(payload.get("type_code"), payload.get("tendency_scores"))
    p_status = f"{status['perspective']} {emo['validation']}"

    if detail == "basic" or not axes:
        methods = [status["method"]]
        if axes:
            methods.insert(0, c["directions"][axes[0]["letter"]]["method"])
        return {
            "perspectives": [_clip(f"지금 {emo['phrase']}이 드는군요. {p_status}", 300)],
            "conversation_methods": [_clip(m, 300) for m in methods[:2]],
            "message": _clip(f"{name} 캐릭터에게 맞춘 기본 조언이에요. {c['closing']}", 500),
            "card_insight": _clip(card_line, 300) if card_line else None,
        }

    d_e = c["directions"][axes[0]["letter"]]
    d_r = c["directions"][axes[1]["letter"]]
    p_self = (f"{name} 캐릭터는 '{d_e['label']}'이에요(성향 점수에서 {strength_word(axes[0]['margin'])} 나타났어요). "
              f"{d_e['perspective']}")
    third = card_line or f"'{d_r['label']}'인 점도 함께 살펴보세요. {d_r['perspective']}"
    character = characters.character_by_id(payload.get("character_id") or "") or {}
    message = f"{character.get('tip', '')} {c['closing']}"
    if payload.get("worry"):
        message += " " + c["worry_note"]
    return {
        "perspectives": [_clip(p, 300) for p in (p_self, p_status, third)],
        "conversation_methods": [_clip(m, 300) for m in (d_e["method"], d_r["method"], status["method"])],
        "message": _clip(message, 500),
        "card_insight": _clip(card_line, 300) if card_line else None,
    }