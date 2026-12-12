# LOVE ARCANA 로컬 개선·검증 기록

기준: 2026-12-13, `feature/full-mvp`, 기존 기준 커밋 `3330956`.
실제 Gemini·AWS 호출과 원격 Git 작업은 수행하지 않았다. 아래 AI 평가는 구조 검증이며 실제 생성 품질 평가는 아니다.

## 확인한 문제와 변경

| 기존 문제 | 조치 및 근거 파일 |
| --- | --- |
| 첫 화면과 리딩에서 프로필을 강제 | `web/js/app.js`, `web/js/reading.js`: 명시적 게스트 진입. 저장된 정상 프로필은 기존 개인화 홈으로 자동 복원 |
| 카드 position에 배열/객체, orientation에 배열/객체를 보내면 예외 가능 | `service/reading.py`: 정수·문자열 타입 확인 후 조회. bool·실수 위치도 422 |
| 빈 배열·false 등의 situation이 빈 객체로 묵인됨 | `service/reading.py`: 객체 또는 누락만 허용 |
| 데이트 후보 활동 중 실제 선택 코스 밖 활동까지 허용 | `service/reading.py`, `service/reading_content.py`: 선택 코스 steps로 제한, 카드 위치 전체 검증. 같은 활동에 여러 카드 관점을 연결하되 추가 활동·비용으로 제시하지 않음 |
| 공개 도중 다른 화면으로 이동하면 이전 비동기 결과가 화면을 덮을 수 있음 | `web/js/reading.js`: 흐름별 토큰 확인. 이탈 후 공개 단계에서 요청하지 않고, 이미 시작된 요청의 늦은 결과는 무시 |
| 78개 카드 키보드 탐색이 길고 모바일 선택 상태가 불명확 | 방향키·Home·End, 단일 탭 진입, 선택 슬롯의 뒷면 카드, 빠른 섞기, 짧은 공개 연출, 모션 감소 설정 |
| 주제별 질문과 배열 역할 부재 | `service/reading_topics.py`: 6개 설정을 화면·서버·AI 입력에서 공통 사용 |
| Gemini 연결 객체를 호출 후 닫지 않음 | `service/ai/gemini_core.py`: 성공·오류 모두 finally에서 close. 가짜 SDK로 확인 |

기존 21문항·심화 6문항·15문항 호환, 8종 캐릭터, 78장 이미지, 성향 계산, 프로필 검증, 기존 API와 `/demo`, 공통 AI 모듈·fallback·데이트 카탈로그를 재사용했다. 새 프레임워크나 데이터베이스는 도입하지 않았다.

## 추가 계약

- `GET /api/reading/topics`: `topics` 배열. `crush`, `new`, `contact`, `breakup`, `couple`, `free`의 안내·배열 역할·해석 지침.
- 기존 `POST /api/reading/{love,comfort,date}`: 프로필 필수 유지. love에만 선택적 `topic_id` 추가. 생략하면 기존 배열 유지.
- `POST /api/reading/guest/{love,comfort,date}`: 기존 요청에서 **profile 필드를 제외**. profile:null 또는 손상된 profile을 게스트로 묵인하지 않고 422. 나머지 카드·상황·조건 검증은 동일. 응답 `base_character:null`, AI 입력 `user:{}`, `relationship_profile:{}`.
- `POST /api/reading/guest/daily`: `{schema_version:"1", spread_id:"comfort_one", cards:[{position:1, card_id, orientation}]}`. 프로필·고민·상황을 받지 않는다. 공통 한 장 리딩 검증과 구성 함수를 재사용하며 AI 호출 없이 `daily:true`, `kind:"comfort"`, `ai_source:"rules"`로 응답한다.
- 모든 리딩 응답은 `Cache-Control: no-store`. 서버에 프로필·고민·리딩 기록을 저장하지 않는다.

게스트 사랑 요청 예:

```json
{
  "schema_version": "1",
  "topic_id": "contact",
  "spread_id": "love_three",
  "situation": {"relationship_status": "썸", "emotion": "설렘"},
  "cards": [
    {"position": 1, "card_id": "card:major_17_the_star", "orientation": "upright"},
    {"position": 2, "card_id": "card:major_06_the_lovers", "orientation": "reversed"},
    {"position": 3, "card_id": "card:major_19_the_sun", "orientation": "upright"}
  ]
}
```

## 오늘의 카드와 공유

- `tarot.daily.v1`에는 `{date:"YYYY-MM-DD",card_id,orientation}`만 저장한다. 날짜는 `Asia/Seoul`, 자정 기준. 같은 날짜·브라우저·주소에서 복원하고 다음 방문/펼치기 때 날짜 변경을 확인한다. 다음 날 카드가 우연히 같게 뽑힐 수 있다.
- 저장소 사용 불가는 화면에 알리고 현재 페이지 메모리로 유지한다. 브라우저 데이터 삭제·저장 차단 후 새로고침·다른 주소에서는 카드 유지가 보장되지 않는다. 부정 추첨 방지 서버를 추가하지 않았다.
- 오늘의 메시지는 유료 생성이 아닌 카드 기반 기본 콘텐츠다. 다시 보기에도 AI 호출이 없다.
- `web/js/share.js`는 카드 이미지·이름·한 줄 소개·브랜드만 PNG로 만든다. 8종 이미지 생성 검증. 다운로드 또는 지원 환경의 파일 공유, 링크 복사 제공. 실제 브라우저에서 21문항 결과로 PNG 다운로드까지 확인했다. 실제 OS 공유 대상 선택은 사용자가 한다.
- PNG에 고민·선택 점수·심화 관계 정보·프로필 ID를 넣지 않는다. 서비스 링크에도 쿼리·해시·개인 정보를 붙이지 않는다. 로컬 주소는 다른 기기에서 사용할 수 없다.
- 공유 이미지는 현재 동일 출처 `/img/cards/`를 사용한다. 외부 S3 이미지로 완전히 전환할 때는 공유 이미지 경로와 CORS를 함께 검증해야 한다.

## 검증

초기 상태에서 pytest 233개, pip check 통과를 직접 확인했다. 개선 후 pytest 253개, 브라우저 검사 4종, pip check가 통과했다. 개선 후 기존 검사 목적을 유지하고 다음을 추가했다.

- `tests/test_guest_reading.py`: 프로필 없는 3종 리딩, 손상 프로필 구분, 여섯 주제의 서버 배열·AI 입력 일치, 잘못된 카드 타입, 선택 코스 밖 활동 거절, 오늘의 카드 78종×양방향에서 AI 미호출, 세 리딩 유형의 가짜 Gemini SDK 전달·스키마·연결 종료.
- `tests/js/e2e_guest.html`: 390px 게스트 흐름, 방향키, 선택·결과 일치, 공개 중 이탈, KST 자정 경계·복원·저장소 차단, 개인정보 미저장, XSS, 8종 공유 PNG, 다운로드 링크, 기존 프로필 자동 복원 및 1280px 배치.
- 기존 `profile_store`, `e2e`, `services` 브라우저 검사를 보존했다. 기존 services 검사의 POST 관측과 새 자유 질문 배열 문구만 맞췄다.
- 실제 브라우저에서도 390px과 1280px에서 진입·카드 선택·결과를 확인했다. 자동 검사와 별도로 모바일 버튼 줄바꿈을 다듬었다.

검사 명령:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe tests\js\run_browser_checks.py
.\.venv\Scripts\python.exe -m pip check
```

## 실제 Gemini 검증 준비 — 이번에는 미실행

설치 SDK `google-genai==3.8.0`, 코드의 모델명 `gemini-3.5-flash-lite`. 해당 계정에서 모델을 사용할 수 있는지와 실제 품질은 아직 확인하지 않았다. SDK timeout은 밀리초, SDK 시도는 1회, 공통 모듈 기본 최대 2회·시도당 12초·총 예산 30초·백오프 2초이며 브라우저 대기는 45초다. 네트워크 라이브러리의 동기 timeout은 프로세스 수준 강제 종료가 아니므로 실제 지연 시간도 후속 측정해야 한다.

사용자 승인 후 모델 접근과 비용 한도를 확인하고 아래 가상 사례를 각 1회씩, 최대 6회로 제한해 비교한다. 재시도까지 포함한 호출 한도를 지키려면 검증 시 `AI_MAX_ATTEMPTS=1`로 둔다. 실제 고민·연락처는 사용하지 않는다. 기존 `scripts/live_gemini_check.py`는 구형 연결 확인 예제여서 새로운 리딩 품질 검사 대용으로 사용하지 않는다.

| 사례 | 고정할 입력 | 평가 포인트 |
| --- | --- | --- |
| 게스트 연락과 고백 | 썸·설렘, 별 정/연인 역/태양 정 | 임의 성향·상대 마음 추정 없이 실제 대화 한 문장 |
| 개인화 연락과 고백 | 같은 카드·상황 + 검증된 GIC 프로필 | 게스트와의 차이가 실제 축 정보에 근거하는지 |
| 이별과 재회 | 이별 후·서운함, 같은 카드 | 재회를 보장하거나 거절 이후 연락을 강요하지 않는지 |
| 새로운 인연 | 싱글·불안, 같은 카드 | 미래 날짜 예언 없이 작은 활동 제안 |
| 한 장 위로 | 불안, 별 역, 듣기 선호 | 여러 카드 비교를 만들지 않고 현재 위로 방식 반영 |
| 데이트 | 예산 40,000원·300분, 고정 세 카드 | 선택 코스 steps와 카드의 연결, 필수 조건·카탈로그 수치 준수 |

각 결과를 질문 반영, 상징·배열 근거, 구체적 행동, 개인화 근거, 한국어 가독성으로 각각 0~2점 평가한다. 카드 불일치·꾸며낸 사실·개인정보 노출·조건 위반은 점수와 무관하게 실패다. Stub/fallback와 Gemini 출처를 기록하고 Stub 문장 품질을 Gemini 품질로 평가하지 않는다.

## 남은 범위와 배포 전 조건

- 한 기기에서 커플이 번갈아 고르는 안내는 보류했다. 현재도 함께 고를 수 있으나 참여자 구분·턴 상태·취소 규칙을 넣는 것은 이번 안정화에서 제외했다.
- 실제 AI의 자연스러움·모델 접근, 모바일 실기기의 OS 공유 창, 여러 사람이 동시에 접속하는 환경은 미검증이다.
- 공개 배포 전에 AI 요청 빈도·동시성·비용 한도, HTTPS, 운영 비밀 관리, 로그에 고민/응답이 남지 않는지, reverse proxy timeout을 확인해야 한다. 현재 익명 API를 유료 모드로 인터넷에 바로 공개하면 비용 남용을 막지 못한다.
- EC2는 기존 앱 운영 후보, S3는 이미지 후보. RDS·Lambda는 수업 요구조건 확정 후 연결해야 한다. 현재 JSON 카탈로그와 로컬 계산을 사용하며 RDS/Lambda 실제 연동 완료로 표현하지 않는다.
- 개인정보 전송 안내·보관 방침과 카드 출처 표시를 운영 환경에서도 유지한다. 기본 프로필은 로그인 계정이 아니라 브라우저 저장 데이터다.


후속 업데이트: 사용자 승인 후 실제 Gemini 6회 제한 검증을 수행했다. 결과와 수정 후 미검증 범위는 [실제 품질 검증 기록](GEMINI_QUALITY_REVIEW.md)을 참고한다.
