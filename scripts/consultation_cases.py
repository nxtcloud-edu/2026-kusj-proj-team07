"""고민 중심 A~D 평가. 가상 입력만 제공하며 이 모듈은 네트워크를 사용하지 않는다."""
STAR = ("17_the_star", "18_the_moon", "06_the_lovers")
CHANGE = ("13_death", "15_the_devil", "16_the_tower")
A = "답장은 잘하는데 항상 저만 먼저 연락해요. 상대가 먼저 연락하거나 약속을 잡지는 않아요."
B1 = "내일 중요한 발표라서 응원 메시지를 보내고 싶어요. 상대와는 평소 매일 연락하고 서로 호감도 표현했어요."
B2 = "메시지를 보내면 상대가 답하긴 하지만 대화는 늘 단답이고 약속을 잡자는 말은 세 번 피했어요."
C = A.replace("항상 저만 먼저 연락해요", "제가 매번 대화를 시작해요")
D = ("그래도 제가 계속 연락해야 할까요?", "제가 오늘 무슨 말을 보내면 좋을지 알려주세요.",
     "그림의 물병과 제 고민이 왜 관계가 있나요?", "그 뒤에 상대가 만남을 세 번 피했어요. 다시 제안할까요?")


def request(worry, cards=STAR, **extra):
    return dict(schema_version="1", spread_id="love_three", topic_id="contact",
                situation=dict(relationship_status="썸", emotion="불안", worry=worry, **extra),
                cards=[dict(position=i+1, card_id="card:major_"+slug, orientation="upright")
                       for i, slug in enumerate(cards)])
