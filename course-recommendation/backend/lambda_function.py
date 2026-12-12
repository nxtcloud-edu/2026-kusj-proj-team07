
import json
import os
import urllib.request
import urllib.error
from urllib.parse import quote

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")


def create_prompt(preferences):
    activities = preferences.get("activities", [])

    return f"""
당신은 전문 데이트 코스 컨설턴트입니다.

다음 사용자 정보를 바탕으로 구체적인 데이트 코스를 추천하세요.

[사용자 정보]
- 지역: {preferences.get("region")}
- 성향: {preferences.get("personality")}
- 분위기: {preferences.get("mood")}
- 음식: {preferences.get("food")}
- 1인 예산: {preferences.get("budget")}
- 활동: {", ".join(activities)}

[추천 조건]
1. 지역 내 실제로 알려진 장소를 우선 추천하세요.
2. 존재 여부가 불확실한 장소는 실제 장소인 것처럼 단정하지 마세요.
3. 각 장소의 이름, 추천 이유, 주소 또는 위치 정보를 포함하세요.
4. 식사, 산책, 카페, 술집, 전시 및 체험 중 사용자가 선택한 활동을 반영하세요.
5. 선택하지 않은 활동은 포함하지 마세요.
6. 전체 동선과 예산을 고려하세요.
7. 전시를 추천할 때는 전시명과 공식 일정 확인이 가능한 기관이나 홈페이지를 안내하세요.
8. 확인할 수 없는 운영 시간이나 전시 일정은 추측하지 마세요.

[응답 형식]
한국어로 다음 내용을 작성하세요.

1. 데이트 코스 제목
2. 사용자 성향 분석
3. 전체 코스 소개
4. 각 장소별 추천 정보
   - 장소명
   - 장소 유형
   - 위치 또는 주소
   - 추천 이유
   - 예상 비용
   - 방문 전 확인할 사항
5. 예상 총예산
6. 데이트 조언

각 장소는 구분하기 쉽게 작성하세요.
"""


def generate_course(preferences):
    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY 환경변수가 설정되지 않았습니다.")

    prompt = create_prompt(preferences)

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    )

    request_data = {
        "contents": [
            {"parts": [{"text": prompt}]}
        ],
        "generationConfig": {
            "temperature": 0.5,
            "maxOutputTokens": 3000
        }
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(request_data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))

    return result["candidates"][0]["content"]["parts"][0]["text"]


def create_place_links(recommendation, region):
    """추천 결과에 지도 검색 링크와 공식 정보 검색 링크 추가"""

    # Gemini가 작성한 추천 내용을 장소 단위로 분석하지 않고,
    # 전체 추천 결과를 활용할 수 있는 검색 링크를 우선 제공한다.
    return {
        "google_maps": (
            "https://www.google.com/maps/search/?api=1&query="
            + quote(region + " 데이트 코스 추천")
        ),
        "exhibition_search": (
            "https://www.google.com/search?q="
            + quote(region + " 전시 일정 공식 홈페이지")
        ),
        "place_search": (
            "https://www.google.com/search?q="
            + quote(region + " 맛집 카페 데이트")
        )
    }


def lambda_handler(event, context):
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type",
        "Access-Control-Allow-Methods": "OPTIONS,POST"
    }

    if event.get("httpMethod") == "OPTIONS":
        return {
            "statusCode": 200,
            "headers": headers,
            "body": ""
        }

    try:
        body = event.get("body")

        if isinstance(body, str):
            preferences = json.loads(body)
        elif isinstance(body, dict):
            preferences = body
        else:
            preferences = event

        required_fields = [
            "region",
            "personality",
            "mood",
            "food",
            "budget"
        ]

        for field in required_fields:
            if not preferences.get(field):
                return {
                    "statusCode": 400,
                    "headers": headers,
                    "body": json.dumps({
                        "error": f"{field} 항목을 입력해 주세요."
                    }, ensure_ascii=False)
                }

        activities = preferences.get("activities", [])

        if not isinstance(activities, list) or not activities:
            return {
                "statusCode": 400,
                "headers": headers,
                "body": json.dumps({
                    "error": "원하는 활동을 하나 이상 선택해 주세요."
                }, ensure_ascii=False)
            }

        recommendation = generate_course(preferences)

        links = create_place_links(
            recommendation,
            preferences["region"]
        )

        return {
            "statusCode": 200,
            "headers": headers,
            "body": json.dumps({
                "success": True,
                "recommendation": recommendation,
                "links": links
            }, ensure_ascii=False)
        }

    except ValueError as error:
        return {
            "statusCode": 400,
            "headers": headers,
            "body": json.dumps({
                "error": str(error)
            }, ensure_ascii=False)
        }

    except urllib.error.HTTPError as error:
        print("Gemini API 오류:", error.read().decode("utf-8", errors="replace"))

        return {
            "statusCode": 502,
            "headers": headers,
            "body": json.dumps({
                "error": "AI 추천 서비스 호출에 실패했습니다."
            }, ensure_ascii=False)
        }

    except Exception as error:
        print("서버 오류:", str(error))

        return {
            "statusCode": 500,
            "headers": headers,
            "body": json.dumps({
                "error": "데이트 코스 생성 중 오류가 발생했습니다."
            }, ensure_ascii=False)
        }
