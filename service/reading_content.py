"""규칙 기반 타로 리딩 구성(Stub 시연과 AI 실패 시 대체 결과).

카드 의미와 상징, 배열 위치의 역할, 성향 축별 선택 분포, 심화 관계 프로필, 현재 상황을 조합한다.
고민 원문은 문장에 옮겨 적지 않는다. 미래나 상대의 마음을 단정하는 표현을 쓰지 않는다.
"""
from __future__ import annotations

from typing import Any
from math import ceil

from service import reading_texts as T
from service.content import _clip, content

def _emo(name: str | None) -> dict:
    emotions = content()["emotions"]
    return emotions.get(name or "", emotions["기타"])


def _dir(letter: str) -> dict:
    return content()["directions"][letter]


def _theme_label(theme: str) -> str:
    return content()["themes"].get(theme, content()["themes"]["reflection"])["label"]


def _rp(payload: dict, qid: str) -> str | None:
    """심화 프로필 답. 답하지 않았거나 '상황에 따라 다름/모름'이면 None(추론하지 않는다)."""
    for items in (payload.get("relationship_profile") or {}).values():
        for item in items:
            if item["question_id"] == qid and item["answer_id"] not in ("depends", "unsure"):
                return item["answer_id"]
    return None


def axes(payload: dict) -> list[dict]:
    return payload.get("user", {}).get("axes", [])


def strongest(payload: dict) -> dict | None:
    a = axes(payload)
    return max(a, key=lambda x: (2 * x["count"] - x["of"])) if a else None


def axis_line(ax: dict) -> str:
    lean = "뚜렷한" if 2 * ax["count"] - ax["of"] >= 3 else "살짝 기운"
    return f"'{_dir(ax['letter'])['label']}' 쪽으로 {lean} 편이에요({ax['of']}문항 중 {ax['count']}번 선택)"


def card_name(c: dict) -> str:
    return f"{c['name_ko']}({c['orientation_ko']})"


def card_symbol(c: dict) -> str:
    symbols = c.get("symbols_ko") or []
    return _clip(", ".join(symbols[:3]) if symbols else c["meaning"], 200)


def card_interpretation(c: dict, payload: dict) -> str:
    symbol = (c.get("symbols_ko") or [c["meaning"]])[0]
    scene = T.LENSES.get(c["name_ko"], {
        "rest":"지금 결론을 미뤄도 되는 일은 무엇일까요?",
        "reflection":"직접 묻기 전에 이미 결론 내린 부분이 있을까요?",
        "conversation":"말로 확인하지 않은 기대가 있나요?",
        "romance":"내가 원하는 친밀감은 어느 정도인가요?",
        "adventure":"부담 없이 시도할 수 있는 작은 변화는 무엇일까요?",
    }.get(c["theme"],"지금 내가 정할 수 있는 것은 무엇일까요?"))
    if payload.get("reading_kind")=="comfort" and comfort_style(payload) in ("listen","empathy"):
        scene = "당장 이 그림에서 답을 찾을 필요는 없어요. 지금 느끼는 감정만으로도 충분해요."
    direction = "역방향이라면 이 관점이 오히려 부담이 되는 순간도 살펴볼 수 있어요." if c["orientation"]=="reversed" else ""
    text = (f"{c['position_name']} · {card_name(c)}의 ‘{symbol}’. {scene} "
            f"이 자리에서 생각할 주제는 ‘{c['position_role']}’예요. {direction}")
    motif = focus_symbol(c)
    if motif:
        text = f"{c['position_name']} · {card_name(c)}. {motif['observation']} {motif['modern']} "
        if payload.get("reading_kind")=="comfort" and comfort_style(payload) in ("listen","empathy"):
            text += "이 그림이 지금 마음과 다르게 느껴져도 괜찮아요. 아무 답을 내놓지 않아도 돼요."
        elif payload.get("situation",{}).get("contact_boundary")=="no_contact":
            text += "상대가 요청한 거리는 그대로 두고, 내 쪽에서 돌볼 수 있는 부분을 살펴보세요."
        else:
            text += motif["relationship"]
        if c["orientation"]=="reversed":
            from service.cards import knowledge
            text += " " + knowledge()[c["card_id"]]["reversed"]
    return _clip(text.strip(),400)


def focus_symbol(card):
    from service.cards import verified_symbols
    symbols = verified_symbols(card["card_id"])
    if not symbols:
        return None
    role = card.get("position_key")
    choices = {
        "challenge": ("jugs", "animals", "gaze", "chain", "rider", "crown", "staff"),
        "message": ("stance", "face", "peak", "torch", "sun", "fall", "cups"),
        "direction": ("bird", "path", "trees", "horns", "rose", "bolt", "lion"),
    }
    return next((s for s in symbols if s["symbol_id"] in choices.get(role, ())), symbols[0])


def connection(cards: list[dict]) -> str | None:
    if len(cards)<2:
        return None
    a,b,c = cards
    frame = ("두 카드가 같은 방향을 가리켜도 중간에 점검할 부분이 있어요."
             if a["theme"]==c["theme"] else "처음의 바람과 마지막에 취할 행동은 다를 수 있어요.")
    return _clip(f"{frame} {a['name_ko']}의 ‘{a['meaning']}’에서 {c['name_ko']}의 ‘{c['meaning']}’까지, "
                 f"중간에 놓인 {card_name(b)}의 관점은 ‘{b['meaning']}’이에요. "
                 f"{b['position_name']}에서 한 번 멈춘다면 마지막 선택이 어떻게 달라질까요?",400)


def comfort_style(payload: dict) -> str:
    """현재 요청 > 저장된 심화 프로필 > 중립적 공감. 표현 축으로 추정하지 않는다."""
    requested = (payload.get("situation") or {}).get("comfort_style")
    if requested in T.COMFORT:
        return requested
    saved = _rp(payload, "d3")
    if saved in T.COMFORT:
        return saved
    return "empathy"  # 감정 표현 축으로 듣고 싶은 위로 방식을 추측하지 않는다.


def synthesis(kind: str, cards: list[dict], payload: dict) -> str:
    user = payload.get("user", {})
    ax = axes(payload)
    who = f"{user.get('character_name', '나만의')} 캐릭터인 당신은 " + (axis_line(ax[0]) if ax else "자신만의 속도가 있는 편이에요") + "." if ax else "지금 선택한 카드와 적어 준 상황을 바탕으로 살펴볼게요."
    if kind == "love":
        text = (f"{who} {cards[0]['position_name']} 자리의 {card_name(cards[0])}, {cards[1]['position_name']} 자리의 {card_name(cards[1])}, {cards[2]['position_name']} 자리의 {card_name(cards[2])} 카드를 이어 보면, "
                f"지금의 마음에서 출발해 어려움을 이해하고 '{_theme_label(cards[2]['theme'])}' 쪽으로 한 걸음 옮겨 보는 흐름으로 읽혀요. "
                "이 흐름은 정해진 결과가 아니라 내가 고를 수 있는 하나의 방향이에요.")
    elif kind == "comfort":
        text = (f"{who} 오늘의 카드인 {card_name(cards[0])} 카드는 '{_theme_label(cards[0]['theme'])}'의 관점으로 "
                f"{_emo((payload.get('situation') or {}).get('emotion'))['phrase']}을 바라보게 해요.")
    else:
        text = (f"{who} 분위기 자리의 {card_name(cards[0])}, 경험 자리의 {card_name(cards[1])}, 마무리 자리의 {card_name(cards[2])} 카드가 "
                f"'{T.DATE_THEME.get(cards[0]['theme'], '함께하는 하루')}'의 흐름을 그려요.")
    return _clip(text, 600)

def _letter(payload: dict, i: int, default: str) -> str:
    ax = axes(payload)
    return ax[i]["letter"] if len(ax) > i else default


def perspective(kind: str, payload: dict) -> str:
    if kind == "comfort":
        return T.COMFORT[comfort_style(payload)]["opener"]
    value, security = _rp(payload, "d5"), _rp(payload, "d4")
    if value in T.VALUES:
        return T.VALUES[value]
    if security in T.SECURITY:
        return T.SECURITY[security]
    if not axes(payload):
        return "내가 관찰한 사실과 바라는 마음을 구분하고, 서로 편안한 속도를 대화로 확인해 보세요."
    return _dir(_letter(payload, 1, "T"))["perspective"]


def actions(kind: str, payload: dict) -> list[str]:
    sit = payload.get("situation") or {}
    if kind == "comfort":
        return [T.COMFORT[comfort_style(payload)]["action"]]
    if not axes(payload):
        return ["서로 원하는 것 한 가지씩을 말하고, 부담 없는 작은 행동부터 함께 정해 보세요."]
    if kind == "date":
        return [_dir(_letter(payload, 2, "N"))["action"]]
    conflict, reconnect = _rp(payload, "d1"), _rp(payload, "d2")
    out = [T.CONFLICT[conflict]["method"] if conflict in T.CONFLICT else _dir(_letter(payload, 0, "D"))["method"],
           T.RECONNECT[reconnect] if reconnect in T.RECONNECT else _dir(_letter(payload, 1, "T"))["method"]]
    status = content()["relationship_statuses"].get(sit.get("relationship_status") or "")
    if status:
        out.append(status["method"])
    return out


def conversation_examples(payload: dict) -> list[str]:
    conflict = _rp(payload, "d1")
    out = [T.CONFLICT[conflict]["example"]] if conflict in T.CONFLICT else []
    if _letter(payload, 0, "D") == "D":
        out.append("\"요즘 내가 느낀 걸 솔직하게 말해 보고 싶어. 잠깐 들어 줄 수 있어?\"")
    else:
        out.append("\"생각을 좀 정리해 봤는데, 천천히 이야기해 봐도 될까?\"")
    return out[:3]


def compose_reading(kind: str, payload: dict, detail: str = "full") -> dict[str, Any]:
    cards = payload["cards"]
    sit = payload.get("situation") or {}
    out: dict[str, Any] = {
        "title": _clip(f"'{_theme_label(cards[-1]['theme'])}'로 이어지는 관계의 흐름" if kind == "love"
                       else (f"오늘의 메시지 · {cards[0]['name_ko']}" if kind == "comfort"
                             else T.DATE_THEME.get(cards[0]["theme"], "함께하는 하루")), 60),
        "summary": _clip(f"{payload['spread']['name_ko']} 배열로 " + ("적어 준 질문과 " if sit.get("question") or sit.get("worry") else "")
                         + "지금의 마음을 살펴본 리딩이에요.", 300),
        "cards": [{"position": c["position"], "card_id": c["card_id"], "symbol": card_symbol(c),
                   "interpretation": card_interpretation(c, payload)} for c in cards],
        "connection": connection(cards),
        "synthesis": synthesis(kind, cards, payload),
        "perspective": _clip(perspective(kind, payload), 300),
        "actions": [_clip(a, 200) for a in actions(kind, payload)][:3],
        "reflection_questions": [T.REFLECTION[c["position_key"]] for c in cards][:3],
    }
    for c, item in zip(cards, out["cards"]):
        motif = focus_symbol(c)
        if motif:
            item.update(symbol_id=motif["symbol_id"], symbol=motif["name"])
    topic = payload.get("topic")
    if topic:
        out["title"] = _clip(f"{topic['name_ko']} · {cards[-1]['name_ko']} 카드의 관점", 60)
        out["summary"] = _clip(topic["question"] + " " + topic["action"], 300)
        out["actions"] = [topic["action"]] + out["actions"][:2]
        out["reflection_questions"] = [p["role"] + " — 나에게는 어떤 의미일까요?" for p in topic["positions"]]
    if detail == "basic":
        out["actions"] = out["actions"][:1]
        out["reflection_questions"] = out["reflection_questions"][:1]
    if kind == "love":
        from service.reading_guidance import love_guidance
        out.update(love_guidance(payload))
        if sit.get("contact_boundary") != "no_contact" and (payload.get("topic") or {}).get("id") not in ("breakup", "new"):
            conflict = _rp(payload, "d1")
            if conflict in T.CONFLICT and not out["conversation_examples"][0].startswith("나에게"):
                out["actions"].append(T.CONFLICT[conflict]["method"])
                out["conversation_examples"].append(T.CONFLICT[conflict]["example"])
        out["synthesis"] = (f"{cards[1]['position_name']}에 놓인 {card_name(cards[1])}의 ‘{cards[1]['meaning']}’을 "
                            "상대의 의도와 분리해서 볼 수 있어요. 직접 들은 말과 그 뒤에 내가 예상한 일을 구분해 보세요.")
        if sit.get("contact_boundary")!="no_contact" and (topic or {}).get("id") in ("crush","contact"):
            out["synthesis"] = (f"{cards[0]['name_ko']}에서 읽은 ‘{cards[0]['meaning']}’은 내 기대를 알아차리는 단서예요. "
                                "연락을 한 번 먼저 했다는 사실과 앞으로도 나만 애써야 한다는 예상은 달라요. "
                                "약속이 어려울 때 상대도 다른 날을 제안하는지처럼 직접 확인할 수 있는 반응을 기준으로 삼아 보세요.")
        if axes(payload):
            out["synthesis"] += f" 저장된 캐릭터는 {payload['user'].get('character_name', '')}이며, 질문지에서는 " + axis_line(axes(payload)[0]) + ". 현재 상황에서 원하는 방식이 다르면 그것을 우선해도 돼요."
        if sit.get("contact_boundary") == "no_contact":
            out["perspective"] = "그리운 마음은 표현할 수 있지만, 상대가 연락을 원치 않는다는 사실을 바꾸지는 않아요. 지금은 상대에게 설명하거나 설득하는 대화보다 내 마음을 돌보는 쪽에 집중해 보세요."
    elif kind == "comfort":
        out["message"] = _clip(f"지금 선택한 감정은 '{sit.get('emotion') or '기타'}'네요. "
                               f"{T.COMFORT[comfort_style(payload)]['opener']} "
                               f"{cards[0]['name_ko']}의 상징인 '{cards[0]['meaning']}'은 마음을 살펴볼 관점일 뿐, 감정의 원인이나 상대의 마음을 알려 주지는 않아요. 맞지 않는 부분은 받아들이지 않아도 괜찮아요.", 500)
        out["small_action"] = _clip(T.COMFORT[comfort_style(payload)]["action"], 200)
        if comfort_style(payload)=="empathy":
            out["small_action"]="원한다면 그 마음 그대로 잠시 머물러도 돼요. 지금 아무것도 해결하지 않아도 괜찮아요."
        if comfort_style(payload) in ("listen","empathy"):
            out.update(summary=T.COMFORT[comfort_style(payload)]["opener"], actions=[out["small_action"]],
                       synthesis="지금 이 감정에 꼭 이유를 붙이거나 바로 결론을 낼 필요는 없어요.",
                       reflection_questions=["말을 더 하고 싶을 때, 어떤 마음을 먼저 알아주었으면 하나요?"])
    else:
        out.update(pick_date(payload))
        if out["plan"]:
            out["title"] = out["date_theme"]
            out["summary"] = "오늘의 순서 · " + payload["date_candidates"]["courses"][0]["name_ko"]
            out["actions"] = ["서로 하고 싶은 활동 하나와 생략해도 괜찮은 활동 하나를 먼저 골라 보세요."]
    return out

def pick_date(payload: dict) -> dict[str, Any]:
    """검증된 후보(date_candidates) 안에서만 코스와 활동을 고른다. 새 장소나 가격을 만들지 않는다."""
    cards = payload["cards"]
    cand = payload.get("date_candidates") or {"courses": [], "activities": []}
    card_themes = [c["theme"] for c in cards]
    course = None
    if cand["courses"]:
        course = cand["courses"][0]
    pool = course["steps"] if course else []
    picks = []
    for index, c in enumerate(cards):
        # 2개 활동에는 0,1,1로 관점을 연결한다. 이미 끝난 활동을 일정 뒤에 추가하지 않는다.
        step_index = ceil(index * (len(pool) - 1) / max(1, len(cards) - 1)) if pool else 0
        match = pool[step_index] if pool else None
        if not match:
            continue
        picks.append({"position": c["position"], "activity_id": match["id"],
                      "reason": _clip(f"{c['position_name']} · {card_name(c)}: {card_symbol(c)}에서 떠올린 {_theme_label(c['theme'])}을 {match['name_ko']}에 연결해 보세요. {match.get('mission', '')}", 200)})
    topics = [f"{T.TOPIC[t]} 이야기해 보기" for t in dict.fromkeys(card_themes) if t in T.TOPIC][:3]
    prefs = payload.get("preferences",{})
    theme = T.DATE_THEME.get(cards[0]["theme"], "함께하는 하루")
    plan = None
    if course and course["id"].startswith("dyn2_"):
        plan = [dict(activity_id=s["id"],keyword=(s["keywords"] or [""])[0],stay_min=s["duration_min"],
                     cost_krw=s["max_cost_krw"],mission=s["mission"]) for s in pool]
        theme = " · ".join(filter(None,[prefs.get("stage"),prefs.get("goal"),theme]))
    return {"plan":plan, "date_theme": theme, "course_id": course["id"] if course else None,
            "activity_picks": picks, "conversation_topics": topics or ["오늘 가장 좋았던 순간 이야기해 보기"]}
