"""승인된 가상 사례 전용 수동 검사. --execute 없이는 호출하지 않는다.

같은 저장소에서 누적 최대 6회. 실패도 횟수에 포함하며 사례를 재호출하지 않는다.
실행 기록과 가상 응답은 Git 내부 info에 저장하고 키는 기록하지 않는다.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def cases():
    cards = [dict(position=i + 1, card_id="card:" + name, orientation=ori) for i, (name, ori) in enumerate([
        ("major_17_the_star", "upright"), ("major_06_the_lovers", "reversed"), ("major_19_the_sun", "upright")])]
    base = dict(schema_version="1", spread_id="love_three", cards=cards, topic_id="contact",
                situation=dict(relationship_status="썸", emotion="설렘", question="먼저 마음을 표현해도 괜찮을까?",
                               worry="함께 과제를 하며 친해진 사람에게 커피를 제안하고 싶어요. 부담을 줄까 망설여져요."))
    personal = copy.deepcopy(base)
    personal["profile"] = dict(test_version="tt-2.0.0", type_code="GIC", character_id="character:hermit",
                               tendency_scores={"E": {"D": 1, "G": 6}, "R": {"T": 2, "I": 5}, "X": {"N": 3, "C": 4}}, activity_preferences=[])
    breakup = copy.deepcopy(base)
    breakup.update(topic_id="breakup", situation=dict(relationship_status="이별 후", emotion="서운함",
        question="남아 있는 마음을 어떻게 정리할까?", worry="헤어진 사람이 당분간 연락하지 말아 달라고 했어요. 보고 싶지만 그 요청을 존중하고 싶어요."))
    new = copy.deepcopy(base)
    new.update(topic_id="new", situation=dict(relationship_status="싱글", emotion="불안",
        question="새로운 인연을 위해 어떤 마음을 준비할까?", worry="연애 경험이 없어서 모임에서도 잘 보여야 한다는 부담이 커요."))
    comfort = dict(schema_version="1", spread_id="comfort_one", cards=[{**cards[0], "orientation": "reversed"}],
        situation=dict(emotion="불안", comfort_style="listen", worry="답장이 늦으면 마음이 흔들려요. 지금은 해결책보다 잠깐 마음을 들어 주면 좋겠어요."))
    date = dict(schema_version="1", spread_id="date_three", cards=cards, request=dict(budget_krw=40000, time_min=300))
    return [("guest_contact", "love", True, base), ("personal_contact", "love", False, personal),
            ("breakup", "love", True, breakup), ("new_relationship", "love", True, new),
            ("comfort", "comfort", True, comfort), ("date", "date", True, date)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=int, choices=range(1, 7), required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    name, kind, guest, payload = cases()[args.case - 1]
    if not args.execute:
        print(json.dumps({"case": name, "request": payload, "calls": 0}, ensure_ascii=False))
        return
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    if not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("GEMINI_API_KEY가 없어 호출하지 않았습니다.")
    folder = Path(subprocess.check_output(["git", "rev-parse", "--git-path", "info/reading-quality-2026-12-13"], cwd=ROOT, text=True).strip())
    if not folder.is_absolute():
        folder = ROOT / folder
    folder.mkdir(parents=True, exist_ok=True)
    # 동시 실행을 거절한다. 중단되면 잠금/예약 기록을 보존하고 자동 재호출하지 않는다.
    lock = folder / "running.lock"
    with lock.open("x", encoding="utf-8") as f:
        f.write(name)
    original = None
    try:
        if len(list(folder.glob("*.reserved"))) >= 6 or (folder / f"{name}.reserved").exists():
            raise SystemExit("누적 한도 또는 사례 중복으로 호출을 차단했습니다.")
        if payload.get("request",{}).get("use_map"):
            raise SystemExit("지도 검색 요청은 AI 평가에 사용할 수 없습니다.")
        os.environ.update(AI_MODE="gemini", DISABLE_EXTERNAL_AI="0", AI_MAX_ATTEMPTS="1")
        from service import reading
        from service.ai.gemini_core import GeminiClient, MODEL_NAME
        original = GeminiClient.generate
        record = dict(case=name, model=MODEL_NAME, request=payload, calls=0)

        def once(client, request, timeout_s):
            if record["calls"]:
                raise AssertionError("재시도 금지")
            (folder / f"{name}.reserved").write_text("1", encoding="utf-8")
            record.update(calls=1, ai_payload=request.payload,
                          prompt_sha256=hashlib.sha256(request.system_prompt.encode()).hexdigest(), timeout_s=timeout_s)
            started = time.monotonic()
            try:
                raw = original(client, request, timeout_s)
                record["raw_response"] = raw
                return raw
            finally:
                record["elapsed_s"] = round(time.monotonic() - started, 3)

        GeminiClient.generate = once
        status, body = reading.handle(kind, payload, guest=guest)
        body.pop("conversation_token", None)
        record.update(status=status, response=body)
        (folder / f"{name}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"case": name, "calls": record["calls"], "elapsed_s": record.get("elapsed_s"),
                          "source": body["ai_source"], "error": body["error"]}, ensure_ascii=False))
    finally:
        if original is not None:
            GeminiClient.generate = original
        lock.unlink()


if __name__ == "__main__":
    main()
