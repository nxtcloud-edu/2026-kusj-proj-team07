import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("API 키가 없습니다.")

client = genai.Client(api_key=api_key)

print("Gemini AI 연결 중...")

response = client.models.generate_content(
    model="gemini-3.5-flash-lite",
    contents="""
    당신은 친절한 타로카드 상담 전문가입니다.

    선택한 카드: The Star (별)
    카드 방향: 정방향
    사용자 고민: 취업운이 궁금합니다.

    다음 항목을 한국어로 작성해 주세요.

    1. 카드의 의미
    2. 현재 상황에 대한 해석
    3. 사용자에게 전달할 메시지
    4. 현실적인 행동 조언

    따뜻하고 자연스러운 말투를 사용하고,
    미래를 확정적으로 예측하지 마세요.
    """
)

print("\n===== AI 타로카드 해석 결과 =====\n")
print(response.text)
