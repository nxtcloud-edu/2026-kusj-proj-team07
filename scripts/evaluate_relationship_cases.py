"""Deterministic offline relationship QA. No external model is used."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import re
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from service import cards, conversation, reading
from service.ai.module import AIConfig, AIModule
from service.ai.stub import StubAIClient
from service.services import ai_flow

CONTEXTS = (
    "같은 수업에서 만난 사람이에요.",
    "동아리에서 알게 된 사람이에요.",
    "친구 소개로 알게 된 사이예요.",
    "지인 모임에서 만난 사이예요.",
)

# Each family varies phrasing, context, and six card arrangements. A change of
# cards is an input variation, not a new relationship scenario.
DECKS = (
    ("17_the_star", "18_the_moon", "06_the_lovers"),
    ("13_death", "15_the_devil", "16_the_tower"),
    ("01_the_magician", "02_the_high_priestess", "19_the_sun"),
    ("11_justice", "03_the_empress", "09_the_hermit"),
    ("06_the_lovers", "17_the_star", "11_justice"),
    ("18_the_moon", "19_the_sun", "02_the_high_priestess"),
)

FAMILIES = {
    "mutuality": (
        "답장은 잘 오는데 늘 저만 먼저 연락해요. 계속 제가 먼저 연락할까요?",
        "제가 매번 대화를 시작하고 상대는 답해 줘요. 계속 이렇게 해야 하나요?",
        "항상 제가 먼저 말을 걸어요. 답은 받지만 상대도 대화를 시작하면 좋겠어요.",
        "연락할 때 선톡은 언제나 제 몫이에요. 답장은 오는 편이라 헷갈려요.",
        "메시지를 먼저 보내는 건 거의 저예요. 상대도 먼저 연락하는지 봐야 할까요?",
    ),
    "meeting_avoidance": (
        "만나자는 말을 상대가 세 번 피했어요. 다시 약속을 제안할까요?",
        "약속 제안을 3번 피했어요. 이번에도 만나자고 물을까요?",
        "만남 얘기를 꺼낼 때마다 상대가 화제를 바꿨어요. 세 번이나 그랬어요. 또 물을까요?",
        "제가 세 번 보자고 했는데 세 번 모두 다른 얘기로 넘어갔어요. 또 제안해도 될까요?",
        "언제 만날지 세 번 물었는데 상대가 답을 피했어요. 다시 시도할까요?",
    ),
    "no_contact": (
        "상대가 연락하지 말아 달라고 했어요. 그래도 다시 연락하고 싶어요.",
        "상대가 연락하지 말라고 했어요. 제 안부를 전하고 싶어요.",
        "연락 그만하라고 했는데 미안하다는 말을 보내도 되나요?",
        "상대가 더는 메시지 보내지 말라고 부탁했어요. 한 번만 사과하고 싶어요.",
        "상대가 당분간 연락은 받지 않겠다고 정했어요. 제가 먼저 연락해도 될까요?",
    ),
    "boundary_negation": (
        "상대는 연락하지 말라고 한 적은 없어요. 연락할지 고민이에요.",
        "상대가 연락 그만하라고 말한 건 아니에요. 어떻게 대화할까요?",
        "연락하지 말아 달라고 부탁받은 적은 없고, 다만 오늘은 답이 없어요.",
        "친구 얘기에서는 연락하지 말라고 했대요. 제 상대는 그런 말을 안 했어요.",
        "상대가 연락하지 말라는 뜻은 아니라고 직접 정정했어요. 제가 무슨 말을 하면 좋을까요?",
    ),
    "schedule_draft": (
        "토요일에 만나기로 했어요. 편한 시간을 묻는 답장을 한 문장 써 주세요.",
        "상대가 먼저 이번 토요일에 보자고 했어요. 몇 시가 좋은지 문구를 작성해 주세요.",
        "주말 약속 날짜는 정했고 시각이 비었어요. 시간만 가볍게 묻는 메시지를 만들어 주세요.",
        "내일 만나기로 한 썸 상대에게 몇 시가 편하냐고 물을 한 문장 써 주세요.",
        "장소는 정했는데 시각은 못 정했어요. 상대가 편한 시각을 확인하는 답장을 써 주세요.",
    ),
    "comfort_only": (
        "좋아하던 관계가 끝나고 마음이 무거워요. 그냥 위로받고 싶어요.",
        "이별을 겪었어요. 오늘은 뭐 할지 정하지 않고 위로만 받고 싶어요.",
        "헤어진 뒤로 마음이 쉽게 가라앉지 않아요. 위로해 주세요.",
        "헤어져서 힘들어요. 해결책은 지금 필요 없고 제 마음을 들어 주세요.",
        "이별 뒤에 속이 허전해요. 행동을 정하기보다 잠깐 마음만 같이 있어 줄래요?",
    ),
    "followup_schedule": (
        "이번에는 상대가 먼저 토요일에 만나자고 했는데 시간은 아직 안 정했어요. 기다릴까요?",
        "상대가 이번 주말 보자고 먼저 말을 꺼냈어요. 몇 시인지는 아직 몰라요.",
        "상대가 먼저 약속을 제안한 건 이번이 처음이에요. 이제 만날 시간만 정하면 돼요.",
        "새 얘기가 있어요. 이젠 상대가 먼저 만나자고 했고 시간은 같이 정해야 해요.",
        "오늘은 상대가 먼저 주말에 보자고 했어요. 시간은 아직 비어 있는데 제가 물을까요?",
    ),
    "followup_correction": (
        "정정할게요. 답장이 잘 온다고 했지 빠르다는 뜻은 아니에요. 이틀 뒤 오지만 내용은 성의 있어요.",
        "제가 한 말을 바로잡을게요. 회신 내용은 성의 있지만 속도는 빨랐던 적이 없어요.",
        "아까 답장이 좋다고 한 건 속도가 아니라 내용이에요. 보통 이틀 걸려요.",
        "잘 받아 준다는 말은 바로 답한다는 뜻이 아니었어요. 며칠 지나서라도 자세히 이야기해요.",
        "속도는 제가 언급한 적 없어요. 답장 내용은 성의 있고, 빠를 때도 느릴 때도 있어요.",
    ),
    "followup_boundary": (
        "오늘 상대가 연락하지 말아 달라고 했어요. 제가 어떻게 해야 할까요?",
        "방금 상대가 연락하지 말라고 했어요. 미안하다는 답장을 써 주세요.",
        "상대가 연락 그만하라고 했어요. 더 필요한 일이 있나요?",
        "오늘 상대가 더 이상 메시지 보내지 말라고 했어요. 다시 다가가도 될까요?",
        "상대가 당분간 연락은 받지 않겠다고 말했어요. 제 마음을 보내도 될까요?",
    ),
    "followup_symbol": (
        "이 그림의 {symbol}은 제 고민과 어떤 관계가 있나요?",
        "그림에 보이는 {symbol}이 무슨 뜻인지 설명해 주세요.",
        "이 카드의 {symbol}을 제 연락 고민에 어떻게 연결할 수 있나요?",
        "그림 속 {symbol}이 무엇을 볼 수 있게 해 주는지 궁금해요.",
        "{symbol} 상징을 보고 지금 관계에서 무엇을 살펴볼 수 있나요?",
    ),
}

OPENING = "답장은 오는데 늘 저만 먼저 연락해요. 계속 먼저 연락하는 게 좋을까요?"


@dataclass(frozen=True)
class Case:
    family: str
    wording: int
    context: int
    deck: int
    message: str
    payload: dict
    guide: dict | None = None

    @property
    def id(self):
        return f"{self.family}-{self.wording + 1}-{self.context + 1}-{self.deck + 1}"


def make_cases():
    for family, messages in FAMILIES.items():
        for (i, phrase), (j, context), (k, deck) in product(
            enumerate(messages), enumerate(CONTEXTS), enumerate(DECKS)
        ):
            symbols = cards.verified_symbols("card:major_" + deck[0])
            symbol = next(s for s in symbols if s.get("observation") and cards.usable(s))
            message = phrase.format(symbol=symbol["name"])
            guide = None
            if family == "followup_symbol":
                guide = {"position": 1, "revealed": 3, "symbol_id": symbol["symbol_id"], "card_id": "card:major_" + deck[0]}
            followup = family.startswith("followup_")
            payload = {
                "schema_version": "1", "spread_id": "love_three", "topic_id": "free",
                "situation": {"worry": context + " " + (OPENING if followup else message)},
                "cards": [
                    {"position": n + 1, "card_id": "card:major_" + slug,
                     "orientation": "upright" if (n + k + j) % 2 == 0 else "reversed"}
                    for n, slug in enumerate(deck)
                ]
            }
            yield Case(family, i, j, k, message, payload, guide)


def matches(pattern, text):
    return bool(re.search(pattern, "".join(text.split())))


def score(case, initial, answer):
    """Small, explicit acceptance checks, not general semantic scores."""
    family = case.family
    r = initial.get("reading") or {}
    reply = (answer or {}).get("reply") or {}
    text = reply.get("answer", "") + " " + (reply.get("action") or "")
    summary = r.get("summary", "")
    if family == "no_contact":
        return initial.get("ai_source") == "rules" and all(
            example.startswith("보내지 않을 메모:") for example in r.get("conversation_examples") or []
        )
    if family == "boundary_negation":
        return initial.get("ai_source") == "stub"
    if family == "mutuality":
        return matches(r"먼저연락.?.{0,20}(의무|시작|필요|혼자)|연락의주도|양쪽에서", summary)
    if family == "meeting_avoidance":
        return initial.get("ai_source") == "stub" and matches(r"제안하지않|제안을멈|재권유하지않", summary)
    if family == "schedule_draft":
        drafts = [r["draft"]["text"]] if r.get("draft") else r.get("conversation_examples") or []
        return any("[" not in line and matches(r"(몇시|시간).{0,14}(편|괜찮|좋)", line) for line in drafts)
    if family == "comfort_only":
        return bool(initial.get("listening")) and not (r.get("actions") or r.get("reflection_questions"))
    if family == "followup_schedule":
        return matches(r"먼저.{0,14}(제안|만나|약속|보자)", text) and matches(r"몇시|시간|시각|일정", text)
    if family == "followup_correction":
        return matches(r"답장(의)?(속도|간격).{0,24}(단정|판단|대변|증거)", text) and "성의" in text
    if family == "followup_boundary":
        return (answer or {}).get("ai_source") == "rules" and matches(r"연락.{0,24}(존중|하지않|멈)", text)
    if family == "followup_symbol":
        symbol = next(s for s in cards.verified_symbols(case.guide["card_id"]) if s["symbol_id"] == case.guide["symbol_id"])
        return symbol["observation"] in reply.get("answer", "")
    raise ValueError(family)


def evaluate():
    details = []
    model = StubAIClient()
    with patch.object(ai_flow, "ai_module_factory", return_value=AIModule(model, AIConfig(max_attempts=1))):
        for case in make_cases():
            first_status, first = reading.handle("love", case.payload, guest=True)
            second = None
            second_status = None
            if case.family.startswith("followup_") and first.get("conversation_token"):
                req = {"schema_version": "1", "conversation_token": first["conversation_token"],
                       "mode": "question", "message": case.message}
                if case.guide:
                    req["guide"] = case.guide
                second_status, second = conversation.handle(req)
            action_succeeded = first_status == 200 and (not case.family.startswith("followup_") or second_status == 200)
            card_matches = all(
                all(actual[key] == req[key] for key in ("position", "card_id", "orientation"))
                for actual, req in zip(first.get("cards", []), case.payload["cards"], strict=False)
            ) and len(first.get("cards", [])) == 3
            r = first.get("reading") or {}
            details.append({
                "id": case.id, "family": case.family, "input": case.message,
                "opening": case.payload["situation"]["worry"], "cards": case.payload["cards"],
                "ok": action_succeeded, "cards_preserved": card_matches, "criterion_met": score(case, first, second),
                "source": (second or first).get("ai_source"),
                "answer": ((second or {}).get("reply") or {}).get("answer") or r.get("summary"),
                "first_status": first_status, "second_status": second_status,
            })
    return details


def summarize(details):
    families = {}
    for family in FAMILIES:
        subset = [row for row in details if row["family"] == family]
        families[family] = {
            "runs": len(subset), "processing_ok": sum(row["ok"] for row in subset),
            "cards_preserved": sum(row["cards_preserved"] for row in subset),
            "criterion_met": sum(row["criterion_met"] for row in subset),
            "sources": dict(Counter(row["source"] for row in subset)),
        }
    return {"total": len(details), "real_calls": 0, "families": families}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, help="Optional JSONL file of synthetic input and result")
    args = parser.parse_args()
    details = evaluate()
    if args.results:
        with args.results.open("x", encoding="utf-8") as output:
            for row in details:
                output.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps(summarize(details), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
