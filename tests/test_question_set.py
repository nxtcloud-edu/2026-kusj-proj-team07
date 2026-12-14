"""질문지 불변 조건: 문구 수정 후에도 ID, 선택지 키, 방향, 축은 변경 전과 같아야 한다."""
from collections import Counter

from service.tendency_core import questionnaire_for

# (id, axis, a.direction, b.direction): 문구 수정 전(HEAD) 값
EXPECTED_V2 = [
    ("q01", "E", "D", "G"), ("q02", "E", "G", "D"), ("q03", "E", "D", "G"),
    ("q04", "E", "G", "D"), ("q05", "E", "D", "G"), ("q06", "E", "G", "D"),
    ("q07", "E", "D", "G"),
    ("q08", "R", "T", "I"), ("q09", "R", "I", "T"), ("q10", "R", "T", "I"),
    ("q11", "R", "I", "T"), ("q12", "R", "T", "I"), ("q13", "R", "I", "T"),
    ("q14", "R", "T", "I"),
    ("q15", "X", "N", "C"), ("q16", "X", "C", "N"), ("q17", "X", "C", "N"),
    ("q18", "X", "N", "C"), ("q19", "X", "N", "C"), ("q20", "X", "C", "N"),
    ("q21", "X", "N", "C"),
]


def test_v2_ids_axes_options_and_directions_unchanged():
    q = questionnaire_for("tt-2.0.0")
    actual = [
        (x.id, x.axis, x.directions["a"], x.directions["b"]) for x in q.questions
    ]
    assert actual == EXPECTED_V2
    for x in q.questions:
        assert set(x.directions) == {"a", "b"}
        assert set(x.option_texts) == {"a", "b"}


def test_v2_version_and_seven_per_axis():
    q = questionnaire_for("tt-2.0.0")
    assert q.test_version == "tt-2.0.0"
    assert len(q.questions) == 21
    assert Counter(x.axis for x in q.questions) == {"E": 7, "R": 7, "X": 7}


def test_v2_first_option_directions_balanced_within_axis():
    q = questionnaire_for("tt-2.0.0")
    for axis in ("E", "R", "X"):
        firsts = Counter(x.directions["a"] for x in q.questions if x.axis == axis)
        assert all(n <= 5 for n in firsts.values()), (axis, firsts)


def test_both_versions_load():
    assert len(questionnaire_for("tt-1.0.0").questions) == 15
    assert len(questionnaire_for("tt-2.0.0").questions) == 21
