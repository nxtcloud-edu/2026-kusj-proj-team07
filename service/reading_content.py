"""규칙 기반 타로 리딩 구성(Stub 시연과 AI 실패 시 대체 결과).

카드 의미와 상징, 배열 위치의 역할, 성향 축별 선택 분포, 심화 관계 프로필, 현재 상황을 조합한다.
고민 원문은 문장에 옮겨 적지 않는다. 미래나 상대의 마음을 단정하는 표현을 쓰지 않는다.
"""
from __future__ import annotations

from typing import Any
from math import ceil

from service import reading_texts as T
from service.content import _clip, content

Q = chr(39)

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


def _final(text: str) -> int | None:
    """마지막 한글 글자의 받침 번호(0=받침 없음, 8=ㄹ). 한글이 없으면 None."""
    for ch in reversed(text.strip(" '‘’\".?!)")):
        if "가" <= ch <= "힣":
            return (ord(ch) - 0xAC00) % 28
        if ch.isdigit():
            return {"0": 4, "1": 8, "3": 1, "6": 1, "7": 8, "8": 8}.get(ch, 0)
    return None


def _batchim(text: str) -> bool | None:
    final = _final(text)
    return None if final is None else final != 0


def josa(text: str, with_final: str, without_final: str) -> str:
    """따옴표·괄호 뒤에서도 받침에 맞는 조사를 붙인다(예: '회복'이에요 / '상태'예요)."""
    final = _final(text)
    if with_final == "으로" and final == 8:  # ㄹ 받침 뒤에는 '로'
        return text + without_final
    return text + (with_final if final != 0 else without_final)


def _first_sentence(text: str) -> str:
    for end in ("요. ", "다. ", ". "):
        if end in text:
            return text[: text.index(end) + len(end) - 1]
    return text


# 이름 때문에 겁먹기 쉬운 카드는 해석 첫머리에서 오해를 먼저 푼다.
FRIGHTENING = {"card:major_13_death", "card:major_15_the_devil", "card:major_16_the_tower"}
SOURCE_LEAD = ("옛 목록", "추가 의미", "Waite", "원전")


def _sentences(text: str) -> list[str]:
    out, buf = [], ""
    for part in (text or "").replace("요. ", "요.\n").replace("다. ", "다.\n").split("\n"):
        if part.strip():
            out.append(part.strip())
    return out


def _meaning_sentence(text: str) -> str:
    """출처 설명이 아닌, 뜻을 말하는 첫 문장."""
    sents = _sentences(text)
    return next((s for s in sents if not s.startswith(SOURCE_LEAD)), sents[0] if sents else "")


def _source_sentence(text: str) -> str:
    return next((s for s in _sentences(text) if s.startswith(SOURCE_LEAD)), "")


def _pack(parts: list[str], limit: int) -> str:
    """앞쪽(중요한) 문장부터 넣고, 한도를 넘는 문장은 통째로 뺀다. 문장 중간에서 자르지 않는다."""
    out = ""
    for p in (x.strip() for x in parts if x and x.strip()):
        trial = f"{out} {p}".strip()
        if len(trial) <= limit:
            out = trial
    return out


def _pack_ranked(items: list[tuple[int, str]], limit: int) -> str:
    """(우선순위, 문장) 목록에서 중요한 문장부터 고르고, 원래 순서대로 이어 붙인다."""
    chosen, used = set(), 0
    for rank, i in sorted((r, i) for i, (r, s) in enumerate(items) if s and s.strip()):
        size = len(items[i][1].strip()) + 1
        if used + size <= limit:
            chosen.add(i)
            used += size
    return " ".join(items[i][1].strip() for i in sorted(chosen))


def _story(c: dict, payload: dict) -> dict | None:
    from service.cards import card_story
    return card_story(c["card_id"], c["orientation"], payload.get("reading_kind"), (payload.get("topic") or {}).get("id"))


def card_interpretation(c: dict, payload: dict) -> str:
    """보이는 것 → 원전 근거 → 카드 안의 역할 → 이번 자리와 방향 → 내 상황 순서로 설명한다."""
    sit = payload.get("situation") or {}
    listen = payload.get("reading_kind") == "comfort" and comfort_style(payload) in ("listen", "empathy")
    no_contact = sit.get("contact_boundary") == "no_contact"
    head = f"{c['position_name']} 자리에 {c['name_ko']} 카드가 {c['orientation_ko']}으로 놓였어요."
    story, motif = _story(c, payload), focus_symbol(c, payload)
    if payload.get("reading_kind") == "love" and (sit.get("worry") or sit.get("question")) and not no_contact:
        if sit.get("help_goal") == "comfort":
            return "이 그림에서 지금의 마음과 닮은 부분만 받아들여도 괜찮아요."
        if story and motif:
            meaning = story.get("misread") if c["card_id"] in FRIGHTENING else story.get("meaning_here")
            return _pack([f"‘{motif['name']}’ · {motif['observation']}",
                          _first_sentence(meaning or c["meaning"])], 400)
        return f"이 자리에서는 ‘{c['meaning']}’이라는 관점이 있어요. 실제 상황과 다르게 느껴지면 이 해석을 내려놓아도 돼요."
    if not story or not motif:
        # 전문 지식이 아직 없는 카드: 요약 의미와 그림 요소 이름만 쓰고 상징 의미를 만들지 않는다.
        symbol = (c.get("symbols_ko") or [None])[0]
        parts = [head, f"이 카드는 보통 {josa(chr(39) + c['meaning'] + chr(39), '으로', '로')} 읽어요.",
                 f"그림에서는 {josa(symbol, '을', '를')} 먼저 찾아보세요." if symbol else "",
                 f"이 자리는 '{c['position_role']}'를 살펴보는 자리예요."]
        if listen:
            parts.append("지금은 이 그림에서 답을 찾지 않아도 괜찮아요.")
        return _pack(parts, 600)
    # 우선순위: 0 꼭 필요, 숫자가 클수록 한도를 넘으면 먼저 뺀다.
    items = [(0, head),
             (1, f"{josa(c['name_ko'], '은', '는')} {josa(story['core'], '이에요.', '예요.')}" if story.get("core") else ""),
             (1, _first_sentence(story.get("misread", "")) if c["card_id"] in FRIGHTENING else ""),
             (0, f"그림에서 {josa(motif['name'], '을', '를')} 보세요. {motif['observation']}"),
             (1, motif.get("waite", "")),
             (3, motif.get("role_in_card", ""))]
    if c["orientation"] == "reversed":
        items.append((2, "역방향으로 나왔어요. " + _meaning_sentence(story.get("meaning_here", ""))))
    if listen:
        items.append((1, "이 그림이 지금 마음과 다르게 느껴져도 괜찮아요. 아무 답을 내놓지 않아도 돼요."))
    elif no_contact:
        items.append((1, "상대가 요청한 거리는 그대로 두고, 내 쪽에서 돌볼 수 있는 부분만 살펴볼게요."))
    elif motif.get("relationship"):
        items.append((2, motif["relationship"]))
    return _pack_ranked(items, 600)


def focus_symbol(card, payload=None):
    """주제·상담 유형에 맞는 상징을 먼저 고른다. 출처 미확인(후대)·의미 없는 항목은 리딩에서 쓰지 않는다."""
    from service.cards import usable, verified_symbols
    symbols = verified_symbols(card["card_id"])
    if not symbols:
        return None
    payload = payload or {}
    keys = [k for k in ((payload.get("topic") or {}).get("id"), payload.get("reading_kind")) if k]
    boundary = (payload.get("situation") or {}).get("contact_boundary")
    candidates = [s for s in symbols if usable(s, boundary)] or symbols
    fits = [s for s in candidates if any(k in (s.get("applies_to") or []) for k in keys)]
    pool = fits or candidates
    choices = {
        "challenge": ("jugs", "animals", "gaze", "chain", "rider", "crown", "staff"),
        "message": ("stance", "face", "peak", "torch", "sun", "fall", "cups"),
        "direction": ("bird", "path", "trees", "horns", "rose", "bolt", "lion"),
    }
    return next((s for s in pool if s["symbol_id"] in choices.get(card.get("position_key"), ())), pool[0])


def connection(cards: list[dict]) -> str | None:
    if len(cards) < 2:
        return None
    a, b, c = cards
    q = lambda x: chr(39) + x["meaning"] + chr(39)
    frame = (f"처음과 마지막 카드가 같은 '{_theme_label(a['theme'])}' 쪽을 가리켜서, 가운데 카드가 그 사이에서 점검할 부분이 돼요."
             if a["theme"] == c["theme"] else "처음과 마지막 카드는 서로 다른 이야기를 해요. 그 차이를 잇는 게 가운데 자리예요.")
    return _pack([f"{josa(a['name_ko'], '은', '는')} {josa(q(a), '을', '를')}, {josa(c['name_ko'], '은', '는')} {josa(q(c), '을', '를')} 말해요.",
                  frame,
                  f"가운데 {b['name_ko']} 카드({b['orientation_ko']})는 {josa(q(b), '으로', '로')} 읽히는데, "
                  f"'{b['position_name']}' 자리에서 이 점을 먼저 짚고 넘어가면 마지막 카드의 이야기가 더 현실적으로 보일 수 있어요."], 600)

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
        story = _story(cards[0], payload)
        if story and story.get("core"):
            text = f"{who} 오늘의 카드는 {cards[0]['orientation_ko']}으로 나온 {cards[0]['name_ko']}, {josa(story['core'], '이에요.', '예요.')} {_meaning_sentence(story.get('meaning_here', ''))}"
        else:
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


def card_conclusion(c: dict, payload: dict) -> str:
    story = _story(c, payload)
    return f"{c['position_name']} 자리의 {c['name_ko']} 카드({c['orientation_ko']})는 {josa(c['meaning'], '으로', '로')} 읽혀요."


def love_synthesis(cards: list[dict], payload: dict, topic: dict | None, sit: dict) -> str:
    from service.reading_guidance import contact_signal
    scene = " ".join(sit.get(k) or "" for k in ("worry", "question")).strip()
    if sit.get("help_goal") == "comfort":
        return "마음을 정리할 시간을 가져도 괜찮아요. 카드의 설명이 지금의 감정보다 앞설 필요는 없어요."
    if sit.get("contact_boundary") == "no_contact":
        return "지금 분명한 건 상대가 거리를 요청했다는 점이에요. 그 경계 안에서 내 마음도 돌볼 수 있어요."
    signal = contact_signal(scene) if (topic or {}).get("id", "free") in ("crush", "contact", "free") else None
    parts = [card_conclusion(c, payload) for c in cards]
    if signal:
        parts = [{"initiative": "먼저 연락하는 부담을 줄이는 것과 상대의 마음을 시험하는 일은 달라요.",
                  "declined": "만남을 피한 이유를 알아내지 못해도 제안을 멈출 수 있어요.",
                  "support": "응원하는 마음을 전하는 것과 그 답으로 호감을 확인하는 일은 구분할 수 있어요."}[signal]]
        if signal == "initiative":
            for c in cards[:2]:
                motif = focus_symbol(c, payload) or {}
                if "contact" in motif.get("applies_to", []) and motif.get("relationship"):
                    parts.append(f"{c['name_ko']}의 ‘{motif['name']}’에서 이런 점을 볼 수 있어요. {motif['relationship']}")
    elif scene:
        parts = ["상대의 의도는 아직 확인되지 않았어요. 지금 원하는 것과 실제로 합의한 것을 따로 생각해 볼 수 있어요."]
    parts.append("세 카드는 지금을 돌아보는 관점이고, 상대의 마음이나 관계의 결과를 알려 주지는 않아요.")
    return _pack(parts, 560)


def compose_reading(kind: str, payload: dict, detail: str = "full") -> dict[str, Any]:
    cards = payload["cards"]
    sit = payload.get("situation") or {}
    out: dict[str, Any] = {
        "title": _clip(josa(chr(39) + _theme_label(cards[-1]['theme']) + chr(39), "으로", "로") + " 이어지는 관계의 흐름" if kind == "love"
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
        motif = focus_symbol(c, payload)
        if motif and sit.get("help_goal") != "comfort":
            item.update(symbol_id=motif["symbol_id"], symbol=motif["name"])
    topic = payload.get("topic")
    if topic:
        out["title"] = _clip(f"{topic['name_ko']} · 세 장의 카드로 본 지금", 60)
    if detail == "basic":
        out["actions"] = out["actions"][:1]
        out["reflection_questions"] = out["reflection_questions"][:1]
    if kind == "love":
        from service.reading_guidance import love_guidance, contact_signal
        out.update(love_guidance(payload))
        scene = " ".join(sit.get(k) or "" for k in ("worry", "question"))
        if sit.get("help_goal") != "comfort" and sit.get("contact_boundary") != "no_contact":
            if contact_signal(scene) == "initiative" and (topic or {}).get("id") in ("contact","crush","free"):
                motif = focus_symbol(cards[0], payload) or {}
                if "contact" in motif.get("applies_to", []) and motif.get("relationship"):
                    out["actions"].append(motif["relationship"])
        if sit.get("help_goal") == "message" and sit.get("contact_boundary") != "no_contact":
            draft = out["conversation_examples"][0]
            if not draft.startswith(("보내지 않을", "나에게")) and "[" not in draft:
                out["summary"] = f"“{draft}” " + out["summary"]
        if sit.get("help_goal") != "comfort" and sit.get("contact_boundary") != "no_contact" and (payload.get("topic") or {}).get("id") not in ("breakup", "new"):
            conflict = _rp(payload, "d1")
            if conflict in T.CONFLICT and not contact_signal(scene) and not out["conversation_examples"][0].startswith("나에게"):
                out["actions"].append(T.CONFLICT[conflict]["method"])
                out["conversation_examples"].append(T.CONFLICT[conflict]["example"])
        out["synthesis"] = love_synthesis(cards, payload, topic, sit)
        if axes(payload) and sit.get("help_goal") != "comfort" and sit.get("contact_boundary") != "no_contact":
            out["synthesis"] += f" 저장된 캐릭터는 {payload['user'].get('character_name', '')}이며, 질문지에서는 " + axis_line(axes(payload)[0]) + ". 현재 상황에서 원하는 방식이 다르면 그것을 우선해도 돼요."
        if sit.get("contact_boundary") == "no_contact":
            out["perspective"] = "그리운 마음은 표현할 수 있지만, 상대가 연락을 원치 않는다는 사실을 바꾸지는 않아요. 지금은 상대에게 설명하거나 설득하는 대화보다 내 마음을 돌보는 쪽에 집중해 보세요."
    elif kind == "comfort":
        emotion = sit.get("emotion") or "기타"
        out["message"] = _clip(f"지금 선택한 감정은 {josa(Q + emotion + Q, '이네요.', '네요.')} "
                               f"{T.COMFORT[comfort_style(payload)]['opener']} "
                               f"{josa(cards[0]['name_ko'], '은', '는')} {josa(Q + cards[0]['meaning'] + Q, '을', '를')} 그린 카드예요. "
                               "이건 마음을 살펴볼 관점일 뿐, 감정의 원인이나 상대의 마음을 알려 주지는 않아요. 맞지 않는 부분은 받아들이지 않아도 괜찮아요.", 500)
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
