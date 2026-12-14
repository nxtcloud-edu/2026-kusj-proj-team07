"""AI 호출 오류. category는 항상 AI_CALL이며 프로필 오류와 구분된다."""

KINDS = ("TIMEOUT", "RATE_LIMITED", "EMPTY", "INVALID_RESPONSE", "UPSTREAM")
RETRYABLE_STATUS = (500, 503)


class AICallError(Exception):
    def __init__(self, kind: str, *, status: int | None = None, reason: str | None = None):
        if kind not in KINDS:
            raise ValueError(f"unknown AI error kind: {kind}")
        self.kind = kind
        self.status = status
        self.reason = reason
        super().__init__(f"{kind} status={status} reason={reason}")

    @property
    def retryable(self) -> bool:
        return self.kind == "TIMEOUT" or (self.kind == "UPSTREAM" and self.status in RETRYABLE_STATUS)

    def details(self) -> dict:
        out: dict = {"kind": self.kind}
        if self.status is not None:
            out["status"] = self.status
        if self.reason:
            out["reason"] = self.reason
        return out