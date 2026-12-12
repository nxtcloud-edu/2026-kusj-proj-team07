# 단독 주도 MVP 실행 계획

기술 기준은 `.kiro/specs/personalized-tarot-dating-service/`의 requirements.md와 design.md다. tasks.md는 보존하며 아래 단계로 묶어 실행한다.

| 단계 | 범위 | 상태 |
| --- | --- | --- |
| Phase 0 | 기존 타로 코드 확보(feature/phillip 기반 로컬 브랜치 `feature/full-mvp`), venv, 테스트 안전장치, 공통 프로필 모델 | 완료 |
| Phase 1 | 15문항 성향 분석, 8종 캐릭터, 프로필 저장/복원(localStorage), 테스트 화면, 개인화 홈 | 완료(첫 사용자 흐름) |
| Phase 2 | 상황별 타로, 응원 메시지, 관계 조언, 데이트 추천, 활동 선호 수정, 전체 UI | 완료(Stub 모드 기준, 실제 Gemini 미검증) |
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