"""공개 관계 소통 원칙을 참고한 기본 안내. 자유 입력을 이해했다고 주장하지 않는다.

현재 선택한 주제·연락 경계가 성향과 카드보다 우선한다.
문구는 자체 작성이며 상담기관이 작성하거나 검증한 응답이 아니다.
"""

import re

from service.consultation_quality import requests_draft


def contact_signal(text):
    """체험 모드 한정. 명시된 행동만 구분하고 모호하면 일반 안내를 쓴다."""
    compact = "".join(text.split())
    if re.search(r"(약속|만남|만나).{0,18}(피했|피해|피하|거절|미뤘)", compact):
        return "declined"
    if re.search(r"(저|제|내|나)(만|가)(항상|매번|늘|먼저|계속).{0,6}(연락|대화|시작)", compact):
        return "initiative"
    if "응원" in compact and ("보내" in compact or requests_draft(text)):
        return "support"
    return None


def contact_help(signal, text):
    if signal == "declined":
        count = "세 번 " if re.search(r"(세|3)\s*번", text) else ""
        return (f"답장을 받더라도 만남을 {count}피했다면 지금은 다시 약속을 제안하지 않는 편이 좋아요. 그 이유까지는 알 수 없어요.",
                "약속 이야기는 여기서 멈추고, 상대가 먼저 구체적인 일정을 꺼낼 때 다시 생각해도 돼요.",
                "나에게 할 말: 답장을 받았다고 해서 만날 의사까지 확인한 건 아니야.")
    if signal == "initiative":
        return ("계속 먼저 연락할 의무는 없어요. 대화를 시작하는 일과 답하는 일은 달라요. 양쪽에서 어떤 노력을 하는지 나눠 볼 수 있어요.",
                "다음 대화까지 혼자 계획하지 않아도 돼요. 잠시 쉬거나, 서로 먼저 말을 걸었으면 좋겠다는 바람을 전할 수 있어요.",
                "나도 가끔은 네가 먼저 안부를 물어주면 반가울 것 같아.")
    if signal == "support":
        example = "내일 발표 잘하길 응원할게! 답장은 신경 쓰지 마." if "내일" in text and "발표" in text else "오늘 네가 하는 일 응원할게. 답장은 편할 때 해도 돼."
        return ("응원만 전하고 싶다면 짧은 한마디로 충분해요. 답장이나 다음 약속을 요구할 필요는 없어요.",
                "평소 편하게 연락하는 사이라면 응원만 남기고 상대가 준비에 집중할 여유를 줘도 좋아요.", example)


GUIDES = {
    "crush": (
        "호감의 증거를 카드에서 찾기보다, 관찰한 행동과 내 기대를 나누어 보세요.",
        "최근 있었던 일 하나를 '실제 말·행동 / 내가 붙인 의미' 두 칸으로 적어 보세요. 대화가 편한 관계라면 짧은 만남을 한 번 제안할 수 있어요.",
        "다음에 시간 괜찮으면 잠깐 커피 마실래? 부담되면 편하게 말해 줘.",
        "상대가 직접 표현한 의사는 무엇인가요? 답이 없거나 거절하면 추가로 설득하지 않을 수 있나요?"),
    "contact": (
        "먼저 연락해도 되는지는 카드가 결정하지 않아요. 상대가 정한 경계를 먼저 확인하세요.",
        "연락을 원치 않는다는 요청이 없고 평소 대화하던 사이라면, 목적과 제안을 두 문장 이내로 써 보세요. 보내지 않는 선택도 가능해요.",
        "지금 잠깐 이야기해도 괜찮아? 바쁘면 나중에 답해도 돼.",
        "보내기 전: 답이 없거나 거절해도 재촉하지 않을 준비가 됐나요? 답장 속도만으로 마음을 판단하고 있지는 않나요?"),
    "breakup": (
        "재회 여부보다 지금 지켜야 할 연락의 경계와 내 일상을 먼저 살펴보세요.",
        "오늘은 보내지 않을 메모에 '남은 마음 / 오늘 지킬 경계'를 한 줄씩 적어 보세요. 연락 자제 요청이 있다면 기한을 임의로 정해 다시 연락하지 마세요.",
        "보내지 않을 메모: 아직 그립지만, 그 마음과 연락할 권리는 같지 않다. 오늘은 내 일상을 돌보겠다.",
        "오늘 연락 대신 나를 돌볼 수 있는 일은 무엇인가요? 정해진 경계를 지키는 데 믿을 만한 사람의 도움이 필요한가요?"),
    "couple": (
        "누가 더 잘못했는지 판정하기보다, 최근의 구체적인 장면과 원하는 변화 하나를 나누어 보세요.",
        "서로 이야기할 여유가 있는지 먼저 묻고, 최근 장면 하나 → 내 감정 → 원하는 변화 하나 순서로 말해 보세요. 상대의 답을 듣고 이해한 내용이 맞는지 확인하세요.",
        "[실제로 있었던 일] 때 나는 [내 감정]을 느꼈어. 다음에는 [구체적인 부탁]을 해 줄 수 있을까? 네 입장도 듣고 싶어.",
        "서로 동의한 작은 변화가 있나요? 다음에 비슷한 상황이 생겼을 때 둘 다 지킬 수 있는 약속인가요?"),
    "new": (
        "만날 시기를 예측하기보다, 내가 편하게 참여할 수 있는 만남의 조건을 정해 보세요.",
        "이번 주 관심 있는 활동 하나의 일정과 비용을 확인해 보세요. 참여한다면 연애 성과 대신 한 사람에게 활동에 관한 질문 하나를 해 보는 정도로 목표를 잡아도 돼요.",
        "이 활동은 어떻게 시작하게 됐어요? 처음 참여할 때 알아 두면 좋은 게 있을까요?",
        "참여 뒤: 잘 보였는지보다 내가 편안했는지, 다시 참여하고 싶은지 확인해 보세요."),
    "free": (
        "상황을 더 알기 전에는 관계의 결론을 내릴 수 없어요. 실제 있었던 일부터 정리해 보세요.",
        "종이에 '실제 일어난 일 / 내가 느낀 감정 / 바라는 변화'를 한 줄씩 적어 보세요. 상대의 의도처럼 아직 확인하지 못한 내용은 따로 표시하세요.",
        "내가 이해한 건 [실제 있었던 일]인데, 혹시 다르게 이해한 부분이 있을까? 나는 [바라는 변화]에 대해 이야기하고 싶어.",
        "어떤 말이나 행동이 있었고, 나는 무엇을 바꾸고 싶은가요? 대화를 제안해도 안전하고 편안한 관계인가요?"),
}


def love_guidance(payload):
    sit = payload.get("situation") or {}
    topic = (payload.get("topic") or {}).get("id", "free")
    summary, action, example, question = GUIDES.get(topic, GUIDES["free"])
    if sit.get("contact_boundary") == "no_contact":
        summary = "연락을 원치 않는다는 요청은 그대로 존중해야 해요. 카드는 다시 연락할 이유가 되지 않아요."
        action = "오늘 전하고 싶은 말은 보내지 않을 메모에 적어 두세요. 다른 계정이나 지인을 통해 전달하지 말고, 연락 충동이 크면 믿을 만한 사람에게 내 마음을 들어 달라고 부탁해 보세요."
        example = "보내지 않을 메모: 보고 싶은 마음은 있지만 상대가 정한 경계를 지키겠다. 답을 얻으려 연락하지 않고 오늘의 마음을 돌보겠다."
        question = "경계를 지키면서 오늘 나를 돌보기 위해 누구에게 도움을 요청하거나 어떤 일상을 이어 갈 수 있나요?"
    else:
        scene = ((sit.get("worry") or "")+(sit.get("question") or "")).replace(" ","")
        signal = contact_signal(scene) if topic in ("contact", "crush", "free") else None
        if signal:
            summary, action, example = contact_help(signal, scene)
            question = "내가 원하는 변화와 상대가 실제로 표현한 뜻은 어떻게 다른가요?"
        elif topic in ("contact", "crush") and not scene:
            question = "지금 전하고 싶은 말의 목적은 무엇인가요?"
        elif topic=="couple" and any(s in scene for s in ("반복","매번","또싸","자꾸")):
            summary = "지난 다툼이 다시 시작된 순간을 하나만 골라 보세요. 반복되는 말과 그때 필요했던 도움은 다를 수 있어요."
            example = "우리 같은 일로 자꾸 부딪히는 것 같아. 다음엔 잠깐 쉬고 다시 이야기할 시간을 같이 정할까?"
        elif topic in ("contact","crush") and "고백" in scene:
            summary = "고백의 성공을 예측할 수는 없어요. 상대가 다른 답을 해도 받아들일 수 있는지 먼저 살펴보세요."
            example = "너를 좋아하는 마음이 생겼어. 바로 답하지 않아도 되고, 같은 마음이 아니어도 존중할게."
        if sit.get("help_goal") == "comfort":
            return {"summary": "지금은 결론을 내리거나 무언가를 보내지 않아도 괜찮아요.",
                    "actions": ["지금은 답을 정하지 않아도 돼요."],
                    "conversation_examples": ["나에게 할 말: 내 마음을 당장 설명할 필요는 없어."],
                    "reflection_questions": []}
        axes = (payload.get("user") or {}).get("axes") or []
        # 현재 요청과 경계를 성향보다 우선하며, 실제 응답에서 확인된 표현 선호만 사용한다.
        expression = next((a for a in axes if a["letter"] in ("D", "G")), None)
        if expression and signal != "declined" and topic not in ("breakup", "new") and not example.startswith("나에게") and 2*expression["count"]-expression["of"]>=3:
            action += (" 천천히 표현하는 쪽을 선택했다면 먼저 초안만 쓰고 편할 때 다시 읽어 보세요."
                       if expression["letter"] == "G" else
                       " 먼저 표현하는 쪽을 선택했더라도 보내기 전에 상대가 거절할 여지가 있는 문장인지 확인해 보세요.")
        if signal == "initiative":
            from service.cards import knowledge
            first = (payload.get("cards") or [{}])[-1]
            lens = knowledge().get(first.get("card_id"), {}).get("topics", {}).get("돌아보기")
            if lens and not any(x in lens for x in ("끝을 인정", "애도")):
                question = lens
    return {"summary": summary, "actions": [action], "conversation_examples": [example],
            "reflection_questions": [question]}
