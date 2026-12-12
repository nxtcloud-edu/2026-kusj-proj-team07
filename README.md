# 2026-kusj-proj-team07
대학생 대상 개인화 타로 연애 서비스의 개발 저장소입니다.

`feature/full-mvp`에는 성향 테스트로 만든 프로필을 바탕으로 세 가지 개인화 서비스를 쓰는 MVP가 로컬에서 동작합니다.

- 성향 분석: 15문항·3축 분석, 8종 기본 타로 캐릭터, localStorage 저장·복원, 재검사, 초기화, 활동 선호 수정(0~3개).
- 개인화 응원 메시지: 관계 상태·감정·선택적 고민 + 성향 점수 → 응원과 부담 없는 작은 행동. 카드는 선택.
- 상황별 타로·관계 조언: 카드 5장 중 1장 선택(또는 카드 없이) → 자기성찰 관점과 대화 방법. 기본 캐릭터와 상황 카드는 따로 표시.
- 데이트 코스 추천: 1인당 예산·시간(이동 포함)·동행·필수 조건을 지키는 규칙 기반 추천. 성향 점수, 활동 선호, 카드 테마를 순위에 반영.
- 보존: 기존 카드 목록·타로 API(`/api/tarot/reading`)·`/demo`의 입출력과 오류 처리.

## AI 실행 모드

| `AI_MODE` | 동작 | 결과 표시 |
| --- | --- | --- |
| `stub` (기본) | 외부 AI 없이 규칙 기반 문장으로 응답 | "시연용 Stub 결과… 실제 AI가 생성한 결과가 아니에요" |
| `blocked` | 외부 AI 호출 금지, AI 단계는 실패로 처리 | "AI 결과 대신 보여 드리는 기본 결과예요" |
| `gemini` | 실제 Gemini 호출 (별도 승인 후 사용) | "AI(Gemini)가 생성한 결과예요" |

- `gemini`는 `DISABLE_EXTERNAL_AI=1`이거나 `GEMINI_API_KEY`가 없으면 자동으로 `blocked`가 됩니다.
- 데이트 추천은 어느 모드에서도 AI를 쓰지 않습니다.
- 재시도는 공통 AI 모듈 한 곳에서만 합니다(최대 2회 시도, 백오프 포함 총 30초, 429는 재시도 안 함). 설치된 google-genai 3.8.0은 `HttpOptions.timeout`이 밀리초 단위이고, 코어는 `HttpRetryOptions(attempts=1)`로 SDK 재시도를 끕니다. 기존 `tarot_ai.generate_tarot_reading`(내부 3회 재시도)은 새 서비스에서 호출하지 않습니다.

## 실행 (Windows PowerShell)

```powershell
cd "C:\Users\wnsld\학교\2026-2\심층학습\2026-kusj-proj-team07"
# .venv가 없는 새 환경에서만 생성 및 설치
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:DISABLE_EXTERNAL_AI = "1"
$env:AI_MODE = "stub"
.\.venv\Scripts\python.exe -m uvicorn service.main:app --host 127.0.0.1 --port 8000
```

- 웹 화면: http://127.0.0.1:8000/
- API 문서: http://127.0.0.1:8000/docs
- 기존 데모: http://127.0.0.1:8000/demo
- 종료: 서버 터미널에서 Ctrl+C

`DISABLE_EXTERNAL_AI=1`이면 `.env`에 실제 키가 있어도 통합 앱의 기존 타로 생성 요청은 503으로 차단되고, 새 서비스의 `gemini` 모드도 `blocked`로 낮아집니다. 이 차단은 통합 앱(`service.main:app`)에 적용되며 수동 연결 검사 스크립트나 `tarot_api:app` 단독 실행에는 적용되지 않습니다.

프로필은 같은 브라우저의 **같은 주소·포트**에 저장됩니다. `localhost`와 `127.0.0.1`은 별개이며 저장소 삭제·차단·시크릿 모드 종료 시 복원되지 않을 수 있습니다. 고민 원문과 결과는 서버나 localStorage에 저장하지 않습니다.

## 서비스 API (요약)

모든 요청은 `schema_version: "1"`과 브라우저에 저장된 `profile`을 함께 보냅니다. 서버는 프로필을 저장하지 않고 형식과 일관성만 검증합니다.

| 메서드 | 경로 | 내용 |
| --- | --- | --- |
| POST | `/api/service/cheer` | `situation{relationship_status, emotion, worry?}`, `card_reading?` |
| POST | `/api/service/advice` | 위와 같음. `card_reading`은 `{card_id, orientation}`만 허용(의미·테마는 서버가 채움) |
| POST | `/api/service/date` | `request{budget_krw, time_min, companion?, preferred_activity?, mood?, mandatory_fields?}`, `card_reading?` |
| GET | `/api/service/status`, `/api/service/options`, `/api/cards` | 실행 모드, 선택지, 78장 카드 목록 |

응답은 항상 같은 최상위 키(`success`, `fallback_used`, `ai_source`, `base_character`, `situational_card`, `advice`, `cheer`, `date`, `error` 등)를 가지며, 쓰지 않는 값은 `null`입니다. 프로필 오류(`PROFILE_ACCESS`)는 422로 돌려주고 대체 응답으로 가리지 않습니다. AI 오류(`AI_CALL`)는 200과 대체 응답을 돌려줍니다.

## 검증

```powershell
# pytest 내부에서 실제 Gemini 및 외부 소켓 연결을 차단
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe tests\js\run_browser_checks.py
.\.venv\Scripts\python.exe -m pip check
```

브라우저 검사는 설치된 Chrome 또는 Edge를 별도 임시 프로필로 실행하고 로컬 서버를 자동 종료합니다. 성향 테스트 흐름(저장·복원·초기화·재검사·저장소 차단)과 개인화 서비스 흐름(응원, 카드 없는/있는 조언, 데이트 추천과 빈 결과, 활동 선호 수정 후 추천 변화)을 Stub 모드로 검사합니다. 실제 연결 검사 `scripts/live_gemini_check.py`는 유료 호출이 가능한 수동 도구이며 자동 검사에 포함되지 않습니다.