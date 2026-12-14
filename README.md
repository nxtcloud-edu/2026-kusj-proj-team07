# 2026-kusj-proj-team07
LOVE ARCANA: 대학생 대상 개인화 타로 연애 상담 서비스의 개발 저장소입니다.

통합 실행 진입점은 `service.main:app`입니다. [팀 통합 계약과 검증 방법](docs/TEAM_INTEGRATION.md)과 [AWS 연동 인계](docs/AWS_HANDOFF.md)를 참고하세요.

통합 브랜치에서 다음 흐름이 로컬(Stub 모드)로 동작합니다.

- 게스트 진입: 성향 검사 없이 타로를 이용할 수 있습니다. 사랑과 관계에는 썸·새 인연·연락/고백·이별/재회·커플·자유 질문이 있습니다.
- 오늘의 연애 타로: 한국 시간 기준 하루 한 장을 유지하며 AI 호출 없이 카드 메시지를 제공합니다. 캐릭터 결과는 개인정보 없는 PNG로 저장할 수 있습니다.
- 성향 테스트 `tt-2.0.0`: 21문항(3축 × 7문항, 한쪽 4번 이상이면 그 방향) → 8종 기본 타로 캐릭터. 축별 선택 수를 저장하지만 검증된 측정값으로 제시하지 않습니다. 이전 15문항 프로필(`tt-1.0.0`)도 점수 변환 없이 그대로 씁니다.
- 심화 관계 프로필 `rp-1.0.0`(선택): 갈등 대응·정서적 욕구·관계 가치관 6문항. 건너뛰기·나중에 수정 가능, 캐릭터에 영향 없음, 답하지 않은 항목은 추론하지 않음.
- 타로 리딩 3종: 사랑과 관계(3장), 마음의 위로(1장), 우리의 데이트(3장). 상담 입력 → 배열법 안내 → 78장 셔플(선택: 덱 나누기) → 뒷면 카드에서 직접 선택 → 순서대로 공개 → 리딩. 카드는 브라우저가 `crypto.getRandomValues`로 섞고 사용자가 고르며, 서버와 AI는 카드를 고르지 않습니다. 공개 뒤 카드와 방향은 바뀌지 않습니다.
- 데이트: 1인당 예산·이동 포함 시간·동행·필수 조건을 Python이 먼저 거르고, AI(또는 Stub)는 통과한 후보 안에서만 코스와 활동을 고릅니다. 서버가 다시 검증하고 비용·시간은 항상 카탈로그 값을 씁니다. 후보가 없으면 AI를 부르지 않고 규칙 기반 안내를 보여 줍니다.
- 위기 표현이 있으면 리딩 대신 상담 연락처(109, 1577-0199, 112·119)를 안내합니다.
- 보존: 기존 카드 목록·타로 API(`/api/tarot/reading`)·`/demo`, 이전 서비스 API(`/api/service/cheer|advice|date`).

## 카드 그림

Rider–Waite–Smith 타로(1909, 그림 Pamela Colman Smith) 78장 스캔을 Wikimedia Commons에서 받아 360px JPEG로 줄여 `web/img/cards/`에 두었습니다. 각 파일의 라이선스가 퍼블릭 도메인인지 Commons API로 확인했고, 출처는 `data/card_images.json`에 있습니다. `IMAGE_BASE_URL`을 설정하면 같은 파일 이름으로 다른 주소(예: S3)에서 불러옵니다. 그림이 없으면 다른 카드로 대신하지 않고 안내만 합니다. `scripts/fetch_card_images.py`는 수동 도구이며 Pillow가 필요합니다(requirements에는 넣지 않았습니다).

## AI 실행 모드

| `AI_MODE` | 동작 | 결과 표시 |
| --- | --- | --- |
| `stub` (기본) | 외부 AI 없이 규칙 기반 문장으로 응답 | "체험용 기본 해석… 실제 AI가 생성한 결과가 아니에요" |
| `blocked` | 외부 AI 호출 금지, AI 단계는 실패로 처리 | "AI 결과 대신 보여 드리는 기본 결과예요" |
| `gemini` | 실제 Gemini 호출 (별도 승인 후 사용) | "AI(Gemini)가 생성한 결과예요" |

- `gemini`는 `DISABLE_EXTERNAL_AI=1`이거나 `GEMINI_API_KEY`가 없으면 자동으로 `blocked`가 됩니다.
- 리딩 한 번에 공통 AI 모듈을 한 번 실행하며(실패 시 아래 정책으로 재시도), 응답은 구조화 스키마로 받고 서버가 카드 ID·위치·데이트 후보를 검증합니다. 검증에 실패하면 기본 리딩으로 대신합니다.
- 재시도는 공통 AI 모듈 한 곳에서만 합니다(최대 2회 시도, 백오프 포함 총 30초, 429는 재시도 안 함). 설치된 google-genai 3.8.0은 `HttpOptions.timeout`이 밀리초 단위이고, 코어는 `HttpRetryOptions(attempts=1)`로 SDK 재시도를 끕니다.
## 팀원 실제 Gemini 시연

GitHub의 `integration/love-arcana` 브랜치를 받은 뒤 아래 설치 명령으로 의존성을 설치한다. 프로젝트 폴더에서 `.env.example`을 `.env`로 복사하고 본인 프로젝트 키를 `GEMINI_API_KEY`에 설정한다. 실제 모드는 `AI_MODE=gemini`, `DISABLE_EXTERNAL_AI=0`이다. 같은 터미널에서 아래 체험 모드를 설정한 적이 있으면 `AI_MODE`와 `DISABLE_EXTERNAL_AI` 환경변수를 지우거나 새 터미널로 실행한다. 키가 들어 있는 `.env`는 커밋하지 않는다.

`python -m uvicorn service.main:app --host 127.0.0.1 --port 8000` 실행 후 [사랑과 관계](http://127.0.0.1:8000/?reading=love)로 진입한다. 헤더의 AI 표시는 실행 설정이다. **개별 결과 출처가 Gemini일 때만** 해당 답변을 실제 AI 품질 평가에 넣는다. 날짜·장소 지도 연동에만 별도 카카오 설정이 필요하다.

팀원끼리 [실제 상담 평가 사례와 결과](docs/CONSULTATION_COMPARISON.md)를 사용한다. 같은 카드와 입력을 고정해 첫 답변, 후속 정정, 실제로 쓸 문구를 비교한다. [1,200건 회귀 검사](docs/RELATIONSHIP_QA.md)는 무호출 동작 검증으로 함께 참고할 수 있다.

## 실행 (Windows PowerShell)

```powershell
# 통합 브랜치를 체크아웃한 프로젝트 루트에서 실행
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

프로필은 같은 브라우저의 **같은 주소·포트**에 저장됩니다. `localhost`와 `127.0.0.1`은 별개입니다. 고민 원문과 결과는 서버나 localStorage에 저장하지 않습니다.

## API (요약)

| 메서드 | 경로 | 내용 |
| --- | --- | --- |
| GET | `/api/tendency/questions` | 현재 검사(21문항, 축별 7문항) |
| GET | `/api/profile/deep-questions` | 심화 관계 프로필 6문항 |
| GET | `/api/spreads`, `/api/cards`, `/api/cards/{card_id}` | 배열법, 78장 목록(그림 주소·출처 포함), 카드 한 장 |
| POST | `/api/reading/{love,comfort,date}` | `{schema_version:"1", profile, spread_id, situation, cards:[{position, card_id, orientation}], request?}` |
| GET | `/api/reading/topics` | 여섯 연애 주제와 배열 역할 |
| POST | `/api/reading/guest/{love,comfort,date}` | 프로필 필드 없이 요청. 나머지 조건 검증 동일 |
| POST | `/api/reading/guest/daily` | 한 장 카드만 전달. AI 호출 없는 오늘의 메시지 |
| POST | `/api/service/cheer`, `/advice`, `/date` | 이전 서비스 API(호환용) |
| GET | `/api/service/status`, `/api/service/options` | 실행 모드, 선택지 |

- `spread_id`: `love_three`, `comfort_one`, `date_three`. 위치의 역할은 서버의 `data/spreads.json`이 정하며 AI가 바꾸지 못합니다.
- `situation`: 사랑은 `relationship_status`·`emotion` 필수, 위로는 `emotion` 필수. `question`(200자), `worry`(500자), `comfort_style`(listen|empathy|solution|space)은 선택.
- `request`(데이트): `budget_krw`(1인당), `time_min`(이동 포함), `companion?`, `preferred_activity?`, `mood?`, `mandatory_fields?`.
- 위로 방식 우선순위: 이번 요청의 `comfort_style` > 심화 프로필 d3 > 감정 표현 축 기본값.
- 응답은 `ai_source`(gemini | stub | fallback | rules | safety)와 `source_label`을 담습니다. 프로필 오류(`PROFILE_ACCESS`)는 422이며 대체 응답으로 가리지 않습니다.

## 검증

```powershell
# pytest 내부에서 실제 Gemini 및 외부 소켓 연결을 차단
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe tests\js\run_browser_checks.py
```

브라우저 검사는 설치된 Chrome 또는 Edge를 임시 프로필로 띄워 Stub 모드에서 ProfileStore, 성향 테스트(저장·복원·초기화·재검사), 리딩 흐름을 확인합니다. 리딩 흐름 검사는 필수 입력, 셔플·덱 나누기·선택 취소·다시 섞기, 공개한 카드와 요청·결과 카드의 ID·방향 일치, 역방향 그림 회전, 위로 방식별 메시지, 위기 안내, 데이트 예산·시간 준수와 빈 결과, 활동 선호·심화 프로필 수정의 다음 요청 반영, 손상된 프로필 안내를 다룹니다. 실제 연결 검사 `scripts/live_gemini_check.py`는 유료 호출이 가능한 수동 도구이며 자동 검사에 포함되지 않습니다.


최근 로컬 개선의 API 예시, 검증 범위와 미검증 항목은 [로컬 완료 기록](docs/LOCAL_COMPLETION.md)을 참고하세요.
오늘의 카드는 `tarot.daily.v1`에 날짜·카드 ID·방향만 저장하며 저장소가 차단되면 현재 페이지 메모리만 사용합니다.
브라우저 검사에는 `guest` 검사(390px/1280px, KST 날짜·저장 오류, 공유 PNG 8종, 게스트·주제·이탈 흐름)도 포함됩니다.
