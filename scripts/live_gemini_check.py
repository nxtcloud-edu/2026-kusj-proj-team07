"""Gemini 연결을 실제로 확인하는 수동 점검 스크립트.

자동 테스트가 아니다. 실제 Gemini API를 호출하므로 사용자가 직접 실행할 때만 쓴다.
    python scripts/live_gemini_check.py
이 파일은 pytest 수집 경로(tests/) 밖에 있고, import만으로는 아무것도 실행하지 않는다.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai

PROMPT = """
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


def main() -> None:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("API 키가 없습니다.")
    client = genai.Client(api_key=api_key)
    print("Gemini AI 연결 중...")
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=PROMPT,
    )
    print("\n===== AI 타로카드 해석 결과 =====\n")
    print(response.text)


if __name__ == "__main__":
    main()