# LOVE ARCANA AWS 연동 인계

`main`의 통합 실행 진입점은 `service.main:app`이다. 루트의 `ai_tarot_team_07.html`과 `웹 소개글.txt`는 팀원이 올린 기존 산출물로 보존한다. 레거시 데모와 데이트 추천 Lambda의 위치 및 계약은 [팀 통합 문서](TEAM_INTEGRATION.md)를 참고한다.

## 로컬 기준

[README](../README.md)의 설치 방법으로 의존성을 설치한다. 아래 명령은 Git Bash와 Linux에서 실행할 수 있다.

```bash
AI_MODE=stub DISABLE_EXTERNAL_AI=1 KAKAO_REST_API_KEY=' ' KAKAO_JS_KEY=' ' \
  python -m uvicorn service.main:app --host 127.0.0.1 --port 8000
```

- `GET /`에서 홈이 표시되고 `GET /api/service/status`가 `stub`을 반환하는지 본다.
- `GET /api/cards`로 카드 78장을 확인한 뒤 게스트 상담, 카드 선택, 추가 질문, 데이트 조건 입력을 체험 모드에서 확인한다.
- `python -m pytest`와 `python tests/js/run_browser_checks.py`로 기존 회귀 검사를 실행한다. 브라우저 검사는 Chrome 또는 Edge가 있는 개발 PC에서 실행한다.

## AWS 연동 순서

| 서비스 | 현재 재사용할 부분 | 연동 작업과 완료 기준 |
| --- | --- | --- |
| EC2 | FastAPI와 정적 파일을 같은 앱에서 제공 | 테스트 환경에서 `uvicorn`을 단일 worker로 먼저 실행한다. HTTPS와 역방향 프록시를 붙인 뒤 홈, 상태 API, 실제 텍스트 스트리밍이 정상 동작하는지 확인한다. 프록시에서 NDJSON 응답이 버퍼링되어 한꺼번에 전달되는지도 확인한다. |
| S3 | 카드 이미지 78장과 `IMAGE_BASE_URL` 설정 | 기존 파일명과 라이선스 출처를 유지하고 카드 경로만 설정한다. 카드 표시와 캐릭터 공유 이미지 생성을 함께 시험한다. 오리진이 달라지면 브라우저 이미지·캔버스 접근도 검증한다. |
| RDS | `CatalogRepository`와 로컬 JSON 저장소 | 기본값 `CATALOG_BACKEND=json`을 유지한다. RDS 구현과 데이터 이관을 별도 브랜치에서 개발하고, 같은 가상 조건으로 JSON과 동일한 필수 조건 검증 결과를 내는지 비교한다. 현재 `rds` 값만 설정해서 동작하지 않는다. |
| Lambda | `course-recommendation/backend/lambda_function.py` 및 로컬 계약 테스트 | 기존 팀 구현을 출발점으로 사용하고 검증된 활동 후보 계약부터 확정한다. 외부 추천 결과도 FastAPI에서 비용·시간·장소 조건을 재검증한다. 현재 통합 앱에서는 실제 Lambda를 호출하지 않는다. |

현재 대화 토큰과 재전송 복구, Gemini 호출 제한은 프로세스 단위다. worker를 늘리거나 여러 EC2에 배포하기 전에 공통 서명 키 관리·공유 호출 제한·재전송 상태의 수명과 보관 방식을 별도로 검증한다. 서비스 재시작 뒤 기존 세션을 그대로 이어갈 수 있다고 전제하지 않는다.

Gemini 키와 카카오 REST 키는 서버 실행 환경에 주입한다. `.env`는 Git에 추가하지 않는다. 카카오맵 JavaScript 키는 SDK용으로 구분하고 테스트 도메인을 등록한다. 최초 인계와 회귀 검사는 외부 AI 없이 재현한다. 실제 Gemini, 카카오 및 AWS 동작은 키·도메인·권한이 갖춰진 테스트 환경에서 각각 점검한다.
