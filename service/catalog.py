"""데이트 활동·코스 카탈로그 조회.

CATALOG_BACKEND=json(기본)은 data/catalog.json을 읽는다. RDS 저장소는 Phase 3 후보이며 아직 연결하지 않았다.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from service.tendency_core import DATA_DIR


@dataclass(frozen=True)
class Activity:
    id: str
    name_ko: str
    kind_ko: str
    activity_type: str
    cost_per_person_krw: int
    duration_min: int
    companion_types: tuple[str, ...]
    mood_tags: tuple[str, ...]
    trait_tags: tuple[str, ...]
    theme_tags: tuple[str, ...]
    description: str


@dataclass(frozen=True)
class Course:
    id: str
    name_ko: str
    steps: tuple[Activity, ...]
    travel_min: tuple[int, ...]

    @property
    def cost_per_person_krw(self) -> int:
        return sum(a.cost_per_person_krw for a in self.steps)

    @property
    def travel_total_min(self) -> int:
        return sum(self.travel_min)

    @property
    def duration_min(self) -> int:  # 이동 시간 포함
        return sum(a.duration_min for a in self.steps) + self.travel_total_min

    @property
    def companion_types(self) -> set[str]:  # 모든 단계가 허용하는 동행만
        sets = [set(a.companion_types) for a in self.steps]
        return set.intersection(*sets) if sets else set()

    @property
    def mood_tags(self) -> set[str]:  # 코스 안에서 느낄 수 있는 분위기
        return {m for a in self.steps for m in a.mood_tags}

    @property
    def activity_types(self) -> set[str]:
        return {a.activity_type for a in self.steps}

    @property
    def trait_tags(self) -> set[str]:
        return {t for a in self.steps for t in a.trait_tags}

    @property
    def theme_tags(self) -> set[str]:
        return {t for a in self.steps for t in a.theme_tags}


class CatalogRepository(Protocol):
    def list_activities(self) -> list[Activity]: ...
    def list_courses(self) -> list[Course]: ...
    def catalog_version(self) -> str: ...
    def notice(self) -> str: ...


class JsonCatalogRepository:
    def __init__(self, path: Path | None = None) -> None:
        raw = json.loads((path or DATA_DIR / "catalog.json").read_text(encoding="utf-8"))
        self._version = raw["catalog_version"]
        self._notice = raw["notice"]
        self._activities = {
            a["id"]: Activity(
                id=a["id"], name_ko=a["name_ko"], kind_ko=a["kind_ko"], activity_type=a["activity_type"],
                cost_per_person_krw=int(a["cost_per_person_krw"]), duration_min=int(a["duration_min"]),
                companion_types=tuple(a["companion_types"]), mood_tags=tuple(a["mood_tags"]),
                trait_tags=tuple(a["trait_tags"]), theme_tags=tuple(a["theme_tags"]), description=a["description"],
            )
            for a in raw["activities"]
        }
        self._courses = [
            Course(id=c["id"], name_ko=c["name_ko"], steps=tuple(self._activities[s] for s in c["steps"]),
                   travel_min=tuple(int(t) for t in c["travel_min"]))
            for c in raw["courses"]
        ]

    def list_activities(self) -> list[Activity]:
        return list(self._activities.values())

    def list_courses(self) -> list[Course]:
        return list(self._courses)

    def catalog_version(self) -> str:
        return self._version

    def notice(self) -> str:
        return self._notice


class CatalogUnavailable(Exception):
    pass


@lru_cache(maxsize=1)
def _json_repo() -> JsonCatalogRepository:
    return JsonCatalogRepository()


def get_repository() -> CatalogRepository:
    backend = os.getenv("CATALOG_BACKEND", "json").strip().lower()
    if backend == "json":
        return _json_repo()
    raise CatalogUnavailable(backend)  # rds는 Phase 3에서 연결한다