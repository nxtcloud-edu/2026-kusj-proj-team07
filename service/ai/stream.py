"""요청마다 분리한 진행 알림. 사용자 문장만 미리 보내고 동작과 토큰은 최종 검증 후 보낸다."""
from contextvars import ContextVar
from time import monotonic

from pydantic_core import from_json

from service.ai.errors import AICallError

publish = ContextVar("publish", default=None)


def collect(chunks, purpose, timeout):
    # SDK의 JSON 문자열 조각은 이스케이프와 유니코드 중간에서도 끊길 수 있다.
    field = {"prepare": "reply", "conversation": "answer"}.get(purpose)
    deadline = monotonic() + timeout
    raw = sent = ""
    for chunk in chunks:
        if monotonic() > deadline:
            raise AICallError("TIMEOUT")
        candidates = getattr(chunk, "candidates", None)
        reason = getattr(candidates[0], "finish_reason", None) if candidates else None
        if reason and getattr(reason, "value", reason) not in ("STOP", "FINISH_REASON_UNSPECIFIED"):
            raise AICallError("INVALID_RESPONSE", reason="INCOMPLETE")
        raw += chunk.text or ""
        if len(raw) > 48000:
            raise AICallError("INVALID_RESPONSE")
        if not field:
            continue
        try:
            partial = from_json(raw, allow_partial="trailing-strings")
        except ValueError:
            continue
        line = partial.get(field) if isinstance(partial, dict) else None
        if not isinstance(line, str) or not line.startswith(sent) or len(line) <= len(sent):
            continue
        if len(line) > (300 if field == "reply" else 600):
            raise AICallError("INVALID_RESPONSE")
        publish.get()(line[len(sent):])
        sent = line
    return raw
