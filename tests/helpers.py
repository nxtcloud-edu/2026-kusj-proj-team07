from service.tendency_core import AXES, AXIS_ORDER, Questionnaire, default_questionnaire


def answers_for_code(code: str, qn: Questionnaire | None = None, margin: int = 5) -> list[dict]:
    """유형 코드를 만드는 답변 15개. margin=5면 한 방향으로 전부, 3이면 3대 2 접전."""
    qn = qn or default_questionnaire()
    want = {axis: code[i] for i, axis in enumerate(AXIS_ORDER)}
    used = {axis: 0 for axis in AXIS_ORDER}
    out = []
    for q in qn.questions:
        wanted = want[q.axis]
        other = AXES[q.axis][0] if wanted == AXES[q.axis][1] else AXES[q.axis][1]
        direction = wanted if used[q.axis] < margin else other
        used[q.axis] += 1
        option = next(k for k, d in q.directions.items() if d == direction)
        out.append({"question_id": q.id, "option": option})
    return out