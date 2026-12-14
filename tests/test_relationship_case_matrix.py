from service.reading import explicit_stop
from scripts.compare_consultation import scenarios
from scripts.evaluate_relationship_cases import evaluate, make_cases, summarize


def test_large_offline_matrix_keeps_the_same_cards_and_boundaries():
    cases = list(make_cases())
    assert len(cases) == len({case.id for case in cases}) == 1200
    assert len({(case.family, case.context, case.wording) for case in cases}) == 200
    result = summarize(evaluate())
    assert result["real_calls"] == 0
    for family in result["families"].values():
        assert family["processing_ok"] == family["cards_preserved"] == 120
    for name in ("no_contact", "boundary_negation", "followup_boundary"):
        assert result["families"][name]["criterion_met"] == 120


def test_later_or_separate_explicit_contact_boundary_is_still_respected():
    assert explicit_stop("친구 이야기에서는 연락하지 말라고 했대요. 제 상대도 오늘 연락은 받지 않겠다고 했어요.")
    assert explicit_stop("예전에는 그런 요청이 없었지만, 오늘은 연락하지 말아 달라고 했어요.")
    assert not explicit_stop("제 상대가 메시지를 보내지 말라고 말한 적은 없어요.")


def test_default_evaluation_suite_focuses_on_dating_and_relationships():
    for _, case in scenarios():
        assert not any(word in str(case) for word in ("발표", "면접"))
