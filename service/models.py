"""공통 사용자 프로필 모델 (design.md의 User_Profile 계약)."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

TypeCode = Annotated[str, StringConstraints(pattern=r"^[DG][TI][NC]$")]


class UserProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type_code: TypeCode
    character_id: str
    tendency_scores: dict[str, dict[str, int]]
    test_version: Annotated[str, StringConstraints(pattern=r"^tt-\d+\.\d+\.\d+$")]
    activity_preferences: list[str] = Field(default_factory=list, max_length=3)
    # 선택형 심화 관계 프로필 {version, answers}. 답하지 않으면 없다.
    relationship_profile: dict | None = None
    personalization_enabled: bool = True
