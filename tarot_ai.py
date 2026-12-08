import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai

load_dotenv(Path(__file__).with_name(".env"))

MODEL_NAME = "gemini-3.5-flash-lite"


def generate_tarot_message(
    card_name,
    direction="정방향",
    question="오늘의 운세가 궁금합니다."
):
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError("Gemini API 키가 없습니다.")

    client = genai.Client(api_key=api_key)

    prompt = f"""
    당신은 따뜻하고 전문적인 타로카드 해석 전문가입니다.

    [사용자 정보]
    선택한 카드: {card_name}
    카드 방향: {direction}
    사용자 질문: {question}

    [작성 조건]
    1. 선택된 타로카드의 상징과 의미를 반영하세요.
    2. 정방향과 역방향의 의미를 구분하세요.
    3. 사용자의 질문에 맞게 해석하세요.
    4. 따뜻하고 자연스러운 한국어를 사용하세요.
    5. 미래를 확정적으로 예측하지 마세요.
    6. 공포심이나 불안감을 조성하지 마세요.
    7. 실천할 수 있는 현실적인 조언을 제공하세요.

    [출력 형식]

    카드의 의미:
    맞춤형 타로 해석:
    당신에게 전하는 메시지:
    오늘의 행동 조언:
    """

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt
    )

    if not response.text:
        raise RuntimeError("AI 응답을 생성하지 못했습니다.")

    return response.text


if __name__ == "__main__":

    print("=" * 40)
    print("       AI 타로카드 해석 프로그램")
    print("=" * 40)

    card = input("타로카드 이름: ")
    direction = input("카드 방향(정방향/역방향): ")
    question = input("궁금한 내용: ")

    print("\nAI가 타로카드를 해석하고 있습니다...\n")

    try:
        result = generate_tarot_message(
            card,
            direction,
            question
        )

        print("=" * 40)
        print("          AI 타로 해석 결과")
        print("=" * 40)
        print(result)

    except Exception as e:
        print("메시지 생성에 실패했습니다.")
        print("오류 유형:", type(e).__name__)