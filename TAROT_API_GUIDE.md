
# Team 07 - AI Tarot API

## 1. 개발 개요

Google Gemini API를 활용한 사용자 맞춤형
AI 타로카드 해석 기능입니다.

사용자가 선택한 타로카드, 카드 방향,
상담 분야 및 질문을 바탕으로
AI가 맞춤형 해석 메시지를 생성합니다.

- 개발 담당: 강필립
- 개발 언어: Python 3.13.2
- AI 모델: Gemini 3.5 Flash-Lite
- 백엔드: FastAPI
- 작업 브랜치: feature/phillip
- API 버전: 1.1.0

## 2. 주요 기능

- 타로카드 78종 지원
- 메이저 아르카나 22종
- 마이너 아르카나 56종
- 정방향 및 역방향 해석
- 단일 및 복수 카드 해석
- 사용자 질문 기반 맞춤형 메시지 생성
- 상담 카테고리 지원
- JSON 형식 응답 반환
- 잘못된 카드 및 중복 카드 입력 차단
- Gemini 서버 오류 자동 재시도
- 테스트용 웹페이지 제공

## 3. 주요 파일

| 파일 | 설명 |
|---|---|
| tarot_ai.py | Gemini AI 해석 엔진 |
| tarot_api.py | REST API 서버 |
| tarot_cards.py | 카드 78종 데이터 및 검증 |
| tarot_demo.html | 테스트용 웹페이지 |
| test_gemini.py | Gemini 연결 테스트 |
| requirements.txt | 라이브러리 설치 목록 |
| .env.example | 환경변수 설정 예시 |
| .gitignore | 보안 및 Git 제외 설정 |

## 4. 실행 방법

Python 설치 후 프로젝트 폴더에서 실행합니다.

### 가상환경 생성

    python -m venv .venv

### 라이브러리 설치 (Windows)

    .\.venv\Scripts\python.exe -m pip install -r requirements.txt

### API 키 설정

.env.example 파일을 복사하여 .env 파일을 생성합니다.

    Copy-Item .env.example .env

.env 파일에 본인의 Gemini API 키를 입력합니다.

    GEMINI_API_KEY=YOUR_API_KEY

실제 API 키는 GitHub에 업로드하지 않습니다.

### 서버 실행

    .\.venv\Scripts\python.exe -m uvicorn tarot_api:app --host 127.0.0.1 --port 8000 --reload

## 5. 접속 주소

- 서버: http://127.0.0.1:8000
- API 문서: http://127.0.0.1:8000/docs
- 테스트 화면: http://127.0.0.1:8000/demo

## 6. API 목록

| Method | Endpoint | 기능 |
|---|---|---|
| GET | /health | 서버 상태 확인 |
| GET | /api/tarot/cards | 전체 카드 목록 |
| POST | /api/tarot/reading | AI 타로 해석 |

## 7. AI 타로 해석 요청

POST /api/tarot/reading

Content-Type: application/json

요청 데이터 예시:

    {
        "cards": [
            {
                "name": "The Star",
                "direction": "정방향"
            },
            {
                "name": "The Moon",
                "direction": "역방향"
            }
        ],
        "category": "연애운",
        "question": "좋은 인연을 만날 수 있을까요?"
    }

카드는 1장 이상 10장 이하로 전달합니다.

카드 이름은 전체 카드 조회 API에서
제공하는 영문 이름을 사용합니다.

## 8. 응답 데이터

| 필드 | 설명 |
|---|---|
| title | AI 생성 제목 |
| keywords | 핵심 키워드 배열 |
| card_meaning | 카드의 의미 |
| interpretation | 맞춤형 타로 해석 |
| message | 사용자에게 전달할 메시지 |
| advice | 현실적인 행동 조언 |

## 9. 프론트엔드 연동 예시

동일한 서버에서 실행되는 프론트엔드 기준입니다.

    const response = await fetch("/api/tarot/reading", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            cards: [
                {
                    name: "The Star",
                    direction: "정방향"
                }
            ],
            category: "연애운",
            question: "연애운이 궁금합니다."
        })
    });

    if (!response.ok) {
        throw new Error("타로 해석 요청 실패");
    }

    const result = await response.json();

    console.log(result.title);
    console.log(result.keywords);
    console.log(result.message);
    console.log(result.advice);

별도 프론트엔드 서버를 사용하는 경우
API 주소 및 CORS 설정 협의가 필요합니다.

## 10. 오류 응답

- 200: 정상 응답
- 422: 잘못된 입력값
- 500: 내부 서버 오류
- 502: Gemini API 호출 오류
- 503: AI 서버 혼잡 또는 호출 한도 문제

## 11. 테스트 결과

- Gemini API 연동: 성공
- 단일 카드 해석: 성공
- 복수 카드 해석: 성공
- JSON 데이터 반환: 성공
- REST API 호출: 성공
- 테스트 웹페이지 연동: 성공
- 잘못된 카드 차단: 성공
- 중복 카드 차단: 성공

## 12. 주의사항 및 남은 작업

- API 키는 백엔드에서만 관리합니다.
- 테스트 서버는 로컬 환경에서 실행됩니다.
- 외부 공개 배포 전 인증 및 호출 제한이 필요합니다.
- 서버 오류 자동 재시도는 추가 검증이 필요합니다.
- 팀원 프론트엔드와의 최종 통합 테스트가 필요합니다.
- 타로 해석은 재미와 자기 성찰을 위한 콘텐츠입니다.
