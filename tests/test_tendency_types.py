import ast
from pathlib import Path

import pytest

from service import tendency_core
from service.tendency_core import AXES, CHARACTER_BY_CODE, InvalidAnswersError, analyze, questionnaire_for
from tests.helpers import answers_for_code

EXPECTED = {
    "DTN": "태양", "DTC": "여황제", "DIN": "마법사", "DIC": "별",
    "GTN": "연인", "GTC": "여사제", "GIN": "바보", "GIC": "은둔자",
}


def test_question_set_structure():
    qn = questionnaire_for("tt-1.0.0")
    assert qn.test_version == "tt-1.0.0"
    assert len(qn.questions) == 15
    ids = [q.id for q in qn.questions]
    assert ids == [f"q{i:02d}" for i in range(1, 16)]
    for axis in AXES:
        in_axis = [q for q in qn.questions if q.axis == axis]
        assert len(in_axis) == 5
        for q in in_axis:
            assert set(q.directions) == {"a", "b"}
            assert set(q.directions.values()) == set(AXES[axis])  # 두 선택지는 서로 다른 방향


def test_each_axis_has_both_option_orders():
    # 응답 편향을 줄이기 위해 a가 항상 같은 방향이면 안 된다.
    qn = questionnaire_for("tt-1.0.0")
    for axis in AXES:
        firsts = {q.directions["a"] for q in qn.questions if q.axis == axis}
        assert len(firsts) == 2


@pytest.mark.parametrize("code,name_ko", EXPECTED.items())
def test_all_eight_types(code, name_ko):
    result = analyze(answers_for_code(code), "tt-1.0.0")
    assert result.type_code == code
    assert result.character_id == "character:" + CHARACTER_BY_CODE[code]
    assert result.test_version == "tt-1.0.0"
    from service import characters

    assert characters.character_by_id(result.character_id)["name_ko"] == name_ko
    assert characters.character_by_id(result.character_id)["type_code"] == code


@pytest.mark.parametrize("code", EXPECTED)
def test_three_to_two_close_votes(code):
    result = analyze(answers_for_code(code, margin=3), "tt-1.0.0")
    assert result.type_code == code
    for axis in "ERX":
        assert sorted(result.tendency_scores[axis].values()) == [2, 3]


def test_same_answers_same_result():
    a = analyze(answers_for_code("GIC"), "tt-1.0.0")
    b = analyze(list(reversed(answers_for_code("GIC"))), "tt-1.0.0")
    assert a == b  # 답변 순서와 무관


def test_exhaustive_binary_answers():
    from collections import Counter
    from itertools import product
    qn = questionnaire_for("tt-1.0.0")
    totals = Counter()
    for options in product("ab", repeat=15):
        answers = [{"question_id": q.id, "option": o} for q, o in zip(qn.questions, options)]
        result = analyze(answers, qn.test_version)
        expected = ""
        for axis, directions in AXES.items():
            votes = Counter(q.directions[o] for q, o in zip(qn.questions, options) if q.axis == axis)
            expected += max(directions, key=lambda d: votes[d])
        assert result.type_code == expected
        totals[result.type_code] += 1
    assert totals == {code: 4096 for code in EXPECTED}


def test_unsupported_version():
    with pytest.raises(InvalidAnswersError) as e:
        analyze(answers_for_code("DTN"), "tt-9.9.9")
    assert e.value.reason == "UNSUPPORTED_VERSION"


def test_tendency_core_has_no_forbidden_imports():
    tree = ast.parse(Path(tendency_core.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {n.name.split(".")[0] for n in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not imported & {"fastapi", "google", "requests", "httpx", "boto3", "socket", "tarot_ai", "tarot_api", "service"}
