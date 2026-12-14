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


def validate_turn(result: dict, latest: str, *, draft_required: bool) -> None:
    change = result.get("change")
    if change and change["quote"] not in latest:
        result["change"] = None
    draft = result.get("draft")
    if draft and re.search(r"\[[^\[\]]+\]|\{[^{}]+\}", draft["text"]):
        result["draft"] = None
        draft = None
    if draft_required and not draft:
        raise AICallError("INVALID_RESPONSE", reason="MISSING_DRAFT")
