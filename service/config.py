"""환경변수 기반 설정. 비밀 값은 여기에 기본값으로 두지 않는다."""
import os
from dataclasses import dataclass


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    catalog_backend: str = "json"      # json | rds (Phase 3 후보)
    tendency_backend: str = "local"    # local | lambda (Phase 3 후보)
    image_base_url: str = ""
    ai_max_ai_wait_s: int = 30
    ai_attempt_timeout_s: int = 12
    ai_min_attempt_s: int = 8
    ai_max_attempts: int = 2
    ai_backoff_s: int = 2


def load_settings() -> Settings:
    return Settings(
        catalog_backend=os.getenv("CATALOG_BACKEND", "json"),
        tendency_backend=os.getenv("TENDENCY_BACKEND", "local"),
        image_base_url=os.getenv("IMAGE_BASE_URL", ""),
        ai_max_ai_wait_s=_int("AI_MAX_AI_WAIT_S", 30),
        ai_attempt_timeout_s=_int("AI_ATTEMPT_TIMEOUT_S", 12),
        ai_min_attempt_s=_int("AI_MIN_ATTEMPT_S", 8),
        ai_max_attempts=_int("AI_MAX_ATTEMPTS", 2),
        ai_backoff_s=_int("AI_BACKOFF_S", 2),
    )