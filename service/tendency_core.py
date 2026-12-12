"""연애 성향 분석 (순수 함수).

네트워크, AI, DB, FastAPI를 import하지 않는다. 로컬 호출과 (Phase 3의) Lambda 핸들러가
같은 모듈을 쓴다. 같은 답변은 항상 같은 결과를 낸다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# 코드 키: E 감정 표현, R 관계 시간, X 경험 선호. 방향 문자는 이 순서로 유형 코드가 된다.
AXES: dict[str, tuple[str, str]] = {"E": ("D", "G"), "R": ("T", "I"), "X": ("N", "C")}
AXIS_ORDER = ("E", "R", "X")
QUESTIONS_PER_AXIS = 5
WIN_THRESHOLD = 3  # 5문항 중 3회 이상 선택된 방향이 그 축의 결과

CHARACTER_BY_CODE: dict[str, str] = {
    "DTN": "sun", "DTC": "empress", "DIN": "magician", "DIC": "star",
    "GTN": "lovers", "GTC": "high_priestess", "GIN": "fool", "GIC": "hermit",
}
CHARACTER_ID_PREFIX = "character:"


class InvalidAnswersError(Exception):
    """누락, 중복, 잘못된 질문 ID 또는 선택지. 임의로 분류하지 않고 오류로 처리한다."""

    def __init__(self, reason: str, question_ids: Iterable[str] = ()):
        self.reason = reason  # MISSING | DUPLICATE | INVALID_QUESTION | INVALID_OPTION | UNSUPPORTED_VERSION
        self.question_ids = sorted({str(q) for q in question_ids})
        super().__init__(f"{reason}: {self.question_ids}")


@dataclass(frozen=True)
class Question:
    id: str
    axis: str
    text_ko: str
    directions: Mapping[str, str]  # {"a": "D", "b": "G"}
    option_texts: Mapping[str, str]


@dataclass(frozen=True)
class Questionnaire:
    test_version: str
    questions: tuple[Question, ...]

    def by_id(self) -> dict[str, Question]:
        return {q.id: q for q in self.questions}


@dataclass(frozen=True)
class TendencyResult:
    type_code: str
    character_id: str
    tendency_scores: dict[str, dict[str, int]]
    test_version: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "type_code": self.type_code,
            "character_id": self.character_id,
            "tendency_scores": {a: dict(v) for a, v in self.tendency_scores.items()},
            "test_version": self.test_version,
        }


def load_questionnaire(path: Path | None = None) -> Questionnaire:
    raw = json.loads((path or DATA_DIR / "tendency_questions.json").read_text(encoding="utf-8"))
    questions = []
    for q in raw["questions"]:
        questions.append(
            Question(
                id=q["id"],
                axis=q["axis"],
                text_ko=q["text_ko"],
                directions={k: v["direction"] for k, v in q["options"].items()},
                option_texts={k: v["text_ko"] for k, v in q["options"].items()},
            )
        )
    return Questionnaire(test_version=raw["test_version"], questions=tuple(questions))


_DEFAULT: Questionnaire | None = None


def default_questionnaire() -> Questionnaire:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = load_questionnaire()
    return _DEFAULT


def character_id_for(type_code: str) -> str:
    return CHARACTER_ID_PREFIX + CHARACTER_BY_CODE[type_code]


def analyze(
    answers: Any,
    test_version: str | None = None,
    questionnaire: Questionnaire | None = None,
) -> TendencyResult:
    """15개 답변으로 성향 점수, 유형 코드, 캐릭터를 결정한다.

    잘못된 입력은 InvalidAnswersError를 낸다(결과를 만들지 않는다).
    """
    qn = questionnaire or default_questionnaire()
    if test_version is not None and test_version != qn.test_version:
        raise InvalidAnswersError("UNSUPPORTED_VERSION")
    if not isinstance(answers, (list, tuple)):
        raise InvalidAnswersError("MISSING", (q.id for q in qn.questions))

    known = qn.by_id()
    bad_question: list[str] = []
    bad_option: list[str] = []
    seen: dict[str, str] = {}
    duplicates: list[str] = []

    for item in answers:
        if not isinstance(item, Mapping):
            bad_question.append(repr(item)[:20])
            continue
        qid, option = item.get("question_id"), item.get("option")
        if not isinstance(qid, str) or qid not in known:
            bad_question.append(str(qid)[:20])
            continue
        if not isinstance(option, str) or option not in known[qid].directions:
            bad_option.append(qid)
            continue
        if qid in seen:
            duplicates.append(qid)
            continue
        seen[qid] = option

    if bad_question:
        raise InvalidAnswersError("INVALID_QUESTION", bad_question)
    if bad_option:
        raise InvalidAnswersError("INVALID_OPTION", bad_option)
    if duplicates:
        raise InvalidAnswersError("DUPLICATE", duplicates)
    missing = [qid for qid in known if qid not in seen]
    if missing:
        raise InvalidAnswersError("MISSING", missing)

    scores: dict[str, dict[str, int]] = {axis: {d: 0 for d in AXES[axis]} for axis in AXIS_ORDER}
    for qid, option in seen.items():
        q = known[qid]
        scores[q.axis][q.directions[option]] += 1

    code = ""
    for axis in AXIS_ORDER:
        first, second = AXES[axis]
        # 질문 정의가 축당 5문항이면 한쪽이 반드시 3회 이상이라 동점이 없다.
        code += first if scores[axis][first] >= WIN_THRESHOLD else second
    return TendencyResult(
        type_code=code,
        character_id=character_id_for(code),
        tendency_scores=scores,
        test_version=qn.test_version,
    )