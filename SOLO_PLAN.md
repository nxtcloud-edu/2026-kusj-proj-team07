# 단독 주도 MVP 실행 계획

기술 기준은 `.kiro/specs/personalized-tarot-dating-service/`의 requirements.md와 design.md다. tasks.md는 보존하며 아래 단계로 묶어 실행한다.

| 단계 | 범위 | 상태 |
| --- | --- | --- |
| Phase 0 | 기존 타로 코드 확보(feature/phillip 기반 로컬 브랜치 `feature/full-mvp`), venv, 테스트 안전장치, 공통 프로필 모델 | 완료 |
| Phase 1 | 15문항 성향 분석, 8종 캐릭터, 프로필 저장/복원(localStorage), 테스트 화면, 개인화 홈 | 완료(첫 사용자 흐름) |
| Phase 2 | 상황별 타로, 응원 메시지, 관계 조언, 데이트 추천, 활동 선호 수정, 전체 UI | 완료(Stub 모드 기준, 실제 Gemini 미검증) |
| 고도화 | LOVE ARCANA: 21문항 검사(tt-2.0.0), 심화 관계 프로필(rp-1.0.0), RWS 카드 그림 78장, 셔플·선택·공개 리딩 3종(/api/reading), 데이트 하이브리드 추천, 위기 안내, 새 UI | 완료(Stub 모드 기준, 실제 Gemini 미검증) |
| Phase 3 | EC2, S3, RDS, Lambda 연동(교수님 조건 확인 후, 승인 후 리소스 생성) | 대기 |
| Phase 4 | 전체 기능 검증, 발표 시연 준비 | 대기 |

원칙: 실제 Gemini 호출, AWS 리소스 생성, 원격 push, main 병합은 별도 승인 후에만 한다. 팀원 브랜치(feature/phillip, feature/style-recommendation)와 main은 변경하지 않는다.

## 로컬 실행

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
    .\.venv\Scripts\python.exe -m uvicorn service.main:app --reload

브라우저에서 http://127.0.0.1:8000 을 연다. 기존 타로 API 문서는 http://127.0.0.1:8000/docs , 기존 데모는 /demo 이다.

## 테스트

    .\.venv\Scripts\python.exe -m pytest
    .\.venv\Scripts\python.exe tests\js\run_browser_checks.py

첫 명령은 Python 자동 테스트이며 실제 Gemini, AWS, 외부 네트워크를 호출하지 않는다(tests/conftest.py가 차단). 둘째 명령은 헤드리스 Chrome/Edge로 ProfileStore와 전체 사용자 흐름을 확인한다.
실제 Gemini 연결 점검은 `python scripts/live_gemini_check.py`이며 사용자가 직접 실행할 때만 쓴다.
## Phase 2 구현 메모 (design.md와 다르게 정한 부분)

- 카드 기반 조언도 새 공통 코어(`service/ai/gemini_core.py`)를 쓴다. 기존 `generate_tarot_reading`은 내부 재시도(3회)가 있고 카드 없는 요청을 처리하지 못하므로 수정하지 않고 기존 API 전용으로 남겼다. 모델 이름과 생성 설정은 기존 코드에서 가져온다.
- 결과에 `ai_source`(gemini | stub | fallback | rules)와 `source_label`을 추가해 Stub 결과를 실제 AI 결과로 오인하지 않게 했다.
- 관계 상태와 감정은 고정 선택지만 허용한다. 예산은 0원(무료 활동)부터 허용한다.
- 코스의 분위기 태그는 단계들의 합집합, 동행 조건은 교집합으로 계산한다.
- 응원 메시지 중복 호출 방지는 서버 저장 없이 브라우저 메모리에서 같은 상황의 이전 결과를 재사용한다.
- RDS 카탈로그와 Lambda 성향 계산은 연결하지 않았다(Phase 3). `CATALOG_BACKEND=rds`는 503을 돌려준다.

## LOVE ARCANA 고도화 메모

- 검사 버전: `tt-1.0.0`(15문항, 3번 이상)과 `tt-2.0.0`(21문항, 4번 이상)을 모두 검증한다. 점수는 버전 사이에서 바꾸지 않는다. 새 검사는 `tt-2.0.0`.
- 심화 프로필의 '상황에 따라 다름'·'잘 모르겠음'은 선호 없음으로 다룬다. 기본 캐릭터에는 영향이 없다.
- 리딩: 배열법 위치는 `data/spreads.json`이 정한다. 카드는 브라우저에서 편향 없는 셔플(거부 표본추출 + Fisher–Yates)로 섞고, 섞을 때마다 방향을 50%로 다시 정한다. 덱 나누기는 13~64 사이 무작위 지점.
- AI 결과는 카드 ID·위치가 요청과 같아야 하고, 데이트는 후보(코스 최대 6, 활동 최대 8) 안의 ID만 허용한다. 어기면 기본 리딩으로 대신한다.
- 데이트 순위의 카드 테마는 3장 테마와의 겹침 수로 반영하며, 여전히 가장 낮은 우선순위다.
- 이전 UI 모듈 `web/js/services.js`는 지웠다. 이전 API(`/api/service/*`)와 그 테스트는 남겼다.
- 카드 그림은 로컬 `web/img/cards/`에 두고 `IMAGE_BASE_URL`로 S3 등에 옮길 수 있게 했다. WebP 변환은 하지 않았다.

## 2026-12-13 사용자 경험 개선

- 프로필 필수인 기존 API는 유지하고 `/api/reading/guest/{kind}`를 분리했다. 손상 프로필을 자동 게스트로 바꾸지 않는다.
- 여섯 연애 주제 설정은 `service/reading_topics.py`에서 배열·질문·AI 지침을 공통 관리한다. 기존 요청에서 topic_id를 생략하면 이전 배열을 유지한다.
- 오늘의 카드(KST, 최소 정보만 브라우저 저장)는 공통 한 장 엔진을 사용하되 유료 AI를 호출하지 않는다. 캐릭터 PNG는 브라우저에서만 생성한다.
- 데이트 카드별 활동은 선택한 코스 steps로 한정했다. 커플 턴 안내는 보류했다.
- 기술 제약, 검증 범위, 가상 Gemini 비교 사례, 배포 전 확인사항은 [로컬 완료 기록](docs/LOCAL_COMPLETION.md)에 정리했다. 실제 Gemini·AWS·원격 push는 수행하지 않았다.


## 실제 Gemini 제한 검증 (2026-12-13)

사용자 승인으로 가상 사례 6회 호출: 실제 응답 5개, 503 fallback 1개. 개인화 부족·연락 자제 요청의 의도 추정·listen 위로의 과한 행동 제안은 프롬프트를 보완했다. 데이트 일정 역행은 서버 검증과 실제 응답 회귀 fixture로 차단했다. 수정 후 실호출은 한도 소진으로 미검증이다. 상세 근거는 [Gemini 품질 검증](docs/GEMINI_QUALITY_REVIEW.md)에 기록했다.
