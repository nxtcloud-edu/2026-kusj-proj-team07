"""관계 상담 응답에서 서버가 검증할 수 있는 계약.

최신 발화의 인용과 문구 형식을 검사한다. 답변의 사실성 전체를 판정하지 않는다.
"""
import re

from service.ai.errors import AICallError


def requests_draft(text: str) -> bool:
    """명시적 작성 요청만 검사한다. 애매한 요청의 해석은 모델이 담당한다."""
    compact = "".join(text.split())
    return bool(re.search(r"(문구|문장|메시지|문자|답장).{0,24}(써|작성|만들어)", compact)
                or re.search(r"(뭐라고|무슨말을?).{0,16}(보내|말하)", compact))


def reading_user_turn(payload: dict) -> str:
    turns = payload.get("pre_reading")
    situation = payload["situation"]
    return turns[-1]["user"] if turns else (situation.get("question") or situation.get("worry") or "")


def reading_requests_draft(payload: dict) -> bool:
    return payload["situation"].get("help_goal") == "message" or requests_draft(reading_user_turn(payload))


_TIME_VALUE = re.compile(r"(?:오전|오후|저녁|아침)|(?<!\d)\d{1,2}\s*시(?!간)")
_AVAILABLE_TIME = re.compile(r"(?:편한|가능한|괜찮은)\s*시간.{0,15}(?:묻|물)|몇\s*시.{0,15}(?:묻|물)")
_TIME_QUESTION = re.compile(r"(?:언제|몇\s*시|어떤\s*시간).{0,24}(?:편|좋|괜찮|가능)")


def _keep_availability_question(text: str, latest: str) -> str:
    if not _AVAILABLE_TIME.search(latest):
        return text
    offered = {match.group().replace(" ", "") for match in _TIME_VALUE.finditer(text)}
    provided = {match.group().replace(" ", "") for match in _TIME_VALUE.finditer(latest)}
    if offered <= provided:
        return text
    # Keep the generated question if the draft also invented a proposed slot.
    # If it cannot be separated safely, reject it instead of inventing a slot.
    clauses = re.split(r"[,，。]|(?<=[.!?])\s+", text)
    for clause in reversed(clauses):
        if _TIME_QUESTION.search(clause) and not _TIME_VALUE.search(clause):
            return clause.strip()
    return ""


# Only act on narrowly specified advice patterns.
_CONTACT_TEST = re.compile(
    r"(?=.*(?:\d+|[한두세네]|몇)\s*(?:번|일|주|회))"
    r"(?=.*(?:연락|답장))(?=.*(?:줄이|줄여|늘리|늘려|참고|기다리|두고))"
    r"(?=.*(?:반응|먼저\s*연락|시험))"
)


def validate_turn(result: dict, latest: str, *, draft_required: bool) -> None:
    change = result.get("change")
    if change and change["quote"] not in latest:
        result["change"] = None
    decision = result.get("decision")
    if decision and (decision["evidence"] not in latest
                     or decision["evidence"].rstrip().endswith(("?", "？"))
                     or _CONTACT_TEST.search(decision["option"])):
        result["decision"] = None
    draft = result.get("draft")
    if draft and draft["audience"] == "recipient":
        draft["text"] = _keep_availability_question(draft["text"], latest)
    if draft and (not draft["text"] or re.search(r"\[[^\[\]]+\]|\{[^{}]+\}", draft["text"])):
        result["draft"] = None
        draft = None
    if draft_required and not draft:
        raise AICallError("INVALID_RESPONSE", reason="MISSING_DRAFT")
    # This guard only removes optional prescriptions; it never substitutes a
    # decision or claims to validate the factual quality of the whole reply.
    if result.get("actions"):
        result["actions"] = [line for line in result["actions"] if not _CONTACT_TEST.search(line)]
    if result.get("action") and _CONTACT_TEST.search(result["action"]):
        result["action"] = None
